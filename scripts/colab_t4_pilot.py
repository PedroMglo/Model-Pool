"""Operator-supervised qualification of fixed Colab Free fixtures."""

import asyncio
import logging
import os
from subprocess import TimeoutExpired
from time import monotonic
from uuid import uuid4

from model_pool_mcp.compute import provider_mcp
from model_pool_mcp.compute.colab_headless import ColabPilotPlan, ColabProfile
from model_pool_mcp.compute.colab_transport import (
    ObservedColabSession,
    ProviderFailure,
    _call,
    _lookup,
    _release,
)
from model_pool_mcp.compute.contracts import (
    Alternative,
    EmbeddingProbeMeasurement,
    Implementation,
    RoutingDecision,
    Target,
    TensorCapacityMeasurement,
    TensorProbeMeasurement,
    VectorMeasurement,
    utcnow,
)
from model_pool_mcp.compute.lifecycle import DurableAttempt, external_slot
from model_pool_mcp.compute.hour_budget import HoursExhausted, check_colab_hours, colab_limit
from model_pool_mcp.compute.recovery import colab_assignment_id
from model_pool_mcp.contracts import PoolError
from scripts import colab_tensor_fixture, e5_pilot_fixture, hpc_accounts, t4_capacity_probe, t4_vector_workload
from scripts.t4_pilot_fixture import (
    fixture_source,
    measure_fixture,
    pilot_decision,
    workload_for,
)

LOG = logging.getLogger(__name__)


def _measure(result, identity, assignment_ms, measure):
    if (
        result.get("executionId") != identity["executionId"]
        or result.get("executionError")
        or result.get("outputTruncated")
    ):
        raise ValueError("The provider did not return a complete successful execution")
    return measure(result["stdout"], assignment_ms)


async def run(
    session, ledger, account_ref, *, size=None, credential_scope=None, dispatch_id=None,
    budget_hours=None,
):
    """Run one reviewed fixture with an authenticated, operator-approved MCP session."""
    target = Target(
        provider_id="google-colab",
        plan_id="free",
        resource_id="nvidia-t4",
        device_kind="gpu",
        hardware="tesla-t4",
        account_ref=account_ref,
    )
    return await _run(
        session,
        ledger,
        pilot_decision(target),
        workload_for(size),
        fixture_source(size),
        credential_scope,
        profile="t4",
        dispatch_id=dispatch_id,
        budget_hours=budget_hours,
        measure=lambda stdout, assignment: measure_fixture(
            stdout, "colab-remote-mcp", assignment, size
        ),
    )


async def run_capacity(
    session, ledger, account_ref, *, credential_scope, dispatch_id=None, budget_hours=None
):
    """Run the same reviewed capacity fixture on one Colab Free T4."""
    if not credential_scope:
        raise ValueError("This pilot requires a credential scope for recovery")
    fixture = await asyncio.to_thread(t4_capacity_probe.prepare)
    return await _run_prepared_t4(
        session, ledger, account_ref, credential_scope, dispatch_id, fixture, budget_hours
    )


async def run_similarity(
    session, ledger, account_ref, *, batch, credential_scope, dispatch_id, budget_hours=None
):
    """Execute a validated vector batch through the same owned T4 lifecycle."""
    if not credential_scope:
        raise ValueError("This pilot requires a credential scope for recovery")
    return await _run_prepared_t4(
        session, ledger, account_ref, credential_scope, dispatch_id,
        t4_vector_workload.prepare(batch), budget_hours,
    )


async def _run_prepared_t4(session, ledger, account_ref, credential_scope, dispatch_id, fixture, budget_hours):
    target = Target(
        provider_id="google-colab",
        plan_id="free",
        resource_id="nvidia-t4",
        device_kind="gpu",
        hardware="tesla-t4",
        account_ref=account_ref,
    )
    workload, source, decide, measure = fixture
    return await _run(
        session,
        ledger,
        decide(target),
        workload,
        source,
        credential_scope,
        profile="t4",
        dispatch_id=dispatch_id,
        budget_hours=budget_hours,
        measure=measure,
    )


async def run_tensor_probe(
    session,
    ledger,
    account_ref,
    *,
    credential_scope,
    profile: ColabProfile = "tpu-v5e1",
):
    """Run the fixed tensor probe with an approved Colab Free accelerator session."""
    if not credential_scope:
        raise ValueError("This pilot requires a credential scope for recovery")
    backend, resource, hardware = {
        "tpu-v5e1": ("tpu", "tpu-v5e-1", "tpu-v5e-1"),
        "t4": ("gpu", "nvidia-t4", "tesla-t4"),
    }[profile]
    target = Target(
        provider_id="google-colab",
        plan_id="free",
        resource_id=resource,
        device_kind=backend,
        hardware=hardware,
        account_ref=account_ref,
    )
    workload = colab_tensor_fixture.WORKLOAD
    decision = RoutingDecision(
        alternatives=(
            Alternative(
                implementation=Implementation(
                    implementation_id=colab_tensor_fixture.FIXTURE_ID,
                    capability=workload.capability,
                    engine="jax-xla",
                    device_kind=backend,
                    precision=workload.precision,
                ),
                target=target,
            ),
        ),
        selected_index=0,
        rationale="operator-approved-provider-pilot",
    )
    return await _run(
        session,
        ledger,
        decision,
        workload,
        colab_tensor_fixture.fixture_source(backend),
        credential_scope,
        profile=profile,
        measure=lambda stdout, _: colab_tensor_fixture.measure_fixture(
            stdout, backend=backend
        ),
    )


class E5ReferenceUnavailable(Exception):
    """The reviewed fixture or its local CPU reference could not be prepared."""


async def prepare_e5_probe(*, bootstrap=False):
    try:
        source = e5_pilot_fixture.fixture_source(bootstrap=bootstrap)
        reference = await asyncio.to_thread(e5_pilot_fixture.local_reference)
    except (
        OSError,
        ValueError,
        RuntimeError,
        ImportError,
        TimeoutExpired,
        PoolError,
    ) as error:
        raise E5ReferenceUnavailable("The local E5 reference is unavailable") from error
    return source, reference


async def run_e5_probe(
    session,
    ledger,
    account_ref,
    *,
    credential_scope,
    prepared,
    dispatch_id=None,
    budget_hours=None,
):
    """Run the fixed public E5 workload on one approved Colab Free T4."""
    if not credential_scope:
        raise ValueError("This pilot requires a credential scope for recovery")
    code, reference = prepared
    target = Target(
        provider_id="google-colab",
        plan_id="free",
        resource_id="nvidia-t4",
        device_kind="gpu",
        hardware="tesla-t4",
        account_ref=account_ref,
    )
    workload = e5_pilot_fixture.WORKLOAD
    decision = RoutingDecision(
        alternatives=(
            Alternative(
                implementation=Implementation(
                    implementation_id=e5_pilot_fixture.FIXTURE_ID,
                    capability=workload.capability,
                    revision=e5_pilot_fixture.MODEL_REVISION,
                    engine="onnx-cuda",
                    device_kind="gpu",
                    semantics=workload.semantics,
                    precision=workload.precision,
                    representation=workload.representation,
                ),
                target=target,
            ),
        ),
        selected_index=0,
        rationale="operator-approved-provider-pilot",
    )
    return await _run(
        session,
        ledger,
        decision,
        workload,
        code,
        credential_scope,
        profile="t4",
        measure=lambda stdout, _: e5_pilot_fixture.measure_fixture(stdout, reference),
        dispatch_id=dispatch_id,
        budget_hours=budget_hours,
    )


async def _run(
    session,
    ledger,
    decision,
    workload,
    code,
    credential_scope,
    *,
    profile: ColabProfile,
    measure,
    dispatch_id=None,
    budget_hours=None,
):
    created_at = utcnow()
    target = decision.selection.target
    if target.account_ref is None:
        raise ValueError("A provider pilot requires an account reference")
    session = ObservedColabSession(session)
    attempt = DurableAttempt(
        ledger,
        dispatch_id or uuid4().hex,
        0,
        workload,
        source="provider-pilot",
        created_at=created_at,
        attempt_id=dispatch_id,
        decision=decision if dispatch_id is not None else None,
    )
    submitted = False
    try:
        if budget_hours is None:
            budget_hours = colab_limit(
                os.environ.get("HPC_COLAB_TPU_BUDGET_HOURS", "0") if profile == "tpu-v5e1"
                else os.environ.get("HPC_COLAB_BUDGET_HOURS")
            )
        hpc_accounts.check_colab_approval(target.account_ref, credential_scope, profile, workload)
        summary = await provider_mcp.describe_tools(session, "google-colab")
        summary["observations"] = await provider_mcp.account_evidence(
            session, "google-colab", summary["tools"]
        )
        plan = ColabPilotPlan.from_readiness(
            provider_mcp.colab_remote_readiness(summary, profile=profile),
            profile=profile,
        )
        with external_slot(ledger):
            if ledger.has_unresolved_provider_pilot(target):
                raise RuntimeError(
                    "An unresolved pilot needs reconciliation before allocating again"
                )
            check_colab_hours(ledger, target.account_ref, budget_hours, resource=target.resource_id)
            if await _lookup(session, plan) is not None:
                raise ValueError("The generated runtime name is already in use")

            hpc_accounts.check_colab_approval(
                target.account_ref, credential_scope, profile, workload
            )
            check_colab_hours(ledger, target.account_ref, budget_hours, resource=target.resource_id)

            def recheck(db):
                if ledger.unresolved_provider_pilot(db, target):
                    raise RuntimeError("The account has an unresolved allocation")
                readiness = provider_mcp.colab_remote_readiness(summary, profile=profile)
                plan.check_readiness(readiness)

            attempt.update(
                decision=decision,
                recovery={
                    "plan": plan.model_dump(mode="json"),
                    "request": attempt.receipt.request_id,
                    "credential_scope": credential_scope,
                },
                state="allocating",
                allocation_requested_at=attempt.stamp(),
                guard=recheck,
                **session.timings(),
            )
            submitted = True
            return await _execute(session, attempt, plan, target, code, measure)
    except BaseException as error:
        if not submitted:
            if isinstance(error, (asyncio.CancelledError, KeyboardInterrupt)):
                outcome = "cancelled"
            elif isinstance(error, TimeoutError):
                outcome = "timeout"
            elif isinstance(error, (ValueError, RuntimeError)):
                outcome = "refused"
            else:
                outcome = "failed"
            try:
                attempt.update(
                    decision=decision,
                    state="final",
                    outcome=outcome,
                    error_code="local-hours-budget-exhausted" if isinstance(error, HoursExhausted) else f"colab-preflight-{outcome}",
                    ended_at=attempt.stamp(),
                    **session.timings(),
                )
            except Exception as checkpoint_error:  # noqa: BLE001 - preserve the original error
                LOG.warning(
                    "Colab preflight receipt unavailable (%s)",
                    type(checkpoint_error).__name__,
                )
        raise


async def _create_or_observe_tpu(session, plan):
    try:
        return await _call(
            session, "create_runtime", plan.create_arguments(), plan.allocation_timeout
        )
    except (TimeoutError, ProviderFailure) as error:
        timed_out = isinstance(error, TimeoutError) or str(error) == "deadline-exceeded"
        if plan.profile != "tpu-v5e1" or not timed_out:
            raise
        # A timed-out create can leave an allocated runtime. Resolve only the
        # exact name and spec from the durable intent before opening a kernel.
        late = await _lookup(session, plan)
        if late is None:
            raise
        plan.owned_assignment(late)
        connection = late.get("connectionInfo")
        if not isinstance(connection, dict) or not all(
            isinstance(connection.get(key), str) and connection[key]
            for key in ("url", "token")
        ):
            raise
        return late


async def _execute(session, attempt, plan, target, code, measure):
    requested = monotonic()
    assigned = None
    owned = None
    outcome, error_code = "failed", None
    unknown_allocation = True
    notebook_measurement = tensor_measurement = embedding_measurement = pipeline_ms = (
        None
    )
    capacity_measurement = None
    vector_measurement = None
    execution_started = None

    def record_assignment():
        attempt.update(
            state="assigned",
            target=target,
            assignment_id=colab_assignment_id(plan),
            owned=True,
            assigned_at=attempt.stamp(),
            release_status="pending",
            **session.timings(),
        )

    try:
        session.phase = "allocation"
        LOG.info("Requesting one verified Colab Free %s specification", plan.profile)
        created = await _create_or_observe_tpu(session, plan)
        owned = plan.owned_assignment(created)
        unknown_allocation = False
        assigned = monotonic()
        record_assignment()
        LOG.info("Colab assigned the exact pilot runtime")
        session.phase = "session"
        kernel = await _call(
            session, "create_session", owned.create_session_arguments(), 30
        )
        identity = owned.execution_identity(kernel)
        attempt.update(
            state="running", execution_started_at=attempt.stamp(), **session.timings()
        )
        execution_started = monotonic()
        session.phase = "execution"
        result = await _call(session, "execute_code", {**identity, "code": code}, 75)
        measurement, pipeline_ms = _measure(
            result, identity, (assigned - requested) * 1000, measure
        )
        if isinstance(measurement, TensorProbeMeasurement):
            tensor_measurement = measurement
        elif isinstance(measurement, TensorCapacityMeasurement):
            capacity_measurement = measurement
        elif isinstance(measurement, EmbeddingProbeMeasurement):
            embedding_measurement = measurement
        elif isinstance(measurement, VectorMeasurement):
            vector_measurement = measurement
        else:
            notebook_measurement = measurement
        outcome = "completed"
    except ProviderFailure as error:
        error_code = str(error)
        if owned is None and error_code in {
            "permission-denied",
            "unauthenticated",
            "invalid-argument",
            "already-exists",
            "resource-exhausted",
            "failed-precondition",
        }:
            outcome, unknown_allocation = "refused", False
        elif error_code == "deadline-exceeded":
            outcome = "timeout"
    except TimeoutError:
        outcome, error_code = "timeout", "tool-timeout"
    except asyncio.CancelledError:
        outcome, error_code = "cancelled", "operator-cancelled"
        raise
    except e5_pilot_fixture.E5ProbeFailure as error:
        error_code = str(error)
    except Exception:  # noqa: BLE001 - redact unexpected work or storage failures before cleanup
        error_code = "pilot-failed"
    finally:
        elapsed_ms = (
            (monotonic() - execution_started) * 1000
            if execution_started is not None
            else None
        )
        if unknown_allocation:
            session.phase = "allocation"
            try:
                delayed = await _lookup(session, plan)
                if delayed is not None:
                    owned = plan.owned_assignment(delayed)
                    assigned, unknown_allocation = monotonic(), False
                    record_assignment()
            except Exception as error:  # noqa: BLE001 - stop and retain the unresolved intent
                LOG.warning(
                    "Colab allocation recovery unavailable (%s)", type(error).__name__
                )
        ended_at = attempt.stamp()
        checkpoint = None
        try:
            attempt.update(
                state="final",
                outcome=outcome,
                error_code=error_code,
                ended_at=ended_at,
                allocation_unknown=unknown_allocation,
                elapsed_ms=elapsed_ms,
                worker_pipeline_ms=pipeline_ms,
                notebook_measurement=notebook_measurement,
                tensor_measurement=tensor_measurement,
                tensor_capacity_measurement=capacity_measurement,
                embedding_measurement=embedding_measurement,
                vector_measurement=vector_measurement,
                **session.timings(),
            )
            checkpoint = attempt.receipt.sequence
        except Exception as error:  # noqa: BLE001 - cleanup still runs after storage failure
            LOG.warning(
                "Pilot outcome checkpoint unavailable (%s)", type(error).__name__
            )
        release_requested_at = released_at = teardown_ms = None
        release_status = "unassigned"
        if owned is not None:
            session.phase = "release"
            release_requested_at = attempt.stamp()
            teardown_start = monotonic()
            LOG.info("Releasing the pilot runtime and verifying absence")
            confirmed = await _release(session, owned)
            teardown_ms = (monotonic() - teardown_start) * 1000
            release_status = "confirmed" if confirmed else "unknown"
            if confirmed:
                released_at = attempt.stamp()
                if notebook_measurement is not None:
                    released = monotonic()
                    notebook_measurement = notebook_measurement.model_copy(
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
            allocation_unknown=unknown_allocation,
            release_status=release_status,
            release_requested_at=release_requested_at,
            released_at=released_at,
            teardown_ms=teardown_ms,
            elapsed_ms=elapsed_ms,
            worker_pipeline_ms=pipeline_ms,
            notebook_measurement=notebook_measurement,
            tensor_measurement=tensor_measurement,
            tensor_capacity_measurement=capacity_measurement,
            embedding_measurement=embedding_measurement,
            vector_measurement=vector_measurement,
            **session.timings(),
        )
    return attempt.receipt
