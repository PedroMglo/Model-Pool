"""Independent stdio MCP server for approved GPU workloads."""

import argparse
import asyncio
import json
import logging
import os
import re
from datetime import date
from functools import partial
from importlib.util import find_spec
from pathlib import Path
from typing import Literal
from uuid import UUID

from anyio import CancelScope
from mcp.server.fastmcp import FastMCP
from pydantic import UUID4

from model_pool_mcp.compute import provider_mcp
from model_pool_mcp.compute.account_evidence import AccountEvidence
from model_pool_mcp.compute.contracts import (
    Contract,
    EmbeddingProbeMeasurement,
    NotebookMeasurement,
    OpaqueId,
    TensorCapacityMeasurement,
    VectorMeasurement,
    utcnow,
)
from model_pool_mcp.compute.hour_budget import colab_limit
from model_pool_mcp.compute.ledger import DuplicateDispatch, Ledger
from model_pool_mcp.compute.recovery import (
    colab_credential_scope,
    reconcile,
    scope,
    unresolved,
)
from scripts import (
    colab_t4_pilot,
    e5_pilot_fixture,
    hpc_accounts,
    hpc_batch,
    hpc_usage,
    modal_t4_pilot,
    t4_capacity_fixture,
    t4_pilot_fixture,
    t4_vector_workload,
)
from scripts.hpc_batch import Provider
from scripts.t4_vector_workload import VectorBatch

LOG = logging.getLogger(__name__)
API_VERSION = "1.0.0"
Workload = Literal[
    "t4-classifier-v1",
    "t4-matrix-capacity-v1",
    "t4-vector-similarity-v1",
    "e5-near-limit-passages-v1",
]
WORKLOAD_CLASSES = {
    "t4-classifier-v1": t4_pilot_fixture.WORKLOAD.workload_class,
    "t4-matrix-capacity-v1": t4_capacity_fixture.FIXTURE,
    t4_vector_workload.FIXTURE: t4_vector_workload.FIXTURE,
    e5_pilot_fixture.FIXTURE_ID: e5_pilot_fixture.WORKLOAD.workload_class,
}
COLAB_SCOPES = (
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/colaboratory",
)

mcp = FastMCP("HPC MCP")


class ProviderConfiguration(Contract):
    configuration: str
    workloads: tuple[Workload, ...]
    account_profiles: tuple[OpaqueId, ...] = ()


class Capabilities(Contract):
    schema_version: Literal["1.0.0"] = API_VERSION
    providers: dict[Provider, ProviderConfiguration]


class Job(Contract):
    schema_version: Literal["1.0.0"] = API_VERSION
    job_id: UUID4
    status: Literal[
        "pending",
        "completed",
        "refused",
        "failed",
        "reconciliation-required",
        "not-found",
    ]
    provider: Provider | None = None
    account: OpaqueId | None = None
    workload: Workload | None = None
    state: (
        Literal["planned", "allocating", "assigned", "running", "releasing", "final"]
        | None
    ) = None
    error_code: str | None = None
    release_status: str | None = None
    execution_ms: float | None = None
    teardown_ms: float | None = None
    receipt_duration_ms: float | None = None
    input_sha256: str | None = None
    measurement: (
        NotebookMeasurement
        | TensorCapacityMeasurement
        | VectorMeasurement
        | EmbeddingProbeMeasurement
        | None
    ) = None


class Recovery(Contract):
    resource_status: str
    job: Job


def _ledger():
    configured = os.environ.get("HPC_HOME")
    if configured:
        base = Path(configured).expanduser()
        if not base.is_dir():
            raise OSError("The configured HPC store is unavailable")
    else:
        base = Path.home() / ".local/share/hpc-mcp"
    return Ledger(base)


def _provider_config(provider, requested_account=None, *, dispatch=True):
    prefix = "HPC_COLAB" if provider == "google-colab" else "HPC_MODAL"
    default_account = os.environ.get(f"{prefix}_ACCOUNT", "")
    account = requested_account or default_account
    if dispatch and os.environ.get("HPC_ENABLE_CLOUD") != "1":
        return "disabled", account, ""
    if not re.fullmatch(r"[a-f0-9]{32}", account):
        return "account-required", account, ""
    profile = hpc_accounts.profile(account)
    if (profile is None and account != default_account) or (
        profile is not None and profile.provider != provider
    ):
        return "account-profile-required", account, ""
    if provider == "modal":
        workspace = (
            profile.project_or_workspace
            if profile
            else os.environ.get("HPC_MODAL_WORKSPACE", "")
        )
        if not workspace:
            return "workspace-required", account, ""
        if find_spec("modal") is None:
            return "sdk-required", account, ""
        return "configured", account, workspace
    project = (
        profile.project_or_workspace
        if profile
        else os.environ.get("HPC_COLAB_BILLING_DISABLED_PROJECT", "")
    )
    if not provider_mcp.GOOGLE_PROJECT.fullmatch(project):
        return "quota-project-required", account, ""
    if not (
        profile
        or os.environ.get("HPC_COLAB_CREDENTIALS")
        or os.environ.get("HPC_COLAB_ACCESS_TOKEN")
    ):
        return "credentials-required", account, ""
    return "configured", account, project


def _refresh_colab_auth(path, quota_project):
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials

    credential = hpc_accounts.private_json(path)
    if not isinstance(credential, dict) or credential.get("type") != "authorized_user":
        raise ValueError("Expected Google authorized-user credentials")
    credentials = Credentials.from_authorized_user_info(credential, scopes=COLAB_SCOPES)
    refresh_grant = credentials.refresh_token
    if not refresh_grant:
        raise ValueError("Colab production credentials require a refresh grant")
    if not credentials.valid:
        credentials.refresh(partial(Request(), timeout=20))
    token = credentials.token
    return token, colab_credential_scope(
        quota_project, token, refresh_grant=refresh_grant
    )


async def _colab_auth(setting, account):
    profile = hpc_accounts.profile(account)
    credentials = (
        profile.credentials_file if profile else os.environ.get("HPC_COLAB_CREDENTIALS")
    )
    if credentials:
        token, credential_scope = await asyncio.to_thread(
            _refresh_colab_auth, Path(credentials).expanduser(), setting
        )
    else:
        token = os.environ.get("HPC_COLAB_ACCESS_TOKEN")
        credential_scope = colab_credential_scope(setting, token)
    if not token or not token.isascii() or any(char.isspace() for char in token):
        raise ValueError("An official Colab access token is required")
    return (
        {"Authorization": f"Bearer {token}", "x-goog-user-project": setting},
        credential_scope,
    )


async def _dispatch(provider, workload, ledger, job_id, account, setting, batch):
    capacity = workload == "t4-matrix-capacity-v1"
    if provider == "modal":
        import modal

        async with hpc_accounts.modal_client(
            modal, hpc_accounts.profile(account)
        ) as client:
            connection = {"client": client} if client is not None else {}
            if batch is not None:
                return await modal_t4_pilot.run_similarity(
                    modal,
                    ledger,
                    account,
                    batch=batch,
                    workspace=setting,
                    dispatch_id=job_id,
                    **connection,
                )
            run = modal_t4_pilot.run_capacity if capacity else modal_t4_pilot.run
            return await run(
                modal,
                ledger,
                account,
                workspace=setting,
                dispatch_id=job_id,
                **connection,
            )

    budget = colab_limit(os.environ.get("HPC_COLAB_BUDGET_HOURS"))
    run = colab_t4_pilot.run_capacity if capacity else colab_t4_pilot.run
    options = {}
    if workload == e5_pilot_fixture.FIXTURE_ID:
        run = colab_t4_pilot.run_e5_probe
        options["prepared"] = await colab_t4_pilot.prepare_e5_probe(
            bootstrap=os.environ.get("HPC_E5_COLAB_BOOTSTRAP") == "1"
        )
    headers, credential_scope = await _colab_auth(setting, account)
    async with provider_mcp._session(provider, headers=headers, timeout=105) as session:
        if batch is not None:
            return await colab_t4_pilot.run_similarity(
                session,
                ledger,
                account,
                batch=batch,
                credential_scope=credential_scope,
                dispatch_id=job_id,
                budget_hours=budget,
            )
        return await run(
            session,
            ledger,
            account,
            credential_scope=credential_scope,
            dispatch_id=job_id,
            budget_hours=budget,
            **options,
        )


def _observe(ledger, job_id: UUID):
    receipt, _ = ledger.attempt(job_id.hex)
    if (
        receipt is None
        or receipt.source != "provider-pilot"
        or receipt.request_id != job_id.hex
    ):
        return Job(job_id=job_id, status="not-found"), None
    target = scope(receipt)
    workload = next(
        (
            name
            for name, kind in WORKLOAD_CLASSES.items()
            if kind == receipt.workload.workload_class
        ),
        None,
    )
    if (
        target is None
        or target.provider_id not in ("google-colab", "modal")
        or workload is None
    ):
        return Job(job_id=job_id, status="not-found"), None
    error_code = receipt.error_code
    if receipt.state != "final":
        if hpc_batch.worker_active(ledger, f"dispatch-{job_id.hex}"):
            status = "pending"
        elif unresolved(receipt):
            status = "reconciliation-required"
            error_code = error_code or "dispatch-interrupted"
        else:
            status = "failed"
            error_code = error_code or "interrupted-before-allocation"
    elif unresolved(receipt):
        status = "reconciliation-required"
    elif receipt.outcome == "completed" and receipt.release_status == "confirmed":
        status = "completed"
    elif receipt.outcome == "refused":
        status = "refused"
    else:
        status = "failed"
    closed_at = receipt.released_at or (
        receipt.ended_at if not unresolved(receipt) else None
    )
    return Job(
        job_id=job_id,
        status=status,
        provider=target.provider_id,
        account=target.account_ref,
        workload=workload,
        state=receipt.state,
        error_code=error_code,
        release_status=receipt.release_status,
        execution_ms=receipt.elapsed_ms,
        teardown_ms=receipt.teardown_ms,
        receipt_duration_ms=(closed_at - receipt.created_at).total_seconds() * 1000
        if closed_at
        else None,
        input_sha256=receipt.workload.input_sha256,
        measurement=(
            receipt.vector_measurement
            or receipt.tensor_capacity_measurement
            or receipt.notebook_measurement
            or receipt.embedding_measurement
        )
        if status == "completed"
        else None,
    ), target.account_ref


@mcp.tool()
def hpc_capabilities() -> Capabilities:
    """List reviewed GPU workloads and local provider configuration, without allocating."""
    return Capabilities(
        providers={
            provider: ProviderConfiguration(
                configuration=_provider_config(provider)[0],
                workloads=tuple(
                    workload
                    for workload in WORKLOAD_CLASSES
                    if workload != e5_pilot_fixture.FIXTURE_ID
                    or provider == "google-colab"
                ),
                account_profiles=tuple(
                    sorted(
                        alias
                        for alias, profile in hpc_accounts.profiles().items()
                        if profile.provider == provider
                    )
                ),
            )
            for provider in ("google-colab", "modal")
        },
    )


@mcp.tool()
def hpc_status(job_id: UUID4) -> Job:
    """Read an HPC job and its release status without contacting the provider."""
    ledger = _ledger()
    job = _observe(ledger, job_id)[0]
    if job.status == "not-found" and hpc_batch.worker_active(
        ledger, f"dispatch-{job_id.hex}"
    ):
        return Job(job_id=job_id, status="pending")
    return job


def _match_job(job, recorded_account, provider, workload, account, digest):
    if (job.provider, job.workload, recorded_account, job.input_sha256) != (
        provider,
        workload,
        account,
        digest,
    ):
        return Job(job_id=job.job_id, status="refused", error_code="job-id-conflict")
    return job


@mcp.tool()
async def hpc_run(
    job_id: UUID4,
    workload: Workload,
    provider: Provider = "google-colab",
    batch: VectorBatch | None = None,
    account: OpaqueId | None = None,
) -> Job:
    """Execute a reviewed GPU workload. Reuse the job ID and input after a timeout."""
    if (batch is not None) != (workload == t4_vector_workload.FIXTURE):
        return Job(
            job_id=job_id, status="refused", error_code="incompatible-workload-input"
        )
    if workload == e5_pilot_fixture.FIXTURE_ID and provider != "google-colab":
        return Job(
            job_id=job_id,
            provider=provider,
            workload=workload,
            status="refused",
            error_code="unsupported-provider",
        )
    digest = t4_vector_workload.input_digest(batch) if batch is not None else None
    ledger = _ledger()
    configuration, account, setting = _provider_config(provider, account)
    previous, recorded_account = _observe(ledger, job_id)
    if previous.status != "not-found":
        return _match_job(
            previous, recorded_account, provider, workload, account, digest
        )
    if configuration != "configured":
        return Job(
            job_id=job_id,
            provider=provider,
            workload=workload,
            status="refused",
            error_code=configuration,
        )

    error_code = None
    lock_name = f"dispatch-{job_id.hex}"
    try:
        with hpc_batch.worker_lock(ledger, lock_name, create=True):
            previous, recorded_account = _observe(ledger, job_id)
            if previous.status != "not-found":
                return _match_job(
                    previous, recorded_account, provider, workload, account, digest
                )
            # A caller's cancelled RPC must still give an owned GPU time to release.
            with CancelScope(shield=True):
                async with asyncio.timeout(hpc_batch.DISPATCH_TIMEOUT_SECONDS):
                    await _dispatch(
                        provider, workload, ledger, job_id.hex, account, setting, batch
                    )
    except DuplicateDispatch:
        error_code = "job-id-conflict"
    except BlockingIOError:
        error_code = "provider-busy"
    except TimeoutError:
        error_code = "dispatch-timeout"
    except colab_t4_pilot.E5ReferenceUnavailable:
        return Job(
            job_id=job_id,
            provider=provider,
            workload=workload,
            status="refused",
            error_code="e5-reference-unavailable",
        )
    except Exception as error:
        LOG.warning("HPC dispatch failed (%s)", type(error).__name__)
        error_code = "dispatch-failed"

    current, recorded_account = _observe(ledger, job_id)
    if current.status != "not-found":
        return _match_job(
            current, recorded_account, provider, workload, account, digest
        )
    if error_code == "provider-busy" and hpc_batch.worker_active(ledger, lock_name):
        return Job(job_id=job_id, status="pending")
    return Job(
        job_id=job_id,
        provider=provider,
        workload=workload,
        status="failed",
        error_code=error_code or "receipt-missing",
    )


@mcp.tool()
def hpc_batch_submit(
    batch_id: UUID4,
    chunks: hpc_batch.Chunks,
    providers: hpc_batch.Providers = ("google-colab",),
    accounts: dict[Provider, OpaqueId] | None = None,
) -> hpc_batch.BatchStatus:
    """Persist ordered numeric chunks and the providers authorized to receive them."""
    accounts = accounts or {}
    if not accounts.keys() <= set(providers):
        raise ValueError("Batch accounts must belong to authorized providers")
    approved = {}
    for provider in providers:
        configuration, account, _ = _provider_config(
            provider, accounts.get(provider), dispatch=False
        )
        if configuration in ("account-required", "account-profile-required"):
            raise ValueError(f"{provider}: {configuration}")
        approved[provider] = account
    journal = hpc_batch.Journal(_ledger(), batch_id)
    journal.submit(
        hpc_batch.Plan(chunks=chunks, providers=providers, accounts=approved)
    )
    plan, history = journal.read()
    return journal.status(plan, history, active=journal.active())


@mcp.tool()
def hpc_batch_status(batch_id: UUID4) -> hpc_batch.BatchStatus:
    """Read chunk checkpoints, attempt failures and unresolved GPU assignments."""
    journal = hpc_batch.Journal(_ledger(), batch_id)
    plan, history = journal.read()
    return journal.status(plan, history, active=journal.active())


@mcp.tool()
def hpc_batches(
    limit: hpc_batch.PageLimit = 20, offset: hpc_batch.PageOffset = 0
) -> hpc_batch.BatchPage:
    """Find persistent batch IDs after a client or service restart."""
    return hpc_batch.batches(_ledger(), limit, offset)


@mcp.tool()
async def hpc_batch_step(
    batch_id: UUID4,
    provider: Provider = "google-colab",
    retry: bool = False,
    auto_failover: bool = False,
) -> hpc_batch.BatchStatus:
    """Run one unfinished chunk. Optional failover follows a definitive refusal or released interruption."""
    journal = hpc_batch.Journal(_ledger(), batch_id)
    try:
        return await journal.step(provider, retry, hpc_run, auto_failover=auto_failover)
    except BlockingIOError:
        plan, history = journal.read()
        return journal.status(plan, history, active=journal.active())


@mcp.tool()
def hpc_usage_report(
    provider: hpc_usage.Provider = "google-colab", days: hpc_usage.Days = 7
) -> hpc_usage.Usage:
    """Read observed GPU hours, open assignments and the last known account quota."""
    return hpc_usage.usage(_ledger(), provider, days)


@mcp.tool()
async def hpc_refresh_limits(
    provider: Literal["google-colab", "kaggle"] = "google-colab",
    account: OpaqueId | None = None,
) -> hpc_usage.Usage:
    """Refresh official eligibility or quota using credentials already configured on the HPC host."""
    ledger = _ledger()
    if provider == "google-colab":
        configuration, account, project = _provider_config(
            provider, account, dispatch=False
        )
        if configuration != "configured":
            raise ValueError(configuration)
    else:
        configured = os.environ.get("HPC_KAGGLE_ACCOUNT", "")
        if account is not None and account != configured:
            raise ValueError("Kaggle must use the configured account alias")
        account = configured
        if not re.fullmatch(r"[a-f0-9]{32}", account) or not os.environ.get(
            "KAGGLE_API_TOKEN"
        ):
            raise ValueError(
                "A Kaggle account alias and official access token are required"
            )
    try:
        async with asyncio.timeout(30):
            if provider == "google-colab":
                headers, _ = await _colab_auth(project, account)
                async with provider_mcp._session(provider, headers=headers) as session:
                    summary = await provider_mcp.describe_tools(session, provider)
                    observations = await provider_mcp.account_evidence(
                        session, provider, summary["tools"]
                    )
            else:
                observations = (
                    await provider_mcp.discover(provider, credential="existing")
                )["observations"]
    except Exception as error:
        observations = [
            {
                "tool": tool,
                "observed_at": utcnow(),
                "status": "failed",
                "reason": type(error).__name__,
            }
            for tool in provider_mcp.ACCOUNT_TOOLS[provider]
        ]
    ledger.record_account_evidence(
        AccountEvidence(
            provider_id=provider,
            account_ref=account,
            access="operator-existing-token",
            observations=observations,
        )
    )
    return hpc_usage.usage(ledger, provider, 7)


@mcp.tool()
async def hpc_reconcile(job_id: UUID4, release: bool = False) -> Recovery:
    """Inspect an exact GPU assignment and optionally request its verified release."""
    ledger = _ledger()
    job, account = _observe(ledger, job_id)
    if job.provider is None:
        raise ValueError("Unknown HPC job")
    configuration, configured_account, setting = _provider_config(
        job.provider, account, dispatch=False
    )
    if configuration != "configured" or configured_account != account:
        raise ValueError("The original provider account must be configured")
    if job.provider == "modal":
        import modal

        async with hpc_accounts.modal_client(
            modal, hpc_accounts.profile(account)
        ) as client:
            evidence = await reconcile(
                ledger, job_id.hex, modal, release=release, modal_client=client
            )
    else:
        headers, credential_scope = await _colab_auth(setting, account)
        async with provider_mcp._session(job.provider, headers=headers) as session:
            await provider_mcp.describe_tools(session, job.provider)
            evidence = await reconcile(
                ledger,
                job_id.hex,
                session,
                release=release,
                credential_scope=credential_scope,
            )
    return Recovery(
        resource_status=evidence["resource_status"], job=_observe(ledger, job_id)[0]
    )


def _redact_sdk_notification(record):
    if record.module == "session" and record.getMessage().startswith(
        "Failed to validate notification:"
    ):
        record.msg = "The MCP provider sent a malformed notification"
        record.args = ()
        record.exc_info = record.exc_text = None
    return True


def _record_modal_usage(args):
    configuration, account, workspace = _provider_config(
        "modal", args.account, dispatch=False
    )
    if configuration != "configured" or args.workspace != workspace:
        raise ValueError(
            "Use the configured account alias and its observed Modal workspace"
        )
    ledger = _ledger()
    ledger.record_account_evidence(
        AccountEvidence(
            provider_id="modal",
            source="official-workspace-ui",
            access="operator-supervised-ui",
            account_ref=account,
            observations=[
                {
                    "tool": "usage-and-billing",
                    "status": "observed",
                    "observed_at": args.observed_at or utcnow(),
                    "facts": {
                        "plan": "starter",
                        "currency": "USD",
                        "cycle_start": args.cycle_start,
                        "cycle_end_inclusive": args.cycle_end,
                        "displayed_credits_cents": args.displayed_credits_cents,
                        "usage_cents": args.usage_cents,
                        "usage_limit_cents": args.usage_limit_cents,
                        "net_spend_limit_cents": args.net_spend_limit_cents,
                    },
                }
            ],
        ),
        modal_workspace=workspace,
    )
    return hpc_usage.usage(ledger, "modal", 7)


def main():
    # SDK validation errors can embed the entire notification, including stdout.
    logging.getLogger().addFilter(_redact_sdk_notification)
    logging.getLogger("mcp.shared.session").addFilter(_redact_sdk_notification)

    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command")
    usage_parser = commands.add_parser(
        "usage", help="Read observed GPU usage and account limits"
    )
    usage_parser.add_argument(
        "--provider",
        choices=("google-colab", "modal", "kaggle"),
        default="google-colab",
    )
    usage_parser.add_argument("--days", type=int, choices=range(1, 32), default=7)
    limits_parser = commands.add_parser(
        "refresh-limits", help="Refresh official read-only provider evidence"
    )
    limits_parser.add_argument(
        "--provider", choices=("google-colab", "kaggle"), default="google-colab"
    )
    limits_parser.add_argument("--account")
    modal_parser = commands.add_parser(
        "record-modal-usage",
        help="Record a Modal Starter balance just observed in the workspace dashboard",
    )
    modal_parser.add_argument(
        "--observed-at", help="Observation time with timezone; defaults to now"
    )
    modal_parser.add_argument("--account")
    modal_parser.add_argument(
        "--workspace", required=True, help="Workspace shown in the billing dashboard"
    )
    modal_parser.add_argument("--cycle-start", type=date.fromisoformat, required=True)
    modal_parser.add_argument("--cycle-end", type=date.fromisoformat, required=True)
    modal_parser.add_argument("--displayed-credits-cents", type=int, required=True)
    modal_parser.add_argument("--usage-cents", type=int, required=True)
    modal_parser.add_argument("--usage-limit-cents", type=int, required=True)
    modal_parser.add_argument("--net-spend-limit-cents", type=int, required=True)
    batch_parser = commands.add_parser(
        "batch-status", help="Read durable chunk and GPU status"
    )
    batch_parser.add_argument("batch_id", type=UUID)
    commands.add_parser(
        "e5-cpu-reference", help="Measure the fixed synthetic E5 probe on this host's CPU"
    )
    dashboard_parser = commands.add_parser(
        "dashboard", help="Serve the usage dashboard on loopback"
    )
    dashboard_parser.add_argument("--port", type=int, default=8890)
    args = parser.parse_args()

    if args.command is None:
        mcp.run(transport="stdio")
        return
    try:
        if args.command == "e5-cpu-reference":
            _, report = e5_pilot_fixture.cpu_reference()
            print(json.dumps(report, indent=2, allow_nan=False))
            return
        if args.command == "dashboard":
            from model_pool_mcp.compute.dashboard import make_server
            from scripts.hpc_dashboard import render

            with make_server(_ledger(), args.port, usage_view=render) as server:
                print(f"http://127.0.0.1:{server.server_port}/", flush=True)
                try:
                    server.serve_forever()
                except KeyboardInterrupt:
                    pass
            return
        if args.command == "usage":
            result = hpc_usage_report(args.provider, args.days)
        elif args.command == "refresh-limits":
            result = asyncio.run(hpc_refresh_limits(args.provider, args.account))
        elif args.command == "record-modal-usage":
            result = _record_modal_usage(args)
        else:
            result = hpc_batch_status(args.batch_id)
        print(result.model_dump_json(indent=2))
    except (ValueError, OSError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    main()
