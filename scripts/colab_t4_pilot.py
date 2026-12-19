"""Operator-supervised qualification of the fixed Colab Free T4 fixture."""

import asyncio
import hashlib
import json
import logging
import math
import re
from pathlib import Path
from time import monotonic

from mcp.shared.exceptions import McpError

from model_pool_mcp.compute import provider_mcp
from model_pool_mcp.compute.colab_headless import ColabT4Plan
from model_pool_mcp.compute.contracts import (
    Alternative,
    Implementation,
    NotebookMeasurement,
    RoutingDecision,
    Target,
    Workload,
)
from model_pool_mcp.compute.lifecycle import DurableAttempt, external_slot

FIXTURE = (
    Path(__file__).resolve().parents[1]
    / "examples/compute/kaggle-t4-qualification.ipynb"
)
FIXTURE_SHA256 = "60ea3e70b69f33478681ee48b1921071c080ae8da22c2c53370a649b29b4a97e"
IMPLEMENTATION = "model-pool-t4-binary-classification-v1"
LOG = logging.getLogger(__name__)
WORKLOAD = Workload(
    capability="classify-synthetic-fixture",
    workload_class="synthetic-t4-binary-classification",
    size=2560,
    unit="items",
    visibility="synthetic",
    precision="fp32",
)


class ProviderFailure(Exception):
    """A stable provider status that excludes raw responses and credentials."""


def fixture_source():
    raw = FIXTURE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FIXTURE_SHA256:
        raise ValueError("The reviewed notebook changed")
    (cell,) = [cell for cell in json.loads(raw)["cells"] if cell["cell_type"] == "code"]
    return "".join(cell["source"]).replace(
        'PROFILE = "kaggle-t4-x2"', 'PROFILE = "colab-t4"', 1
    )


def _failure(payload):
    if (
        isinstance(payload, str)
        and payload.strip() == "Requested entity was not found."
    ):
        return ProviderFailure("not-found")
    text = json.dumps(payload, default=str)[:16000]
    match = re.search(
        r"\b(NOT_FOUND|FAILED_PRECONDITION|RESOURCE_EXHAUSTED|PERMISSION_DENIED|"
        r"UNAUTHENTICATED|INVALID_ARGUMENT|ALREADY_EXISTS|DEADLINE_EXCEEDED)\b",
        text,
        re.IGNORECASE,
    )
    if match:
        return ProviderFailure(match[1].lower().replace("_", "-"))
    if re.search(
        r'\b404\s*[: -]?\s*(?:runtime\b[^"\n]*?\s)?not found\b', text, re.IGNORECASE
    ):
        return ProviderFailure("not-found")
    return ProviderFailure("provider-error")


async def _call(session, tool, args, timeout):
    try:
        async with asyncio.timeout(timeout):
            result = await session.call_tool(tool, args)
    except McpError as error:
        raise _failure(error.error.model_dump()) from None
    payload = provider_mcp._tool_payload(result)
    if result.isError:
        raise _failure(payload)
    return payload


async def _lookup(session, plan):
    try:
        runtime = await _call(session, "get_runtime", {"name": plan.runtime_name}, 10)
    except ProviderFailure as error:
        if str(error) == "not-found":
            return None
        raise
    if not isinstance(runtime, dict) or runtime.get("name") != plan.runtime_name:
        raise ValueError("The lookup did not identify the exact requested runtime")
    return runtime


async def _release(session, owned):
    for _ in range(2):
        try:
            await _call(session, "delete_runtime", owned.delete_arguments(), 15)
        except Exception as error:  # noqa: BLE001 - verify independently after any lost acknowledgement
            LOG.warning(
                "Colab deletion acknowledgement unavailable (%s)", type(error).__name__
            )
        try:
            if await _lookup(session, owned.plan) is None:
                return True
        except Exception as error:  # noqa: BLE001 - preserve unresolved state on any lookup failure
            LOG.warning("Colab release lookup unavailable (%s)", type(error).__name__)
    return False


def _measure(result, identity, assignment_ms):
    if (
        result.get("executionId") != identity["executionId"]
        or result.get("executionError")
        or result.get("outputTruncated")
    ):
        raise ValueError("The provider did not return a complete successful execution")
    report = json.loads(result["stdout"])
    (row,) = report["results"]
    if (
        report["fixture"] != IMPLEMENTATION
        or report["profile"] != "colab-t4"
        or report["data"] != "synthetic"
        or (report["train_samples"], report["test_samples"]) != (2048, 512)
        or row["device"] != "cuda:0"
        or "T4" not in row["hardware"]
        or row["held_out_accuracy"] < 0.90
    ):
        raise ValueError("The output did not match the reviewed T4 fixture")
    measurement = NotebookMeasurement(
        fixture_id=IMPLEMENTATION,
        engine_version=re.sub(r"[^a-z0-9._-]", "-", report["pytorch"].lower()),
        precision=report["precision"],
        confirmation_source="colab-remote-mcp",
        held_out_accuracy=row["held_out_accuracy"],
        training_samples=report["train_samples"],
        held_out_samples=report["test_samples"],
        setup_ms=row["setup_wall_seconds"] * 1000,
        computation_wall_ms=row["computation_wall_seconds"] * 1000,
        device_stream_elapsed_ms=row["gpu_stream_elapsed_seconds"] * 1000,
        peak_tensor_bytes=row["peak_pytorch_tensor_bytes"],
        free_device_bytes_before=row["free_before_bytes"],
        total_device_bytes=row["total_device_bytes"],
        allocation_request_to_assignment_observation_ms=assignment_ms,
    )
    pipeline_ms = row["pipeline_wall_seconds"] * 1000
    if (
        not math.isfinite(pipeline_ms)
        or pipeline_ms < measurement.setup_ms + measurement.computation_wall_ms
    ):
        raise ValueError("Inconsistent fixture pipeline measurement")
    return measurement, pipeline_ms


async def run(session, ledger, account_ref):
    """Run one reviewed fixture with an authenticated, operator-approved MCP session."""
    code = fixture_source()
    target = Target(
        provider_id="google-colab",
        plan_id="free",
        resource_id="nvidia-t4",
        device_kind="gpu",
        hardware="tesla-t4",
        account_ref=account_ref,
    )
    decision = RoutingDecision(
        alternatives=(
            Alternative(
                implementation=Implementation(
                    implementation_id=IMPLEMENTATION,
                    capability=WORKLOAD.capability,
                    engine="pytorch",
                    device_kind="gpu",
                    precision="fp32",
                ),
                target=target,
            ),
        ),
        selected_index=0,
        rationale="operator-approved-provider-pilot",
    )
    summary = await provider_mcp.describe_tools(session, "google-colab")
    summary["observations"] = await provider_mcp.account_evidence(
        session, "google-colab", summary["tools"]
    )
    plan = ColabT4Plan.from_readiness(provider_mcp.colab_remote_readiness(summary))
    with external_slot(ledger):
        if ledger.has_unresolved_provider_pilot():
            raise RuntimeError(
                "An unresolved pilot needs reconciliation before allocating again"
            )
        if await _lookup(session, plan) is not None:
            raise ValueError("The generated runtime name is already in use")
        attempt = DurableAttempt(
            ledger, plan.request_id.hex, 0, WORKLOAD, source="provider-pilot"
        )
        attempt.update(
            decision=decision,
            state="allocating",
            allocation_requested_at=attempt.stamp(),
        )
        return await _execute(session, attempt, plan, target, code)


async def _execute(session, attempt, plan, target, code):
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
            assignment_id=plan.request_id.hex,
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
            result, identity, (assigned - requested) * 1000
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
            state="final",
            outcome=outcome,
            error_code=error_code,
            ended_at=attempt.stamp(),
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
