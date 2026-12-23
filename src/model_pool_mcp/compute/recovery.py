"""Provider-pilot reconciliation. Remote handles are private ledger data."""

import asyncio
import hashlib
import os
import re
from importlib import import_module

from .colab_headless import ColabPilotPlan
from .contracts import utcnow
from .lifecycle import external_slot


def scope(receipt):
    selection = receipt.decision.selection if receipt.decision else None
    return receipt.target or (selection.target if selection else None)


def unresolved(receipt):
    return (
        receipt.allocation_unknown
        or receipt.state == "allocating"
        or receipt.release_status in ("pending", "failed", "unknown")
    )


def inspect(ledger, attempt_id):
    if not re.fullmatch(r"[a-f0-9]{32}", attempt_id):
        raise ValueError("Provide a 32-character compute attempt ID")
    receipt, handle = ledger.attempt(attempt_id)
    if receipt is None:
        raise ValueError("Compute attempt not found")
    return {
        "receipt": receipt.model_dump(mode="json"),
        "resource_status": (
            "inspection-required"
            if unresolved(receipt) and handle
            else "missing-recovery-evidence"
            if unresolved(receipt)
            else "reserved-not-submitted"
            if receipt.state == "planned" and receipt.credit
            else receipt.release_status
        ),
    }


def _update(ledger, receipt, *, handle=None, **changes):
    updated = receipt.model_copy(update={"sequence": receipt.sequence + 1, **changes})
    if not ledger.save(updated, recovery=handle, previous=receipt.sequence):
        raise ValueError("The attempt changed. Read the updated receipt and retry.")
    return updated


def colab_assignment_id(plan):
    return hashlib.sha256(plan.runtime_name.encode()).hexdigest()[:32]


def colab_credential_scope(quota_project, token, *, refresh_grant=None):
    identity = (
        f"refresh-grant\0{quota_project}\0{refresh_grant}"
        if refresh_grant
        else f"{quota_project}\0{token}"
    )
    return hashlib.sha256(identity.encode()).hexdigest()


async def _colab(client, receipt, handle, credential_scope):
    from .colab_transport import _lookup, _release

    plan = ColabPilotPlan.model_validate(handle["plan"])
    if (
        handle["request"] != receipt.request_id
        or scope(receipt).resource_id != plan.resource_id
    ):
        raise ValueError("Colab recovery intent does not match the attempt")
    runtime = await _lookup(client, plan)
    if runtime is None:
        status = "allocation-uncertain"
        if receipt.owned:
            # GET is scoped to the requesting user. Absence from a different
            # credential cannot confirm that the original owner's runtime is gone.
            status = (
                "confirmed"
                if credential_scope
                and credential_scope == handle.get("credential_scope")
                else "release-uncertain"
            )
        return status, None, None
    owned = plan.owned_assignment(runtime)
    if receipt.owned and receipt.assignment_id != colab_assignment_id(plan):
        raise ValueError("Colab assignment does not match the attempt")
    return ("present", colab_assignment_id(plan), lambda: _release(client, owned))


async def _modal(client, receipt, handle, **connection):
    from .modal_transport import _recover, _release, workspace_name

    if (
        handle.get("workspace")
        and await workspace_name(client, **connection) != handle["workspace"]
    ):
        raise ValueError(
            "The authenticated Modal workspace differs from the original workspace"
        )
    existing = handle.get("sandbox_id")
    if existing is None:
        sandbox = await _recover(
            client,
            handle["app_id"],
            {"model-pool-pilot": handle["tag"]},
            **connection,
        )
        if sandbox is None:
            return "allocation-uncertain", None, None
        existing = sandbox.object_id
        handle = {**handle, "sandbox_id": existing}
    else:
        sandbox = client.Sandbox.from_id(existing, **connection)
    if (
        not isinstance(existing, str)
        or not existing.startswith("sb-")
        or sandbox.object_id != existing
    ):
        raise ValueError("Modal lookup returned a different assignment")
    assignment_id = hashlib.sha256(existing.encode()).hexdigest()[:32]
    if receipt.owned and receipt.assignment_id != assignment_id:
        raise ValueError("Modal assignment does not match the attempt")
    async with asyncio.timeout(15):
        stopped = await sandbox.poll.aio() is not None
    if stopped:
        return "confirmed", assignment_id, handle
    return (
        "present",
        assignment_id,
        (handle, lambda: _release(client, sandbox, **connection)),
    )


async def reconcile(
    ledger,
    attempt_id,
    client,
    *,
    release=False,
    credential_scope=None,
    modal_client=None,
):
    """Observe the exact provider resource and mutate it only on explicit release."""
    with external_slot(ledger):
        receipt, handle = ledger.attempt(attempt_id)
        if receipt is None or handle is None or receipt.source != "provider-pilot":
            raise ValueError("No private provider recovery intent for this attempt")
        target = scope(receipt)
        if target is None:
            raise ValueError("Missing recovery account scope")
        if not unresolved(receipt):
            if (
                release
                and receipt.state == "planned"
                and receipt.credit
                and target.provider_id == "modal"
                and handle.get("app_id") is None
            ):
                receipt = _update(
                    ledger,
                    receipt,
                    state="final",
                    outcome="interrupted",
                    ended_at=utcnow(),
                    credit=receipt.credit.model_copy(
                        update={"status": "not-submitted"}
                    ),
                )
            return {
                "receipt": receipt.model_dump(mode="json"),
                "resource_status": receipt.release_status,
            }

        call_timings = None
        if target.provider_id == "modal":
            connection = {"client": modal_client} if modal_client is not None else {}
            status, assignment, proof = await _modal(
                client, receipt, handle, **connection
            )
            if status == "present":
                handle, cleanup = proof
            elif status == "confirmed":
                handle = proof
        elif target.provider_id == "google-colab":
            from .colab_transport import ObservedColabSession

            session = ObservedColabSession(
                client,
                calls=receipt.colab_mcp_calls,
                omitted=receipt.colab_mcp_calls_omitted,
            )
            session.phase = "recovery"
            call_timings = session.timings
            status, assignment, cleanup = await _colab(
                session, receipt, handle, credential_scope
            )
        else:
            raise ValueError("No provider recovery transport for this attempt")
        observed = max(
            filter(
                None,
                (
                    utcnow(),
                    receipt.created_at,
                    receipt.ended_at,
                    receipt.assigned_at,
                    receipt.release_requested_at,
                ),
            )
        )
        if assignment and not receipt.owned:
            # Persist the new proof before a destructive provider call. The original
            # end timestamp bounds observation of a late assignment in the receipt.
            receipt = _update(
                ledger,
                receipt,
                handle=handle,
                target=target,
                assignment_id=assignment,
                assigned_at=receipt.ended_at or observed,
                owned=True,
                allocation_unknown=False,
                release_status="pending",
                state="final",
                outcome=receipt.outcome or "interrupted",
                ended_at=receipt.ended_at or observed,
                **(call_timings() if call_timings else {}),
            )
        requested = None
        if status == "present" and release:
            requested = observed
            receipt = _update(
                ledger,
                receipt,
                release_requested_at=requested,
                **(call_timings() if call_timings else {}),
            )
            status = "confirmed" if await cleanup() else "unknown"
            if status == "unknown":
                receipt = _update(
                    ledger,
                    receipt,
                    release_status="unknown",
                    **(call_timings() if call_timings else {}),
                )
        if status == "confirmed" and receipt.release_status != "confirmed":
            released = max(observed, utcnow())
            measurement = receipt.notebook_measurement
            if measurement:
                measurement = measurement.model_copy(
                    update={
                        "observed_assignment_to_release_ms": (
                            released - receipt.assigned_at
                        ).total_seconds()
                        * 1000,
                        "allocation_request_to_release_observation_ms": (
                            released - receipt.allocation_requested_at
                        ).total_seconds()
                        * 1000,
                    }
                )
            receipt = _update(
                ledger,
                receipt,
                state="final",
                outcome=receipt.outcome or "interrupted",
                ended_at=receipt.ended_at or observed,
                release_status="confirmed",
                released_at=released,
                notebook_measurement=measurement,
                teardown_ms=(released - requested).total_seconds() * 1000
                if requested
                else receipt.teardown_ms,
                **(call_timings() if call_timings else {}),
            )
        return {"receipt": receipt.model_dump(mode="json"), "resource_status": status}


async def connected_reconcile(
    ledger, attempt_id, account_ref, *, release=False, quota_project=None
):
    """Use only the explicitly selected account and existing provider credentials."""
    receipt, handle = ledger.attempt(attempt_id)
    target = scope(receipt) if receipt else None
    if handle is None or target is None or target.account_ref != account_ref:
        raise ValueError("Select the account alias recorded on the attempt")
    if not unresolved(receipt):
        return await reconcile(ledger, attempt_id, None, release=release)
    if target.provider_id == "modal":
        try:
            modal = import_module("modal")
        except ImportError:
            raise ValueError(
                "The operator's Modal SDK environment is required"
            ) from None
        return await reconcile(ledger, attempt_id, modal, release=release)
    from . import provider_mcp

    if target.provider_id != "google-colab":
        raise ValueError("No provider recovery transport for this attempt")
    if not quota_project or not provider_mcp.GOOGLE_PROJECT.fullmatch(quota_project):
        raise ValueError("Provide the approved Colab quota project")
    token = os.environ.get(provider_mcp.TOKEN_ENV["google-colab"], "")
    if not token or not token.isascii() or any(char.isspace() for char in token):
        raise ValueError("An existing official Colab token is required")
    headers = {"Authorization": f"Bearer {token}", "x-goog-user-project": quota_project}
    async with provider_mcp._session("google-colab", headers=headers) as session:
        await provider_mcp.describe_tools(session, "google-colab")
        return await reconcile(
            ledger,
            attempt_id,
            session,
            release=release,
            credential_scope=colab_credential_scope(quota_project, token),
        )
