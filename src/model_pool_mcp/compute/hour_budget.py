"""Observed allocations and a conservative local rolling GPU-hour budget."""

from datetime import timedelta
from math import isfinite

from .contracts import Contract, utcnow
from .recovery import unresolved

COLAB_DEFAULT_BUDGET_HOURS = 30.0
WINDOW_DAYS = 7
RESERVE_SECONDS = {"nvidia-t4": 300, "tpu-v5e-1": 360}


class HoursExhausted(ValueError):
    """The local hours ledger cannot cover another bounded attempt."""


class HoursBudget(Contract):
    rolling_days: int = WINDOW_DAYS
    limit_hours: float
    accounted_hours: float | None = None
    reserved_hours: float | None = None
    estimated_remaining_hours: float | None = None


def colab_limit(value):
    hours = float(value) if value is not None else COLAB_DEFAULT_BUDGET_HOURS
    if not isfinite(hours) or not 0 <= hours <= 168:
        raise ValueError("The local Colab budget must be between 0 and 168 hours")
    return hours


def colab_hours(ledger, account, limit_hours, *, resource="nvidia-t4", now=None):
    now = now or utcnow()
    start = now - timedelta(days=WINDOW_DAYS)
    rows, truncated = ledger.read(
        start,
        now,
        {
            "provider": "google-colab",
            "account": account,
            "source": "provider-pilot",
            "resource": resource,
        },
    )
    if truncated:
        return HoursBudget(limit_hours=limit_hours)
    used = reserved = 0.0
    for row in rows:
        requested = row.allocation_requested_at or row.assigned_at
        if requested is None or (not row.owned and not unresolved(row)):
            continue
        if row.release_status == "confirmed":
            used += max(
                0, (min(now, row.released_at) - max(start, requested)).total_seconds()
            )
        else:
            elapsed = max(0, (now - requested).total_seconds())
            used += max(0, (now - max(start, requested)).total_seconds())
            reserved += max(0, RESERVE_SECONDS[resource] - elapsed)
    return HoursBudget(
        limit_hours=limit_hours,
        accounted_hours=used / 3600,
        reserved_hours=reserved / 3600,
        estimated_remaining_hours=max(0, limit_hours - (used + reserved) / 3600),
    )


def check_colab_hours(ledger, account, limit_hours, *, resource="nvidia-t4"):
    balance = colab_hours(ledger, account, limit_hours, resource=resource)
    if balance.estimated_remaining_hours is None or (
        balance.estimated_remaining_hours < RESERVE_SECONDS[resource] / 3600
    ):
        raise HoursExhausted(
            "The local Colab hours budget cannot reserve another attempt"
        )
