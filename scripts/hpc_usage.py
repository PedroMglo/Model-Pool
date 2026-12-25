"""GPU time observed by HPC and provider reports of remaining entitlements."""

import os
import re
from datetime import timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AwareDatetime, Field

from model_pool_mcp.compute.contracts import Contract, utcnow
from model_pool_mcp.compute.credits import (
    USAGE_LIMIT_CENTS,
    estimated_t4_usd_per_second,
    starter_balance,
)
from model_pool_mcp.compute.hour_budget import HoursBudget, colab_hours, colab_limit
from model_pool_mcp.compute.phases import observed_t4_usage
from model_pool_mcp.compute.recovery import unresolved
from scripts.hpc_accounts import profiles

Provider = Literal["google-colab", "modal", "kaggle"]
Days = Annotated[int, Field(ge=1, le=31)]
ACCOUNT_ENV = {
    "google-colab": "HPC_COLAB_ACCOUNT",
    "modal": "HPC_MODAL_ACCOUNT",
    "kaggle": "HPC_KAGGLE_ACCOUNT",
}


class HourQuota(Contract):
    scope: Literal["gpu-weekly", "tpu-weekly"]
    limit_hours: float | None = None
    used_hours: float | None = None
    remaining_hours: float | None = None


class Account(Contract):
    provider: Provider
    account: str
    observed_at: AwareDatetime | None = None
    available_gpu_hours: float | None = None
    estimated_remaining_gpu_hours: float | None = None
    estimated_remaining_credit_usd: float | None = None
    estimated_t4_usd_per_hour: float | None = None
    local_hours_budget: HoursBudget | None = None
    quota: tuple[HourQuota, ...] = ()
    remaining_credit_cents: int | None = None
    reserved_credit_cents: int | None = None
    displayed_credit_cents: int | None = None
    usage_limit_cents: int | None = None
    net_spend_limit_cents: int | None = None
    usage_cents: int | None = None
    status: Literal["observed", "partial", "stale", "unavailable", "not-reported"]
    eligible_t4: bool | None = None
    observation_reason: str | None = None


class Usage(Contract):
    schema_version: Literal["1.0.0"] = "1.0.0"
    provider: Provider
    since: AwareDatetime
    as_of: AwareDatetime
    confirmed_lease_hours: float | None
    measured_computation_hours: float | None
    measured_computation_jobs: int | None
    unconfirmed_release_jobs: tuple[UUID, ...]
    account_status: Literal["observed", "unknown", "not-reported", "not-configured"]
    accounts: tuple[Account, ...]
    truncated: bool
    documented_weekly_gpu_reference_hours: int | None = None
    documented_included_compute_usd_per_month: int | None = None


def _modal_estimate(ledger, evidence, now):
    observation = evidence.observations[0]
    facts = observation.facts
    if (
        facts is None
        or observation.observed_at > now
        or not facts.cycle_start <= now.date() <= facts.cycle_end_inclusive
    ):
        return {}
    rows, truncated = ledger.read(
        observation.observed_at,
        now,
        {
            "provider": "modal",
            "account": evidence.account_ref,
            "source": "provider-pilot",
            "resource": "nvidia-t4",
        },
    )
    if truncated:
        return {}
    rate = float(estimated_t4_usd_per_second())
    base = (
        max(
            0,
            min(
                USAGE_LIMIT_CENTS - facts.usage_cents,
                facts.usage_limit_cents - facts.usage_cents,
                facts.displayed_credits_cents,
            ),
        )
        / 100
    )
    observed_seconds = sum(
        max(
            0,
            (
                min(now, row.released_at)
                - max(observation.observed_at, row.assigned_at)
            ).total_seconds(),
        )
        for row in rows
        if row.owned
        and row.release_status == "confirmed"
        and row.assigned_at
        and row.released_at
    )
    pending = sum(
        row.credit.reserved_cents / 100
        for row in rows
        if row.credit
        and row.credit.status == "pending"
        and row.release_status != "confirmed"
    )
    remaining = max(0, base - observed_seconds * rate - pending)
    return {
        "estimated_remaining_credit_usd": remaining,
        "estimated_t4_usd_per_hour": rate * 3600,
        "estimated_remaining_gpu_hours": remaining / (rate * 3600),
    }


def _account(ledger, evidence, now, *, modal_workspace=None):
    observations, quotas = evidence.report(now)
    observed = [
        row for row in observations if row["fresh"] and row["status"] == "observed"
    ]
    account = {
        "provider": evidence.provider_id,
        "account": evidence.account_ref,
        "observed_at": evidence.observed_at,
    }
    if not any(row["fresh"] for row in observations):
        return Account(
            **account, status="stale", observation_reason="account-observation-expired"
        )
    if not observed:
        reason = next(
            (row["reason"] for row in observations if row["fresh"] and row["reason"]),
            None,
        )
        return Account(**account, status="unavailable", observation_reason=reason)
    if evidence.provider_id == "google-colab":
        specs = next(
            (row["facts"] for row in observed if row["tool"] == "list_runtime_specs"),
            None,
        )
        return Account(
            **account,
            status="not-reported",
            eligible_t4=any(
                item["shape"] == "SHAPE_STANDARD" for item in specs["eligible_t4"]
            )
            if specs
            else None,
        )
    if evidence.provider_id == "modal":
        if not modal_workspace:
            return Account(
                **account, status="unavailable", observation_reason="workspace-required"
            )
        facts = observed[0]["facts"]
        billing = {
            "displayed_credit_cents": facts["displayed_credits_cents"],
            "usage_limit_cents": facts["usage_limit_cents"],
            "net_spend_limit_cents": facts["net_spend_limit_cents"],
            "usage_cents": facts["usage_cents"],
        }
        try:
            with ledger._open() as db:
                _, _, remaining, reserved = starter_balance(
                    db, evidence.account_ref, workspace=modal_workspace
                )
        except ValueError:
            return Account(
                **account,
                **billing,
                status="unavailable",
                observation_reason="starter-admission-unverified",
            )
        return Account(
            **account,
            **billing,
            **_modal_estimate(ledger, evidence, now),
            status="observed",
            remaining_credit_cents=remaining,
            reserved_credit_cents=reserved,
        )
    hours = tuple(
        HourQuota(
            scope=row["scope"],
            limit_hours=row["official_limit_hours"],
            used_hours=row["official_used_hours"],
            remaining_hours=row["official_remaining_hours"],
        )
        for row in quotas
        if row["fresh"]
    )
    gpu = next(
        (row.remaining_hours for row in hours if row.scope == "gpu-weekly"), None
    )
    return Account(
        **account,
        quota=hours,
        available_gpu_hours=gpu,
        status="observed" if gpu is not None else "partial",
    )


def usage(ledger, provider, days):
    now = utcnow()
    start = now - timedelta(days=days)
    filters = {
        "provider": provider,
        "source": "provider-pilot",
        "resource": "nvidia-t4",
    }
    rows, truncated = ledger.read(start, now, filters)
    operational, operational_truncated = ledger.operational(filters)
    observed = observed_t4_usage(rows, start, now) if not truncated else {}
    snapshots = {
        row.account_ref: row
        for row in ledger.account_evidence()
        if row.provider_id == provider
    }
    registered = profiles()
    configured = {
        alias: profile.project_or_workspace
        for alias, profile in registered.items()
        if profile.provider == provider
    }
    default_alias = os.environ.get(ACCOUNT_ENV[provider], "")
    if re.fullmatch(r"[a-f0-9]{32}", default_alias) and default_alias not in registered:
        configured.setdefault(
            default_alias,
            os.environ.get("HPC_MODAL_WORKSPACE") if provider == "modal" else None,
        )
    aliases = set(snapshots) | set(configured)
    aliases.update(
        row.target.account_ref for row in rows if row.target and row.target.account_ref
    )
    checks = []
    limit = (
        colab_limit(os.environ.get("HPC_COLAB_BUDGET_HOURS"))
        if provider == "google-colab"
        else None
    )
    for alias in sorted(aliases):
        evidence = snapshots.get(alias)
        if evidence is not None:
            check = _account(
                ledger, evidence, now, modal_workspace=configured.get(alias)
            )
        else:
            check = Account(
                provider=provider,
                account=alias,
                status="not-reported" if provider == "google-colab" else "unavailable",
                observation_reason="account-observation-missing",
            )
        if limit is not None:
            check = check.model_copy(
                update={"local_hours_budget": colab_hours(ledger, alias, limit, now=now)}
            )
        checks.append(check)
    status = "not-configured"
    if checks:
        if provider == "google-colab":
            status = "not-reported"
        else:
            status = (
                "observed"
                if any(row.status == "observed" for row in checks)
                else "unknown"
            )
    return Usage(
        provider=provider,
        since=start,
        as_of=now,
        confirmed_lease_hours=observed.get("observed_provider_t4_hours"),
        measured_computation_hours=observed.get("measured_provider_computation_hours"),
        measured_computation_jobs=observed.get("measured_provider_computation_jobs"),
        unconfirmed_release_jobs=tuple(
            UUID(row.attempt_id) for row in operational if unresolved(row)
        ),
        account_status=status,
        accounts=tuple(checks),
        truncated=truncated or operational_truncated,
        documented_weekly_gpu_reference_hours=30 if provider == "kaggle" else None,
        documented_included_compute_usd_per_month=30 if provider == "modal" else None,
    )


def budget_rows(ledger, filters):
    rows = []
    for provider in ("google-colab", "modal", "kaggle"):
        if filters.get("provider", provider) != provider:
            continue
        accounting = usage(ledger, provider, 7)
        for account in accounting.accounts:
            if filters.get("account", account.account) != account.account:
                continue
            budget = account.local_hours_budget
            rows.append(
                (
                    provider,
                    account.account,
                    budget.limit_hours if budget else None,
                    budget.accounted_hours if budget else None,
                    budget.estimated_remaining_hours
                    if budget
                    else account.estimated_remaining_gpu_hours,
                    account.available_gpu_hours,
                    account.remaining_credit_cents / 100
                    if account.remaining_credit_cents is not None
                    else None,
                )
            )
    return rows
