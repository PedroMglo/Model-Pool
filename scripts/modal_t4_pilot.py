"""Supervised T4 qualification via one ephemeral Modal Sandbox."""

import asyncio
import hashlib
import logging
from time import monotonic
from uuid import uuid4

from model_pool_mcp.compute.contracts import (
    CreditReservation,
    Target,
    TensorCapacityMeasurement,
    VectorMeasurement,
    utcnow,
)
from model_pool_mcp.compute.credits import (
    CPU_CORES,
    CREATE_SECONDS,
    CreditsExhausted,
    MEMORY_MIB,
    SANDBOX_SECONDS,
    check_budget,
    pilot_reserve_cents,
)
from model_pool_mcp.compute.lifecycle import DurableAttempt, external_slot
from model_pool_mcp.compute.modal_transport import _recover, _release, workspace_name
from scripts import t4_capacity_probe, t4_vector_workload
from scripts.t4_pilot_fixture import (
    fixture_source,
    measure_fixture,
    pilot_decision,
    workload_for,
)

IMAGE = (
    "docker.io/pytorch/pytorch@sha256:"
    "3c0b174a1339193a5bcc4b37d737c9f5ca3c4782a2293d3888e4271367eddf44"
)
LOG = logging.getLogger(__name__)


async def run(modal, ledger, account_ref, *, size=None, workspace=None, dispatch_id=None, client=None):
    """Run the pinned fixture in a single non-detached, operator-approved App."""
    return await _run(
        modal,
        ledger,
        account_ref,
        workspace,
        workload_for(size),
        fixture_source(size),
        pilot_decision,
        lambda stdout, assigned: measure_fixture(
            stdout, "modal-sandbox", assigned, size
        ),
        dispatch_id=dispatch_id,
        client=client,
    )


async def run_capacity(modal, ledger, account_ref, *, workspace, dispatch_id=None, client=None):
    """Run the one fixed, operator-approved capacity experiment."""
    if not workspace:
        raise ValueError("A capacity pilot requires a verified billing workspace")
    return await _run(
        modal, ledger, account_ref, workspace, *t4_capacity_probe.prepare(),
        dispatch_id=dispatch_id,
        client=client,
    )


async def run_similarity(modal, ledger, account_ref, *, batch, workspace, dispatch_id, client=None):
    """Execute a validated vector batch in one budget-gated Sandbox."""
    return await _run(
        modal, ledger, account_ref, workspace, *t4_vector_workload.prepare(batch),
        dispatch_id=dispatch_id,
        client=client,
    )


async def _run(
    modal, ledger, account_ref, workspace, workload, code, decide, measure, *,
    dispatch_id=None, client=None,
):
    target = Target(
        provider_id="modal",
        plan_id="starter",
        resource_id="nvidia-t4",
        device_kind="gpu",
        hardware="tesla-t4",
        account_ref=account_ref,
    )
    request_id = dispatch_id or uuid4().hex
    tag = uuid4().hex
    name = "model-pool-hpc-" + tag
    decision = decide(target)
    connection = {"client": client} if client is not None else {}
    with external_slot(ledger):
        attempt = DurableAttempt(
            ledger, request_id, 0, workload, source="provider-pilot",
            attempt_id=dispatch_id, decision=decision if dispatch_id is not None else None,
        )
        amount = pilot_reserve_cents()

        def reserve(db):
            if ledger.unresolved_provider_pilot(db, target):
                raise RuntimeError(
                    "An unresolved pilot needs reconciliation before allocating again"
                )
            check_budget(db, account_ref, amount, workspace=workspace)

        try:
            attempt.update(
                decision=decision,
                recovery={"app_id": None, "tag": tag, "workspace": workspace},
                credit=CreditReservation(reserved_cents=amount, reserved_at=utcnow()),
                guard=reserve,
            )
        except (RuntimeError, ValueError) as error:
            attempt.update(
                decision=decision,
                credit=None,
                state="final",
                outcome="refused",
                error_code="credits-exhausted" if isinstance(error, CreditsExhausted) else "admission-gate",
                ended_at=attempt.stamp(),
            )
            raise
        try:
            if workspace is not None and await workspace_name(modal, **connection) != workspace:
                raise ValueError(
                    "Authenticated Modal workspace differs from approved billing scope"
                )
            async with modal.App(name).run.aio(detach=False, **connection) as app:
                image = modal.Image.from_registry(IMAGE)
                attempt.update(
                    recovery={"app_id": app.app_id, "tag": tag, "workspace": workspace},
                    state="allocating",
                    allocation_requested_at=attempt.stamp(),
                    guard=lambda db: check_budget(
                        db,
                        account_ref,
                        amount,
                        workspace=workspace,
                        exclude_attempt=attempt.receipt.attempt_id,
                    ),
                )
                return await _execute(
                    modal, app, attempt, target, image, code, measure, tag, workspace, **connection
                )
        finally:
            # A failed App connection or budget recheck did not send Sandbox.create.
            saved, _ = ledger.attempt(attempt.receipt.attempt_id)
            if saved.state == "planned":
                attempt.update(
                    state="final",
                    outcome="refused",
                    ended_at=attempt.stamp(),
                    credit=saved.credit.model_copy(update={"status": "not-submitted"}),
                )


async def _execute(modal, app, attempt, target, image, code, measure, tag, workspace, **connection):
    requested = monotonic()
    tags = {"model-pool-pilot": tag}
    sandbox = None
    assigned = started = None
    outcome, error_code = "failed", None
    measurement = capacity_measurement = vector_measurement = pipeline_ms = None

    def record_assignment():
        attempt.update(
            recovery={
                "app_id": app.app_id,
                "tag": tag,
                "workspace": workspace,
                "sandbox_id": sandbox.object_id,
            },
            state="assigned",
            target=target,
            assignment_id=hashlib.sha256(sandbox.object_id.encode()).hexdigest()[:32],
            owned=True,
            assigned_at=attempt.stamp(),
            release_status="pending",
        )

    try:
        LOG.info("Requesting one Modal Starter T4 Sandbox")
        async with asyncio.timeout(CREATE_SECONDS):
            sandbox = await modal.Sandbox.create.aio(
                app=app,
                image=image,
                gpu="T4",
                cpu=(CPU_CORES, CPU_CORES),
                memory=(MEMORY_MIB, MEMORY_MIB),
                timeout=SANDBOX_SECONDS,
                idle_timeout=60,
                block_network=True,
                tags=tags,
                **connection,
            )
        assigned = monotonic()
        record_assignment()
        LOG.info("Modal returned the owned Sandbox")
        attempt.update(state="running", execution_started_at=attempt.stamp())
        started = monotonic()
        async with asyncio.timeout(70):
            process = await sandbox.exec.aio("python", "-u", "-c", code, timeout=60)
            status, stdout = await asyncio.gather(
                process.wait.aio(), process.stdout.read.aio()
            )
        if status != 0:
            raise ValueError("Modal returned a failed fixture")
        result, pipeline_ms = measure(stdout, (assigned - requested) * 1000)
        if isinstance(result, TensorCapacityMeasurement):
            capacity_measurement = result
        elif isinstance(result, VectorMeasurement):
            vector_measurement = result
        else:
            measurement = result
        outcome = "completed"
    except TimeoutError:
        outcome, error_code = "timeout", "tool-timeout"
    except asyncio.CancelledError:
        outcome, error_code = "cancelled", "operator-cancelled"
        raise
    except Exception as error:  # noqa: BLE001 - capture only the type and always check cleanup
        LOG.warning("Modal pilot failed (%s)", type(error).__name__)
        error_code = "sandbox-pilot-failed"
    finally:
        elapsed_ms = (monotonic() - started) * 1000 if started is not None else None
        if sandbox is None:
            sandbox = await _recover(modal, app.app_id, tags, **connection)
            if sandbox is not None:
                assigned = monotonic()
                try:
                    record_assignment()
                except Exception as error:  # noqa: BLE001 - proceed with release even if saving the receipt failed
                    LOG.warning(
                        "Modal allocation receipt unavailable (%s)",
                        type(error).__name__,
                    )
        ended_at = attempt.stamp()
        checkpoint = None
        try:
            attempt.update(
                state="final",
                outcome=outcome,
                error_code=error_code,
                ended_at=ended_at,
                allocation_unknown=sandbox is None,
                elapsed_ms=elapsed_ms,
                worker_pipeline_ms=pipeline_ms,
                notebook_measurement=measurement,
                tensor_capacity_measurement=capacity_measurement,
                vector_measurement=vector_measurement,
            )
            checkpoint = attempt.receipt.sequence
        except Exception as error:  # noqa: BLE001 - cleanup still runs after storage failure
            LOG.warning(
                "Pilot outcome checkpoint unavailable (%s)", type(error).__name__
            )
        release_requested_at = released_at = teardown_ms = None
        release_status = "unassigned"
        if sandbox is not None:
            release_requested_at = attempt.stamp()
            teardown_start = monotonic()
            LOG.info("Terminating the owned Modal Sandbox and checking its final state")
            confirmed = await _release(modal, sandbox, **connection)
            teardown_ms = (monotonic() - teardown_start) * 1000
            release_status = "confirmed" if confirmed else "unknown"
            if confirmed:
                released_at = attempt.stamp()
                if measurement is not None:
                    released = monotonic()
                    measurement = measurement.model_copy(
                        update={
                            "observed_assignment_to_release_ms": (released - assigned)
                            * 1000,
                            "allocation_request_to_release_observation_ms": (
                                released - requested
                            )
                            * 1000,
                        }
                    )
        attempt.update(
            previous=checkpoint,
            state="final",
            outcome=outcome,
            error_code=error_code,
            ended_at=ended_at,
            allocation_unknown=sandbox is None,
            release_status=release_status,
            release_requested_at=release_requested_at,
            released_at=released_at,
            teardown_ms=teardown_ms,
            elapsed_ms=elapsed_ms,
            worker_pipeline_ms=pipeline_ms,
            notebook_measurement=measurement,
            tensor_capacity_measurement=capacity_measurement,
            vector_measurement=vector_measurement,
        )
    return attempt.receipt
