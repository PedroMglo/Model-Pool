"""Operator-supervised qualification of the fixed Colab Free T4 fixture."""

import asyncio
import logging
from time import monotonic
from uuid import uuid4

from model_pool_mcp.compute import provider_mcp
from model_pool_mcp.compute.colab_headless import ColabT4Plan
from model_pool_mcp.compute.colab_transport import (
    ProviderFailure,
    _call,
    _lookup,
    _release,
)
from model_pool_mcp.compute.contracts import Target, utcnow
from model_pool_mcp.compute.recovery import colab_assignment_id
from model_pool_mcp.compute.lifecycle import DurableAttempt, external_slot
from scripts.t4_pilot_fixture import (
    workload_for,
    fixture_source,
    measure_fixture,
    pilot_decision,
)

LOG = logging.getLogger(__name__)


def _measure(result, identity, assignment_ms, size):
    if (
        result.get("executionId") != identity["executionId"]
        or result.get("executionError")
        or result.get("outputTruncated")
    ):
        raise ValueError("The provider did not return a complete successful execution")
    return measure_fixture(result["stdout"], "colab-remote-mcp", assignment_ms, size)


async def run(session, ledger, account_ref, *, size=None, credential_scope=None):
    """Run one reviewed fixture with an authenticated, operator-approved MCP session."""
    created_at = utcnow()
    code = fixture_source(size)
    target = Target(
        provider_id="google-colab",
        plan_id="free",
        resource_id="nvidia-t4",
        device_kind="gpu",
        hardware="tesla-t4",
        account_ref=account_ref,
    )
    decision = pilot_decision(target)
    summary = await provider_mcp.describe_tools(session, "google-colab")
    summary["observations"] = await provider_mcp.account_evidence(
        session, "google-colab", summary["tools"]
    )
    plan = ColabT4Plan.from_readiness(provider_mcp.colab_remote_readiness(summary))
    with external_slot(ledger):
        if ledger.has_unresolved_provider_pilot(target):
            raise RuntimeError(
                "An unresolved pilot needs reconciliation before allocating again"
            )
        if await _lookup(session, plan) is not None:
            raise ValueError("The generated runtime name is already in use")
        attempt = DurableAttempt(
            ledger,
            uuid4().hex,
            0,
            workload_for(size),
            source="provider-pilot",
            created_at=created_at,
        )
        attempt.update(
            decision=decision,
            recovery={
                "plan": plan.model_dump(mode="json"),
                "request": attempt.receipt.request_id,
                "credential_scope": credential_scope,
            },
            state="allocating",
            allocation_requested_at=attempt.stamp(),
        )
        return await _execute(session, attempt, plan, target, code, size)


async def _execute(session, attempt, plan, target, code, size):
    requested = monotonic()
    assigned = None
    owned = None
    outcome, error_code = "failed", None
    unknown_allocation = True
    measurement, pipeline_ms = None, None
    execution_started = None

    def record_assignment():
        attempt.update(
            state="assigned",
            target=target,
            assignment_id=colab_assignment_id(plan),
            owned=True,
            assigned_at=attempt.stamp(),
            release_status="pending",
        )

    try:
        LOG.info("Requesting one verified Colab Free T4 specification")
        created = await _call(session, "create_runtime", plan.create_arguments(), 100)
        owned = plan.owned_assignment(created)
        unknown_allocation = False
        assigned = monotonic()
        record_assignment()
        LOG.info("Colab assigned the exact pilot runtime")
        kernel = await _call(
            session, "create_session", owned.create_session_arguments(), 30
        )
        identity = owned.execution_identity(kernel)
        attempt.update(state="running", execution_started_at=attempt.stamp())
        execution_started = monotonic()
        result = await _call(session, "execute_code", {**identity, "code": code}, 75)
        measurement, pipeline_ms = _measure(
            result, identity, (assigned - requested) * 1000, size
        )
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
    except Exception:  # noqa: BLE001 - redact unexpected work or storage failures before cleanup
        error_code = "pilot-failed"
    finally:
        elapsed_ms = (
            (monotonic() - execution_started) * 1000
            if execution_started is not None
            else None
        )
        if unknown_allocation:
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
                notebook_measurement=measurement,
            )
            checkpoint = attempt.receipt.sequence
        except Exception as error:  # noqa: BLE001 - cleanup still runs after storage failure
            LOG.warning(
                "Pilot outcome checkpoint unavailable (%s)", type(error).__name__
            )
        release_requested_at = released_at = teardown_ms = None
        release_status = "unassigned"
        if owned is not None:
            release_requested_at = attempt.stamp()
            teardown_start = monotonic()
            LOG.info("Releasing the pilot runtime and verifying absence")
            confirmed = await _release(session, owned)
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
            allocation_unknown=unknown_allocation,
            release_status=release_status,
            release_requested_at=release_requested_at,
            released_at=released_at,
            teardown_ms=teardown_ms,
            elapsed_ms=elapsed_ms,
            worker_pipeline_ms=pipeline_ms,
            notebook_measurement=measurement,
        )
    return attempt.receipt
