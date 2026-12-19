"""Supervised T4 qualification via one ephemeral Modal Sandbox."""

import asyncio
import hashlib
import logging
from time import monotonic
from uuid import uuid4

from model_pool_mcp.compute.contracts import Target, utcnow
from model_pool_mcp.compute.lifecycle import DurableAttempt, external_slot
from scripts.t4_pilot_fixture import (
    WORKLOAD,
    fixture_source,
    measure_fixture,
    pilot_decision,
)

IMAGE = (
    "docker.io/pytorch/pytorch@sha256:"
    "3c0b174a1339193a5bcc4b37d737c9f5ca3c4782a2293d3888e4271367eddf44"
)
LOG = logging.getLogger(__name__)


def _check_budget(ledger, account_ref):
    evidence = next(
        (
            row
            for row in ledger.account_evidence()
            if row.provider_id == "modal" and row.account_ref == account_ref
        ),
        None,
    )
    if evidence is None:
        raise ValueError("The approved workspace has no billing observation")
    (observation,) = evidence.report(utcnow())[0]
    facts = observation["facts"]
    # Reserve 25 cents of credits for a 180 s maximum Sandbox. The provider-side
    # net spend cap must independently be zero. No persistent storage is attached.
    if (
        facts is None
        or facts["net_spend_limit_cents"] != 0
        or min(
            facts["displayed_credits_cents"],
            facts["usage_limit_cents"] - facts["usage_cents"],
        )
        < 25
        or not facts["cycle_start"]
        <= utcnow().date().isoformat()
        <= facts["cycle_end_inclusive"]
    ):
        raise ValueError(
            "A fresh zero net spend limit and credit headroom are required"
        )


async def _release(modal, sandbox):
    for _ in range(2):
        try:
            async with asyncio.timeout(20):
                await sandbox.terminate.aio(wait=True)
        except Exception as error:  # noqa: BLE001 - verify independently after any lost acknowledgement
            LOG.warning(
                "Modal termination acknowledgement unavailable (%s)",
                type(error).__name__,
            )
        try:
            async with asyncio.timeout(15):
                check = modal.Sandbox.from_id(sandbox.object_id)
                if (
                    check.object_id == sandbox.object_id
                    and await check.poll.aio() is not None
                ):
                    return True
        except Exception as error:  # noqa: BLE001 - retain unresolved state if the status cannot be verified
            LOG.warning(
                "Modal termination lookup unavailable (%s)", type(error).__name__
            )
    return False


async def _recover(modal, app, tags):
    try:
        async with asyncio.timeout(10):
            matches = [
                candidate
                async for candidate in modal.Sandbox.list.aio(
                    app_id=app.app_id, tags=tags
                )
            ]
            return matches[0] if len(matches) == 1 else None
    except Exception as error:  # noqa: BLE001 - keep the unconfirmed allocation visible and block further pilots
        LOG.warning("Modal allocation lookup unavailable (%s)", type(error).__name__)
        return None


async def run(modal, ledger, account_ref):
    """Run the pinned fixture in a single non-detached, operator-approved App."""
    code = fixture_source()
    target = Target(
        provider_id="modal",
        plan_id="starter",
        resource_id="nvidia-t4",
        device_kind="gpu",
        hardware="tesla-t4",
        account_ref=account_ref,
    )
    request_id = uuid4().hex
    name = "model-pool-hpc-" + request_id
    with external_slot(ledger):
        if ledger.has_unresolved_provider_pilot():
            raise RuntimeError(
                "An unresolved pilot needs reconciliation before allocating again"
            )
        _check_budget(ledger, account_ref)
        async with modal.App(name).run.aio(detach=False) as app:
            _check_budget(ledger, account_ref)
            attempt = DurableAttempt(
                ledger, request_id, 0, WORKLOAD, source="provider-pilot"
            )
            image = modal.Image.from_registry(IMAGE)
            return await _execute(modal, app, attempt, target, image, code)


async def _execute(modal, app, attempt, target, image, code):
    attempt.update(
        decision=pilot_decision(target),
        state="allocating",
        allocation_requested_at=attempt.stamp(),
    )
    requested = monotonic()
    tags = {"model-pool-pilot": attempt.receipt.request_id}
    sandbox = None
    assigned = started = None
    outcome, error_code = "failed", None
    measurement, pipeline_ms = None, None

    def record_assignment():
        attempt.update(
            state="assigned",
            target=target,
            assignment_id=hashlib.sha256(sandbox.object_id.encode()).hexdigest()[:32],
            owned=True,
            assigned_at=attempt.stamp(),
            release_status="pending",
        )

    try:
        LOG.info("Requesting one Modal Starter T4 Sandbox")
        async with asyncio.timeout(160):
            sandbox = await modal.Sandbox.create.aio(
                app=app,
                image=image,
                gpu="T4",
                cpu=(1, 1),
                memory=(4096, 4096),
                timeout=180,
                idle_timeout=60,
                block_network=True,
                tags=tags,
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
        measurement, pipeline_ms = measure_fixture(
            stdout, "modal-sandbox", (assigned - requested) * 1000
        )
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
            sandbox = await _recover(modal, app, tags)
            if sandbox is not None:
                assigned = monotonic()
                try:
                    record_assignment()
                except Exception as error:  # noqa: BLE001 - proceed with release even if saving the receipt failed
                    LOG.warning(
                        "Modal allocation receipt unavailable (%s)",
                        type(error).__name__,
                    )
        release_requested_at = released_at = teardown_ms = None
        release_status = "unassigned"
        if sandbox is not None:
            release_requested_at = attempt.stamp()
            teardown_start = monotonic()
            LOG.info("Terminating the owned Modal Sandbox and checking its final state")
            confirmed = await _release(modal, sandbox)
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
            state="final",
            outcome=outcome,
            error_code=error_code,
            ended_at=attempt.stamp(),
            allocation_unknown=sandbox is None,
            release_status=release_status,
            release_requested_at=release_requested_at,
            released_at=released_at,
            teardown_ms=teardown_ms,
            elapsed_ms=elapsed_ms,
            worker_pipeline_ms=pipeline_ms,
            notebook_measurement=measurement,
        )
    return attempt.receipt
