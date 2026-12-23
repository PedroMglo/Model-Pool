"""Canonical bounded read model shared by the CLI and dashboard."""

from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
import os
import re

from .capacity import percentile, seconds
from .contracts import utcnow
from .local import target
from .ledger import MAX_WINDOW_ROWS
from .provider_profiles import profiles
from .credits import PRICING_SOURCE, USABLE_CENTS
from .phases import observed_t4_usage, phases
from .recovery import scope as attempt_target, unresolved as needs_reconciliation
from .scientific import slab_result


def report_options(params):
    allowed = {
        "source",
        "start",
        "end",
        "limit",
        "offset",
        "provider",
        "account",
        "resource",
        "hardware",
        "capability",
        "implementation",
        "workload",
        "outcome",
        "request",
        "job",
        "attempt",
    }
    if params.keys() - allowed:
        raise ValueError("Unknown compute filter")
    as_of = utcnow()

    def date(name, default):
        if name not in params:
            return default
        value = datetime.fromisoformat(params[name].replace("Z", "+00:00"))
        if value.utcoffset() is None:
            if len(params[name]) != 10:
                raise ValueError("Use UTC dates or timezone-aware timestamps")
            value = value.replace(tzinfo=timezone.utc)
        return value

    end = date("end", as_of)
    start = date("start", end - timedelta(days=7))
    if not timedelta(0) < end - start <= timedelta(days=90):
        raise ValueError("Choose a reporting window up to 90 days")
    limit, offset = int(params.get("limit", 25)), int(params.get("offset", 0))
    if not 1 <= limit <= 100 or not 0 <= offset < MAX_WINDOW_ROWS:
        raise ValueError(
            f"Page size must be 1–100 with an offset below {MAX_WINDOW_ROWS}"
        )
    filters = {
        k: v
        for k, v in params.items()
        if k not in {"start", "end", "limit", "offset"} and v
    }
    if any(
        not re.fullmatch(r"[a-z0-9][a-z0-9._-]{0,119}", v) for v in filters.values()
    ):
        raise ValueError("Invalid compute filter")
    return start, end, filters, limit, offset, as_of


def inventory():
    return [
        {
            "target": target().model_dump(),
            "status": "local-cpu",
            "source": "local",
            "host_logical_cpus": os.cpu_count(),
        }
    ] + [
        {
            "target": {
                "provider_id": profile["provider_id"],
                "plan_id": profile["plan_id"],
                "resource_id": item["resource_id"],
                "device_kind": item["kind"],
                "hardware": None,
                "account_ref": None,
            },
            "status": "unverified-for-routing",
            "source": "provider-declaration",
            "as_of": profile["as_of"],
            "official_remaining_hours": None,
            "historical_allocation_verified": item["initial_evidence"][
                "allocation_verified"
            ],
            "published_quota": item.get("quota_policy"),
        }
        for profile in profiles()
        for item in profile["resources"]
    ]


def _implementation(row):
    return (
        row.decision.selection.implementation
        if row.decision and row.decision.selection
        else None
    )


def _measure(rows, start, end):
    counted = [row for row in rows if start <= row.created_at < end]
    reused = [
        task
        for row in rows
        for task in row.lease_tasks
        if start <= task.started_at < end
    ]
    tasks = [*counted, *reused]
    assigned = [row for row in counted if row.target is not None]
    started = [
        row
        for row in assigned
        if row.execution_started_at or row.allocation_requested_at is None
    ]
    queue_times = [
        row.queue.wait_elapsed_seconds
        for row in counted
        if row.queue
        and row.queue.state == "allocated"
        and row.queue.wait_elapsed_seconds is not None
    ]
    durations = [
        row.elapsed_ms
        for row in assigned
        if row.outcome == "completed"
        and row.elapsed_ms is not None
        and row.source != "provider-pilot"
    ]
    outcomes = Counter(row.outcome or "pending" for row in tasks)
    elapsed, accelerator = [], defaultdict(list)
    cpu = []
    for row in rows:
        stop = row.released_at
        if not row.owned or row.assigned_at is None or stop is None:
            continue
        interval = max(start, row.assigned_at), min(end, stop)
        if interval[0] >= interval[1]:
            continue
        if row.source != "provider-pilot":
            elapsed.append(interval)
        if row.target.device_kind != "cpu" and row.source != "provider-pilot":
            for device in row.device_refs:
                accelerator[device].append(interval)
        if (
            start <= row.assigned_at
            and stop <= end
            and row.cpu_core_seconds is not None
        ):
            cpu.append(row.cpu_core_seconds)
    # Activity from aggregate counters cannot be split across window boundaries
    # or deduplicated across overlapping assignments without device intervals.
    complete_activity = [
        row
        for row in rows
        if row.owned
        and row.active_device_seconds is not None
        and start <= row.assigned_at < row.released_at <= end
    ]
    activity_intervals = defaultdict(list)
    for row in rows:
        if row.owned and row.assigned_at and row.released_at:
            for device in row.device_refs:
                activity_intervals[device].append(
                    (max(row.assigned_at, start), min(row.released_at, end))
                )
    overlap = any(
        seconds(intervals)
        < sum(max(0, (right - left).total_seconds()) for left, right in intervals)
        - 1e-6
        for intervals in activity_intervals.values()
    )
    active = (
        sum(row.active_device_seconds for row in complete_activity)
        if complete_activity and not overlap
        else None
    )
    memory = [
        row.peak_worker_rss_kib
        for row in assigned
        if row.peak_worker_rss_kib is not None
    ]
    return {
        "requests": len({row.request_id for row in tasks}),
        "operations": len({(row.request_id, row.operation_index) for row in tasks}),
        "jobs": len({row.job_id for row in tasks}),
        "attempts": len(tasks),
        "started": len(started) + len(reused),
        "reused_task_attempts": len(reused),
        "assigned": len(assigned),
        "allocation_requests": sum(
            row.allocation_requested_at is not None for row in counted
        ),
        "queue_states": dict(Counter(row.queue.state for row in counted if row.queue)),
        "queue_assigned_samples": len(queue_times),
        "queue_assigned_p95_seconds": percentile(queue_times, 0.95)
        if queue_times
        else None,
        "queue_censored_samples": sum(
            row.queue is not None and row.queue.state != "allocated" for row in counted
        ),
        "outcomes": dict(outcomes),
        "latency_samples": len(durations),
        "p50_ms": percentile(durations, 0.50) if durations else None,
        "p95_ms": percentile(durations, 0.95) if durations else None,
        "longest_ms": max(durations, default=None),
        "peak_worker_rss_kib": max(memory, default=None),
        "mean_ms": sum(durations) / len(durations) if durations else None,
        "confirmed_worker_or_lease_wall_hours": seconds(elapsed) / 3600
        if elapsed
        else None,
        "confirmed_allocated_accelerator_hours": sum(
            seconds(intervals) for intervals in accelerator.values()
        )
        / 3600
        if accelerator
        else None,
        "measured_active_accelerator_hours": active / 3600
        if active is not None
        else None,
        "active_measurement_samples": len(complete_activity)
        if active is not None
        else 0,
        **observed_t4_usage(rows, start, end),
        "notebook_pilots": sum(row.notebook_measurement is not None for row in counted),
        "tensor_pilots": sum(row.tensor_measurement is not None for row in counted),
        "embedding_pilots": sum(
            row.embedding_measurement is not None for row in counted
        ),
        "measured_cpu_core_hours": sum(cpu) / 3600 if cpu else None,
        "cpu_measurement_samples": len(cpu),
    }


def report(ledger, params):
    start, end, filters, limit, offset, as_of = report_options(params)
    rows, truncated = ledger.read(start, end, filters)
    resources, implementations, scopes = (
        defaultdict(list),
        defaultdict(list),
        defaultdict(list),
    )
    for row in rows:
        impl = _implementation(row)
        if row.target is not None:
            t = row.target
            key = (
                row.source,
                t.provider_id,
                t.plan_id,
                t.account_ref,
                t.resource_id,
                t.device_kind,
                t.hardware,
            )
            resources[key].append(row)
        scope_target = row.target
        if (
            scope_target is None
            and (row.outcome == "refused" or row.allocation_requested_at is not None)
            and row.decision
            and row.decision.selection
        ):
            scope_target = row.decision.selection.target
        if scope_target and scope_target.external:
            scopes[
                (
                    row.source,
                    scope_target.provider_id,
                    scope_target.plan_id,
                    scope_target.account_ref,
                )
            ].append(row)
        if impl is not None:
            implementations[
                (row.source, impl.capability, impl.implementation_id, impl.revision)
            ].append(row)

    overall = {}
    if not truncated:
        for source in sorted({row.source for row in rows}):
            summary = _measure(
                [row for row in rows if row.source == source], start, end
            )
            # Overall wall time can be unioned; unlike accelerators stay in separate resource groups.
            summary.pop("confirmed_allocated_accelerator_hours")
            summary.pop("measured_active_accelerator_hours")
            summary.pop("active_measurement_samples")
            overall[source] = summary
    unresolved = [
        row
        for row in rows
        if row.owned and row.release_status in ("pending", "failed", "unknown")
    ]
    unknown_allocations = [
        row for row in rows if row.allocation_unknown or row.state == "allocating"
    ]
    capacity_by_scope = {}
    for entry in ledger.capacity():
        t = entry.target
        keys = {
            "provider": t.provider_id,
            "account": t.account_ref,
            "resource": t.resource_id,
            "hardware": t.hardware,
        }
        if any(key in filters and filters[key] != value for key, value in keys.items()):
            continue
        scope = (entry.source, t.provider_id, t.plan_id, t.account_ref, t.resource_id)
        if scope in capacity_by_scope:
            continue
        metrics = entry.summarize(as_of)
        estimate = metrics["projected_hours"]
        if estimate:
            for field in ("observed_from", "observed_until"):
                estimate[field] = estimate[field].isoformat()
        capacity_by_scope[scope] = {
            "source": entry.source,
            "target": t.model_dump(),
            "horizon": entry.horizon.model_dump(mode="json"),
            "recorded_at": entry.recorded_at.isoformat(),
            "valid_until": entry.valid_until.isoformat(),
            **metrics,
        }
    account_checks, official_quota = [], []
    for evidence in ledger.account_evidence():
        if filters.get("provider", evidence.provider_id) != evidence.provider_id or (
            filters.get("account", evidence.account_ref) != evidence.account_ref
        ):
            continue
        observations, quotas = evidence.report(as_of)
        account_checks.append(
            {
                "provider": evidence.provider_id,
                "account": evidence.account_ref,
                "source": evidence.source,
                "access": evidence.access,
                "observations": observations,
            }
        )
        official_quota.extend(quotas)
    operational, operational_truncated = ledger.operational(filters)
    pending = defaultdict(int)
    backlog = []
    for row in operational:
        selected = attempt_target(row)
        provider = selected.provider_id if selected else None
        account = selected.account_ref if selected else None
        if row.credit and row.credit.status == "pending":
            pending[provider, account] += row.credit.reserved_cents
        if needs_reconciliation(row):
            backlog.append(
                {
                    "attempt": row.attempt_id,
                    "provider": provider,
                    "account": account,
                    "created_at": row.created_at.isoformat(),
                    "state": row.state,
                    "allocation_unknown": row.allocation_unknown
                    or row.state == "allocating",
                    "release_status": row.release_status,
                }
            )
    confirmed = defaultdict(list)
    if not truncated:
        for row in rows:
            if (
                row.credit
                and row.credit.status == "covered"
                and start <= row.created_at < end
            ):
                selected = attempt_target(row)
                confirmed[selected.provider_id, selected.account_ref].append(
                    row.credit.confirmed_usage_cents
                )
    accounts = (
        {
            (check["provider"], check["account"])
            for check in account_checks
            if check["provider"] == "modal"
        }
        | pending.keys()
        | confirmed.keys()
    )
    billing = [
        {
            "provider": provider,
            "account": account,
            "currency": "USD",
            "usable_monthly_cents": USABLE_CENTS,
            "pending_reserved_cents": None
            if operational_truncated
            else pending.get((provider, account), 0),
            "confirmed_usage_cents": sum(confirmed[provider, account])
            if (provider, account) in confirmed
            else None,
            "confirmed_attempts": len(confirmed[provider, account])
            if not truncated
            else None,
            "reservation_source": PRICING_SOURCE,
            "confirmed_source": "operator-verified-modal-billing"
            if (provider, account) in confirmed
            else None,
        }
        for provider, account in sorted(accounts)
    ]
    implementation_usage = []
    if not truncated:
        for (
            source,
            capability,
            implementation,
            revision,
        ), group in implementations.items():
            metrics = _measure(group, start, end)
            implementation_usage.append(
                {
                    "source": source,
                    "capability": capability,
                    "implementation": implementation,
                    "revision": revision,
                    "attempts": metrics["attempts"],
                    "p95_ms": metrics["p95_ms"],
                }
            )
    page = rows[offset : offset + limit]
    return {
        "schema_version": "1.0.0",
        "as_of": as_of.isoformat(),
        "start": start.isoformat(),
        "end": end.isoformat(),
        "filters": filters,
        "limit": limit,
        "offset": offset,
        "matched": len(rows),
        "window_truncated": truncated,
        "inventory": inventory(),
        "summary": overall,
        "capacity_evidence": list(capacity_by_scope.values()),
        "resource_usage": [
            {
                "source": key[0],
                "provider": key[1],
                "plan": key[2],
                "account": key[3],
                "resource": key[4],
                "device_kind": key[5],
                "hardware": key[6],
                **_measure(group, start, end),
            }
            for key, group in resources.items()
        ]
        if not truncated
        else [],
        "account_checks": account_checks,
        "account_quota": official_quota
        + (
            [
                {
                    "source": key[0],
                    "provider": key[1],
                    "plan": key[2],
                    "account": key[3],
                    "official_remaining_hours": None,
                    "user_budget_hours": None,
                    "refusals": sum(row.outcome == "refused" for row in group),
                }
                for key, group in scopes.items()
            ]
            if not truncated
            else []
        ),
        "implementation_usage": implementation_usage,
        "unresolved": len(unresolved),
        "unknown_allocations": len(unknown_allocations),
        "billing": billing,
        "operational_truncated": operational_truncated,
        "provider_reconciliation": backlog[:100],
        "provider_reconciliation_count": len(backlog)
        if not operational_truncated
        else None,
        "receipt_phases": {row.attempt_id: phases(row) for row in page},
        "benchmark_results": {
            row.attempt_id: slab_result(row) for row in page if row.slab_measurement
        },
        "receipts": [row.model_dump(mode="json") for row in page],
    }
