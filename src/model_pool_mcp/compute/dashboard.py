"""Opt-in loopback presentation for the same read model used by compute-report."""

import json
from datetime import datetime, timezone
from html import escape
from http.server import BaseHTTPRequestHandler, HTTPServer
from re import fullmatch
from sqlite3 import Error as SQLiteError
from urllib.parse import parse_qsl, urlencode, urlsplit

from .contracts import SLAB_FIXTURE
from .portfolio import export_portfolio_csv
from .reports import report
from .scientific import export_slab, slab_plot

VIEWS = (
    ("overview", "Compute Overview"),
    ("capacity", "Compute Accounting & Capacity"),
    ("execution", "Execution Analytics"),
    ("routing", "Routing Intelligence"),
    ("lifecycle", "Resource Lifecycle"),
)

STYLE = """
:root{color-scheme:dark;--base:#0d141b;--panel:#15212b;--edge:#283a47;--ink:#eef3f6;
--muted:#a9bbca;--accent:#a9ebc6;--alert:#ffd59c}
*{box-sizing:border-box}body{margin:0;background:var(--base);color:var(--ink);
font:15px/1.5 system-ui,sans-serif}a{color:var(--accent)}
header,main{max-width:1320px;margin:auto;padding:24px clamp(16px,4vw,48px)}
header{display:flex;justify-content:space-between;align-items:center;gap:16px;border-bottom:1px solid var(--edge)}
header strong{letter-spacing:.035em}small,.muted{color:var(--muted)}
nav{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:24px}
nav a,.button,button{padding:7px 12px;border:1px solid var(--edge);text-decoration:none;border-radius:6px}
nav a[aria-current]{background:var(--accent);color:#15251e;border-color:var(--accent)}
h1{font-size:clamp(24px,4vw,42px);line-height:1.13;margin:0 0 8px;letter-spacing:-.03em}
h2{font-size:18px;margin:26px 0 10px}.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px}
.card,.table,details,form{background:var(--panel);border:1px solid var(--edge);border-radius:8px}
.card{padding:16px}.card strong{display:block;font:600 27px ui-monospace,monospace;margin-top:6px}
.table{overflow:auto}table{width:100%;border-collapse:collapse;text-align:left;white-space:nowrap}
td,th{padding:11px 13px;border-bottom:1px solid var(--edge)}th{color:var(--muted);font-size:13px;font-weight:600}
tr:last-child td{border-bottom:0}form{padding:13px;display:flex;flex-wrap:wrap;gap:10px;align-items:end;margin:18px 0}
label{display:grid;gap:3px;color:var(--muted);font-size:12px}input{width:132px;color:var(--ink);background:var(--base);
border:1px solid var(--edge);border-radius:6px;padding:7px}button{background:var(--accent);color:var(--base);cursor:pointer}
details{padding:9px 13px;margin:8px 0}summary{cursor:pointer}dl{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 12px}dt{color:var(--muted)}dd{margin:0;overflow-wrap:anywhere}
.alert{color:var(--alert)}.mono{font-family:ui-monospace,monospace}.pages{display:flex;gap:12px;margin:14px 0}
.benchmark-plot svg{display:block;max-width:100%;height:auto;margin:14px auto}
"""


def _value(value):
    if value is None:
        return '<span class="muted">Unknown</span>'
    if isinstance(value, float):
        value = f"{value:.5g}"
    return escape(str(value))


def _table(headers, rows, empty="No observations in this window."):
    if not rows:
        return f'<p class="muted">{escape(empty)}</p>'
    head = "".join(f"<th scope=col>{escape(cell)}</th>" for cell in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{_value(value)}</td>" for value in row) + "</tr>"
        for row in rows
    )
    return f'<div class="table"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def _properties(fields):
    return (
        "<dl>"
        + "".join(
            f"<dt>{escape(label)}</dt><dd>{_value(value)}</dd>"
            for label, value in fields
        )
        + "</dl>"
    )


def _stamp(value):
    if value is None:
        return value
    return (
        datetime.fromisoformat(value.replace("Z", "+00:00"))
        .astimezone(timezone.utc)
        .strftime("%Y-%m-%d %H:%M:%S UTC")
    )


def _duration(start, end):
    return (
        None
        if start is None or end is None
        else (
            datetime.fromisoformat(end) - datetime.fromisoformat(start)
        ).total_seconds()
    )


def _overview(data):
    cards = []
    for source, item in data["summary"].items():
        for label, key in (
            ("Requests", "requests"),
            ("Attempts", "attempts"),
            ("Workers started", "started"),
        ):
            cards.append(
                f'<div class="card"><small>{escape(source)} · {label}</small><strong>{item[key]}</strong></div>'
            )
    return (
        '<div class="cards">'
        + "".join(cards)
        + "</div><h2>Resource inventory</h2>"
        + _table(
            (
                "Provider",
                "Plan",
                "Resource",
                "Device",
                "Host logical CPUs",
                "Status",
                "Source",
                "As of",
            ),
            [
                (
                    r["target"]["provider_id"],
                    r["target"]["plan_id"],
                    r["target"]["resource_id"],
                    r["target"]["device_kind"],
                    r.get("host_logical_cpus"),
                    r["status"],
                    r["source"],
                    r.get("as_of", data["as_of"][:10]),
                )
                for r in data["inventory"]
            ],
        )
    )


def _billing(data):
    def usd(cents):
        return f"{cents / 100:.2f}" if cents is not None else None

    return _table(
        (
            "Provider",
            "Account",
            "Monthly ceiling USD",
            "Reserved USD",
            "Confirmed usage USD in window",
            "Confirmed attempts",
            "Billing evidence",
        ),
        [
            (
                r["provider"],
                r["account"],
                usd(r["usable_monthly_cents"]),
                usd(r["pending_reserved_cents"]),
                usd(r["confirmed_usage_cents"]),
                r["confirmed_attempts"],
                r["confirmed_source"],
            )
            for r in data["billing"]
        ],
        "No recorded credit reservations or confirmed usage.",
    )


def _capacity(data):
    return (
        '<p class="muted">Provider T4 hours cover assignments with observed and confirmed release. '
        'The account quota below shows balances published by the provider.</p>'
        + _table(
            (
                "Source",
                "Provider",
                "Account",
                "Resource",
                "Hardware",
                "Started",
                "CPU core-h measured",
                "Accelerator-h confirmed",
                "Accelerator-h active measured",
                "Provider T4-h observed",
                "Provider GPU computation h",
            ),
            [
                (
                    r["source"],
                    r["provider"],
                    r["account"],
                    r["resource"],
                    r["hardware"],
                    r["started"],
                    r["measured_cpu_core_hours"],
                    r["confirmed_allocated_accelerator_hours"],
                    r["measured_active_accelerator_hours"],
                    r["observed_provider_t4_hours"],
                    r["measured_provider_computation_hours"],
                )
                for r in data["resource_usage"]
            ],
        )
        + "<h2>Future capacity evidence</h2>"
        + _table(
            (
                "Source",
                "Resource",
                "Status",
                "Horizon end",
                "Ceiling h",
                "Schedulable h",
                "Projected h",
                "p10 h",
                "p90 h",
                "Samples",
                "Operator budget h",
            ),
            [
                (
                    r["source"],
                    r["target"]["resource_id"],
                    r["status"],
                    _stamp(r["horizon"]["end"]),
                    r["ceiling_device_hours"],
                    r["schedulable_device_hours"],
                    (r["projected_hours"] or {}).get("hours"),
                    (r["projected_hours"] or {}).get("p10_hours"),
                    (r["projected_hours"] or {}).get("p90_hours"),
                    (r["projected_hours"] or {}).get("sample_count"),
                    r["user_budget_hours"],
                )
                for r in data["capacity_evidence"]
            ],
            "No verified schedule or representative observations. Future available hours are unknown.",
        )
        + "<h2>Provider account checks</h2>"
        + _table(
            (
                "Provider",
                "Account",
                "Verification",
                "Status",
                "Observed UTC",
                "Freshness",
                "Diagnostic",
            ),
            [
                (
                    check["provider"],
                    check["account"],
                    observation["tool"],
                    observation["status"],
                    _stamp(observation["observed_at"]),
                    "fresh" if observation["fresh"] else "stale",
                    observation["reason"] or observation["stage"],
                )
                for check in data["account_checks"]
                for observation in check["observations"]
            ],
        )
        + "<h2>Account quota and operator budgets</h2>"
        + _table(
            (
                "Source",
                "Provider",
                "Plan",
                "Account",
                "Quota scope",
                "Official used h",
                "Official limit h",
                "Official remaining h",
                "Operator budget h",
                "Refusals",
            ),
            [
                (
                    r["source"],
                    r["provider"],
                    r["plan"],
                    r["account"],
                    r.get("scope"),
                    r.get("official_used_hours"),
                    r.get("official_limit_hours"),
                    r["official_remaining_hours"],
                    r["user_budget_hours"],
                    r["refusals"],
                )
                for r in data["account_quota"]
            ],
            "No account quota evidence. Colab Free remaining hours are unknown.",
        )
        + "<h2>Credit reservations and confirmed usage</h2>"
        + _billing(data)
        + (
            "<h2>HPC budget estimates</h2>"
            '<p class="muted">Local hour budgets use a rolling seven-day window. '
            'Estimates cover work recorded by this HPC ledger.</p>'
            + _table(
                ("Provider", "Account", "Local cap h", "Accounted h",
                 "Estimated remaining h", "Official remaining h", "Unreserved USD"),
                data["hpc_budget_rows"],
                "No account budget observations.",
            ) if "hpc_budget_rows" in data else ""
        )
        + "<h2>Workspace billing observations</h2>"
        + _table(
            (
                "Provider",
                "Account",
                "Plan",
                "Displayed credits USD",
                "Usage USD",
                "Usage limit USD",
                "Net spend limit USD",
                "Cycle ends",
            ),
            [
                (
                    check["provider"],
                    check["account"],
                    facts["plan"],
                    f"{facts['displayed_credits_cents'] / 100:.2f}",
                    f"{facts['usage_cents'] / 100:.2f}",
                    f"{facts['usage_limit_cents'] / 100:.2f}",
                    f"{facts['net_spend_limit_cents'] / 100:.2f}",
                    facts["cycle_end_inclusive"],
                )
                for check in data["account_checks"]
                for observation in check["observations"]
                if observation["tool"] == "usage-and-billing"
                if (facts := observation["facts"]) is not None
            ],
            "No fresh workspace billing observations.",
        )
    )


def _execution(data):
    return (
        _table(
            (
                "Source",
                "Success samples",
                "p50 wall ms",
                "p95 wall ms",
                "Longest wall ms",
                "Peak worker KiB",
            ),
            [
                (
                    source,
                    row["latency_samples"],
                    row["p50_ms"],
                    row["p95_ms"],
                    row["longest_ms"],
                    row["peak_worker_rss_kib"],
                )
                for source, row in data["summary"].items()
            ],
        )
        + "<h2>Implementation usage</h2>"
        + _table(
            (
                "Source",
                "Capability",
                "Implementation",
                "Revision",
                "Attempts",
                "p95 ms",
            ),
            [
                (
                    r["source"],
                    r["capability"],
                    r["implementation"],
                    r["revision"],
                    r["attempts"],
                    r["p95_ms"],
                )
                for r in data["implementation_usage"]
            ],
        )
    )


def _benchmark_results(data, params):
    rows = [
        row
        for row in data["receipts"]
        if row["workload"]["workload_class"] == SLAB_FIXTURE
    ]
    heading = (
        '<h2 id="benchmark-results">Benchmark Results</h2>'
        '<p><a href="/portfolio">Scientific portfolios</a></p>'
    )
    if not rows:
        return (
            heading
            + '<p class="muted">No matching scientific attempts in this page.</p>'
        )
    sections = []
    for row in rows:
        attempt = row["attempt_id"]
        result = data["benchmark_results"].get(attempt)
        if result is None:
            sections.append(
                f"<details><summary>Absorbing slab · {_value(row['outcome'] or row['state'])}</summary>"
                f"<p>Scientific result unavailable · {_value(row['error_code'])}</p>"
                f'<a href="#receipt-{attempt}">Execution receipt</a></details>'
            )
            continue
        status = "Passed" if result["validation"]["passed"] else "Failed"
        final = result["convergence"][-1]
        summary = (
            f"Monte Carlo absorbing slab · {final['estimate']:.9f} · {status} · "
            f"{_value(_stamp(row['created_at']))}"
        )
        attributes = " open" if params.get("attempt") == attempt else ""
        fields = _properties(
            (
                ("Evidence", "Measured local CPU"),
                ("Seed", result["fixture"]["seed"]),
                ("NumPy", result["numpy_version"]),
                ("Precision", result["fixture"]["precision"]),
                ("Analytical reference", f"{result['reference']['value']:.12f}"),
                (
                    "Absolute error limit",
                    f"{result['validation']['absolute_error_limit']:.9f}",
                ),
                ("Photons/s", result["photons_per_second"]),
                ("Peak worker RSS KiB", result["peak_worker_rss_kib"]),
                ("Through process exit ms", result["elapsed_ms"]),
                ("Fixture SHA-256", result["fixture_sha256"]),
                ("Counts SHA-256", result["counts_sha256"]),
            )
        )
        counts = _table(
            (
                "Cumulative photons",
                "Transmitted",
                "Estimate",
                "Wilson 95% lower",
                "Wilson 95% upper",
                "Absolute error",
            ),
            [
                (
                    point["samples"],
                    point["transmitted"],
                    f"{point['estimate']:.9f}",
                    f"{point['lower']:.9f}",
                    f"{point['upper']:.9f}",
                    f"{point['absolute_error']:.9f}",
                )
                for point in result["convergence"]
            ],
        )
        links = "".join(
            f'<a href="/benchmark-export?attempt={attempt}&amp;format={kind}">{kind.upper()}</a>'
            for kind in ("json", "csv", "svg")
        )
        sections.append(
            f"<details{attributes}><summary>{summary}</summary>{fields}"
            f'<div class="benchmark-plot">{slab_plot(result)}</div>{counts}'
            f'<div class="pages">{links}<a href="/routing?attempt={attempt}#receipt-{attempt}">'
            f'Routing receipt</a><a href="#receipt-{attempt}">Execution receipt</a></div></details>'
        )
    return heading + "".join(sections)


def _portfolio_page(studies, study, params):
    def link(label, **query):
        return f'<a href="/portfolio?{escape(urlencode(query), quote=True)}">{escape(label)}</a>'

    content = "<h1>Scientific portfolios</h1>"
    if not study:
        content += '<p class="muted">No stored scientific portfolio.</p>'
    else:
        identity = study["study_id"]
        trace = params.get("trace", next(iter(study["traces"])))
        strategies = study["traces"][trace]["strategies"]
        selected = params.get("strategy", next(iter(strategies)))
        metrics = strategies[selected]
        content += '<p>Simulated schedules. Scientific outputs require separate measured evidence.</p>'
        content += '<nav aria-label="Studies">' + "".join(
            link(created, study=study_id) for study_id, created in studies
        ) + "</nav>"
        content += '<nav aria-label="Arrival traces">' + "".join(
            link(name, study=identity, trace=name, strategy=selected) for name in study["traces"]
        ) + "</nav>"
        content += _table(
            ("Strategy", "Scheduled", "Scientifically validated", "Allocated remote ms", "Idle ms", "p95 scheduled ms", "Full makespan"),
            [
                (strategy, row["scheduled_completions"], row["scientifically_validated"],
                 row["allocated_remote_ms"], row["idle_remote_ms"], row["p95_scheduled_latency_ms"],
                 row["full_makespan_ms"])
                for strategy, row in strategies.items()
            ],
        )
        content += '<nav aria-label="Strategies">' + "".join(
            link(name, study=identity, trace=trace, strategy=name) for name in strategies
        ) + "</nav>"
        comparison = study["traces"][trace].get("automatic_against_best_scheduled_baseline", {})
        if comparison.get("matched_task_ids"):
            content += "<h3>Simulated comparison on matching tasks</h3>" + _table(
                ("Strategy", "Matched tasks", "Elapsed ms", "p95 scheduled latency ms"),
                [
                    (label, comparison["matched_jobs"], comparison[f"{mode}_elapsed_ms"],
                     comparison[f"{mode}_p95_scheduled_latency_ms"])
                    for mode, label in (("automatic", "automatic"), ("baseline", comparison["baseline"]))
                ],
            )
        content += '<div class="pages">' + "".join(
            f'<a href="/portfolio-export?study={identity}&amp;format={kind}">{kind.upper()}</a>'
            for kind in ("json", "csv")
        ) + "</div>"
        horizon = max(1, study["horizon_ms"])
        completion = sorted(
            row["result_ms"] for row in metrics["tasks"].values()
            if row["status"] == "scheduled-completion"
        )
        points = ["35,149"]
        for index, timestamp in enumerate(completion):
            x = 35 + min(horizon, timestamp) * 650 / horizon
            points.extend((f"{x:.2f},{149 - index * 1.15:.2f}", f"{x:.2f},{149 - (index + 1) * 1.15:.2f}"))
        points.append(f"685,{149 - len(completion) * 1.15:.2f}")
        content += (
            f"<h2>{escape(trace)} · {escape(selected)}</h2>"
            '<div class="benchmark-plot"><svg xmlns="http://www.w3.org/2000/svg" '
            'viewBox="0 0 720 185" width="720" height="185" role="img">'
            '<title>Cumulative simulated task completions</title>'
            '<path d="M35 32V149H685" stroke="#90a4ae" fill="none"/>'
            f'<polyline points="{" ".join(points)}" stroke="#a9ebc6" stroke-width="2" fill="none"/>'
            '<text x="35" y="170" fill="#eef3f6">0 s</text>'
            f'<text x="685" y="170" text-anchor="end" fill="#eef3f6">{horizon / 1000:g} s</text>'
            '<text x="28" y="38" text-anchor="end" fill="#eef3f6">100</text></svg></div>'
        )
        if metrics.get("resource_usage_ms"):
            phases = (
                "queue", "setup", "transfer", "compute", "validation", "teardown",
                "idle", "allocated",
            )
            content += "<h3>Simulated resource time</h3>" + _properties((
                ("Cold starts", metrics.get("cold_starts")),
                ("Deadline misses", metrics.get("deadline_misses")),
                ("Estimated Modal µUSD per scheduled result", metrics.get("estimated_modal_microusd_per_scheduled_result")),
            )) + _table(
                ("Resource", "Queue s", "Setup s", "Transfer s", "Active compute s",
                 "Validation s", "Teardown s", "Idle s", "Allocated s"),
                [
                    (name, *(usage.get(phase + "_ms", 0) / 1000 for phase in phases))
                    for name, usage in metrics["resource_usage_ms"].items()
                ],
            )
            if metrics.get("lease_decisions"):
                content += _table(
                    ("Simulated lease decision", "Count"), metrics["lease_decisions"].items(),
                )
        rows = study["manifest"]
        family = params.get("family")
        resource = params.get("resource")
        memory = params.get("memory")
        common = dict(study=identity, trace=trace, strategy=selected)
        content += '<nav aria-label="Families">' + link("All families", **common) + "".join(
            link(name, **common, family=name) for name in sorted({task["family"] for task in rows})
        ) + "</nav>"
        content += '<nav aria-label="Resources">' + "".join(
            link(name, **common, resource=name)
            for name in sorted({row["resource"] for row in metrics["tasks"].values() if row.get("resource")})
        ) + "</nav>"
        if params.get("task"):
            task_id = params["task"]
            task = next(item for item in rows if item["id"] == task_id)
            result = metrics["tasks"][task_id]
            content += f"<h2>{escape(task_id)}</h2>" + _properties((
                ("Fixture", task["fixture"]),
                ("Output expected", task["output"]),
                ("Validation required", task["validation"]),
                ("Scientific result", result.get("scientific_validation", "unavailable")),
                ("Schedule status", result["status"]),
                ("Lease policy decision", result.get("lease_reason")),
                ("Measured result checksum", (study["calibrations"].get(task["family"]) or {}).get("sha256")),
            ))
            for title, field in (("Workload parameters", task["parameters"]),
                                 ("Simulated phases in ms", result.get("phases_ms", {})),
                                 ("Rejected alternatives", result.get("reasons", {}))):
                content += f"<h3>{title}</h3>" + _properties(field.items())
            calibration = study["calibrations"].get(task["family"])
            if calibration:
                content += "<h3>Measured calibration for this workload family</h3>"
                output = calibration.get("scientific_summary", {})
                content += _properties(
                    (key.replace("_", " "), value)
                    for key, value in output.items() if not isinstance(value, (dict, list))
                )
                preview = calibration.get("preview_png")
                if preview and len(preview) <= 350_000 and fullmatch(r"[a-zA-Z0-9+/=]+", preview):
                    content += (
                        f'<img src="data:image/png;base64,{preview}" width="320" height="180" '
                        'alt="Measured CPU render of the Classroom scene">'
                    )
                if calibration.get("bands"):
                    content += _table(
                        ("CPU screen", "Width", "Height", "Samples", "Measured frame s", "Peak host RSS KiB"),
                        [
                            tuple(band[key] for key in (
                                "band", "width", "height", "samples", "frame_seconds_through_png",
                                "peak_process_rss_kib",
                            ))
                            for band in calibration["bands"]
                        ],
                    )
                parameters = output.get("parameters", {})
                if parameters:
                    content += _table(
                        ("Parameter", "Mean", "Reference mean", "95% credible interval", "Split R-hat"),
                        [(parameter, value["mean"], value["reference_mean"],
                          value["credible_interval_95"], value["split_rhat"])
                         for parameter, value in parameters.items()],
                    )
                    for parameter, value in parameters.items():
                        traces = value.get("trace_samples", [])
                        if not traces:
                            continue
                        low, high = min(map(min, traces)), max(map(max, traces))
                        if low == high:
                            continue
                        content += (
                            '<div class="benchmark-plot"><svg xmlns="http://www.w3.org/2000/svg" '
                            'viewBox="0 0 720 130" width="720" height="130" role="img">'
                            f'<title>Measured {escape(parameter)} trace</title>'
                            f'<text x="35" y="20" fill="#eef3f6">{escape(parameter)} · four chains</text>'
                        )
                        for trace_values, color in zip(traces, ("#a9ebc6", "#7dd3fc", "#ffd59c", "#e9abf9"), strict=True):
                            coords = " ".join(
                                f"{35 + index * 650 / max(1, len(trace_values) - 1):.2f},"
                                f"{115 - 80 * (sample - low) / (high - low):.2f}"
                                for index, sample in enumerate(trace_values)
                            )
                            content += f'<polyline points="{coords}" fill="none" stroke="{color}" opacity=".72"/>'
                        content += "</svg></div>"
            content += '<p><a href="/execution#benchmark-results">Measured CPU slab results and routing receipts</a></p>'
        else:
            for task in rows:
                task_id = task["id"]
                result = metrics["tasks"][task_id]
                if family and family != task["family"] or resource and resource != result.get("resource"):
                    continue
                if memory is not None and task["memory_mib"] != int(memory):
                    continue
                content += (
                    '<p class="table" style="padding:8px">'
                    + link(task_id, **common, task=task_id)
                    + f' · {_value(result["status"])} · {_value(result.get("resource"))}'
                    + " · " + link(f'{task["memory_mib"]} MiB', **common, memory=task["memory_mib"])
                    + f' · {_value(result.get("result_ms"))} ms</p>'
                )
    return (
        '<!doctype html><html lang="en"><meta charset="utf-8"><title>Scientific portfolios</title>'
        f'<style>{STYLE}</style><main><p><a href="/execution#benchmark-results">Execution Analytics</a></p>'
        f"{content}</main></html>"
    )


def _receipt(row, view, phases):
    workload, decision = row["workload"], row["decision"]
    selected = (
        None
        if not decision or decision["selected_index"] is None
        else decision["alternatives"][decision["selected_index"]]
    )
    selected_impl = (
        selected["implementation"]["implementation_id"] if selected else None
    )
    target = row["target"] or {}
    fields = [
        ("Request", row["request_id"]),
        ("Operation index", row["operation_index"]),
        ("Job", row["job_id"]),
        ("Attempt", row["attempt_id"]),
        ("Actual provider", target.get("provider_id")),
        ("Actual resource", target.get("resource_id")),
        ("Actual hardware", target.get("hardware")),
        ("Actual account", target.get("account_ref")),
        ("Implementation", selected_impl),
        ("Assignment", row["assignment_id"]),
    ]
    if row.get("local_cuda_runtime_status") is not None:
        fields.append(("Local CUDA runtime status", row["local_cuda_runtime_status"]))
    content = _properties(fields)
    if row.get("lease_decisions"):
        content += "<h3>Synthetic lease decisions</h3>" + _table(
            (
                "Mode",
                "Reason",
                "Successor job",
                "Estimated saving ms",
                "Estimated reserve µUSD",
                "Idle until UTC",
            ),
            [
                (
                    decision["mode"],
                    decision["reason"],
                    decision["successor_job_id"],
                    decision["estimated_saved_ms"],
                    decision["estimated_reserve_microusd"],
                    _stamp(decision["idle_until"]),
                )
                for decision in row["lease_decisions"]
            ],
        )
    if row.get("lease_tasks"):
        content += "<h3>Tasks on this assignment</h3>" + _table(
            (
                "Request",
                "Operation",
                "Job",
                "Attempt",
                "Ready UTC",
                "Deadline UTC",
                "Start UTC",
                "End UTC",
                "Outcome",
            ),
            [
                (
                    task["request_id"],
                    task["operation_index"],
                    task["job_id"],
                    task["attempt_id"],
                    _stamp(task["ready_at"]),
                    _stamp(task["deadline"]),
                    _stamp(task["started_at"]),
                    _stamp(task["ended_at"]),
                    task["outcome"],
                )
                for task in row["lease_tasks"]
            ],
        )
    shape = row.get("embedding_shape")
    if view == "routing" and shape:
        counts = shape["token_counts"]
        content += _properties([
            ("Embedding role", shape["role"]),
            ("Tokens per input", f"{min(counts)}–{max(counts)}"),
            ("ONNX Runtime", shape["runtime_version"]),
            ("CPU threads", shape["threads"]),
            ("Shadow device check ms", row["shadow_device_check_ms"]),
        ])
    if view in ("execution", "lifecycle"):
        content += _properties(
            [
                ("Queue ms", phases["queue_ms"]),
                ("Attempt start → allocation request ms", phases["preflight_observation_ms"]),
                (
                    "Allocation request → observed assignment ms",
                    phases["allocation_observation_ms"],
                ),
                ("Observed assignment → execution submission ms", phases["post_assignment_observation_ms"]),
                ("Fixture preparation ms", phases["preparation_ms"]),
                ("Fixture initialization ms", phases["initialization_ms"]),
                ("Fixture compilation ms", phases["compilation_ms"]),
                ("Fixture input staging ms", phases["transfer_ms"]),
                ("Fixture computation ms", phases["computation_ms"]),
                ("Fixture result staging ms", phases["result_staging_ms"]),
                ("Local CUDA admission ms", row.get("local_cuda_preflight_ms")),
                ("Local CUDA session setup ms", row.get("local_cuda_setup_ms")),
                ("Local CUDA embedding pass ms", row.get("local_cuda_embedding_ms")),
                ("Execution call and result validation ms", phases["execution_call_ms"]),
                ("Execution time outside the measured fixture ms", phases["execution_unattributed_ms"]),
                ("Observed teardown ms", phases["release_observation_ms"]),
                (
                    "Attempt start → confirmed release ms",
                    phases["request_to_release_ms"],
                ),
            ]
        )
        calls = row.get("colab_mcp_calls", [])
        if calls or row.get("colab_mcp_calls_omitted"):
            content += _table(
                ("MCP phase", "Operation", "Client wall ms", "Outcome"),
                [(call["phase"], call["operation"], call["elapsed_ms"], call["outcome"])
                 for call in calls],
            )
            content += _properties([
                ("Execute RPC time outside the fixture ms", phases["colab_mcp_execution_unattributed_ms"]),
                ("MCP timings omitted", row["colab_mcp_calls_omitted"]),
            ])
        if row["credit"]:
            credit = row["credit"]
            content += _properties(
                [
                    ("Credit reservation status", credit["status"]),
                    ("Reserved USD cents", credit["reserved_cents"]),
                    ("Confirmed usage USD cents", credit["confirmed_usage_cents"]),
                    ("Billing verification", credit["confirmation_source"]),
                ]
            )
    if view == "execution":
        content += _properties(
            [
                ("Workload", workload["workload_class"]),
                ("Size (" + workload["unit"] + ")", workload["size"]),
                ("Wall ms", row["elapsed_ms"]),
                ("Worker pipeline ms", row["worker_pipeline_ms"]),
                ("Worker CPU core-s", row["cpu_core_seconds"]),
                ("Peak worker KiB", row["peak_worker_rss_kib"]),
                (
                    "Input " + workload["unit"] + " per pipeline s",
                    workload["size"] * 1000 / row["worker_pipeline_ms"]
                    if row["worker_pipeline_ms"]
                    else None,
                ),
                ("Error code", row["error_code"]),
            ]
        )
    if view in ("routing", "lifecycle") and row["queue"]:
        queue = row["queue"]
        content += _properties(
            [
                ("Queue state", queue["state"]),
                ("Queue request", queue["request_ref"]),
                ("Entered queue", _stamp(queue["entered_at"])),
                ("Queue wait s", queue["wait_elapsed_seconds"]),
                ("Queue budget s", queue["max_wait_seconds"]),
                ("Queue deadline", _stamp(queue["deadline_at"])),
                (
                    "Estimated remaining wait s",
                    queue["estimated_remaining_wait_seconds"],
                ),
            ]
        )
        content += _table(
            ("Queue state", "Observed UTC"),
            [
                (event["state"], _stamp(event["observed_at"]))
                for event in row["queue_transitions"]
            ],
        )
    measurement = row["notebook_measurement"]
    if measurement is not None:
        content += _properties(
            [
                ("Measurement source", measurement["confirmation_source"]),
                ("Held-out accuracy", measurement["held_out_accuracy"]),
                ("Setup wall ms", measurement["setup_ms"]),
                ("Computation wall ms", measurement["computation_wall_ms"]),
                ("GPU stream elapsed ms", measurement["device_stream_elapsed_ms"]),
                (
                    "Peak measured PyTorch tensor bytes",
                    measurement["peak_tensor_bytes"],
                ),
                (
                    "Allocation request → first assigned observation ms",
                    measurement["allocation_request_to_assignment_observation_ms"],
                ),
                (
                    "Observed assigned → first release confirmation ms",
                    measurement["observed_assignment_to_release_ms"],
                ),
                (
                    "Allocation request → first release confirmation ms",
                    measurement["allocation_request_to_release_observation_ms"],
                ),
            ]
        )
    tensor = row["tensor_measurement"]
    if tensor is not None and view == "execution":
        content += _properties(
            [
                ("Tensor fixture", tensor["fixture_id"]),
                ("JAX version", tensor["jax_version"]),
                ("jaxlib version", tensor["jaxlib_version"]),
                ("NumPy version", tensor["numpy_version"]),
                ("Matrix side", tensor["size"]),
                ("Synchronized iterations", len(tensor["computation_ms"])),
                ("Validated cells", tensor["validated_cells"]),
                ("Maximum absolute error", tensor["max_absolute_error"]),
            ]
        )
    capacity = row.get("tensor_capacity_measurement")
    if capacity and view == "execution":
        content += _properties([
            ("Capacity fixture", capacity["fixture"]),
            ("Batch × rows × columns", f'{capacity["batch"]} × {capacity["size"]} × {capacity["size"]}'),
            ("PyTorch version", capacity["pytorch"]),
            ("CUDA version", capacity["cuda"]),
            ("Free device GiB before allocation", round(capacity["free_before_bytes"] / 2**30, 3)),
            ("Peak tensor GiB", round(capacity["peak_tensor_bytes"] / 2**30, 3)),
            ("Peak allocator GiB", round(capacity["peak_reserved_bytes"] / 2**30, 3)),
            ("CUDA event total ms", round(sum(capacity["device_ms"]), 3)),
            ("Validated cells", capacity["validated_cells"]),
            ("Maximum absolute error", capacity["max_absolute_error"]),
        ])
    embedding = row.get("embedding_measurement")
    if embedding and view == "execution":
        content += _properties([
            ("E5 revision", embedding["revision"]),
            ("E5 representation", embedding["representation"]),
            ("Public artifact acquisition ms", phases["public_artifact_acquisition_ms"]),
            ("E5 embedding pass ms", phases["embedding_pass_ms"]),
            ("E5 component parity bound", embedding["parity_bin_width"]),
        ])
    for label, recorded in (
        (
            ("Execution decision", decision),
            ("Shadow decision", row["shadow_decision"]),
        )
        if view == "routing"
        else ()
    ):
        if not recorded:
            continue
        content += f"<h3>{label}</h3>"
        content += _properties(
            [
                ("Policy version", recorded["policy_version"]),
                ("Rationale", recorded["rationale"]),
            ]
        )
        content += _table(
            (
                "Implementation",
                "Provider",
                "Resource",
                "Account",
                "Policy result",
                "Availability evidence",
                "Queue state",
                "Quota scope",
                "Estimate p95 ms",
                "Samples",
                "Evidence",
            ),
            [
                (
                    opt["implementation"]["implementation_id"],
                    opt["target"]["provider_id"],
                    opt["target"]["resource_id"],
                    opt["target"]["account_ref"],
                    "selected"
                    if index == recorded["selected_index"]
                    else (", ".join(opt["reasons"]) or "admitted"),
                    opt["availability"],
                    (opt["queue"] or {}).get("state"),
                    opt["quota_scope_id"],
                    (opt["estimate"] or {}).get("p95_ms"),
                    (opt["estimate"] or {}).get("samples"),
                    (opt["estimate"] or {}).get("source"),
                )
                for index, opt in enumerate(recorded["alternatives"])
            ],
        )
    if view == "lifecycle":
        content += _properties(
            [
                ("Owned", "yes" if row["owned"] else "no"),
                ("Lifecycle state", row["state"]),
                (
                    "Allocation acknowledgement",
                    "unknown"
                    if row["allocation_unknown"]
                    else "recorded"
                    if row["owned"]
                    else None,
                ),
                ("Created", _stamp(row["created_at"])),
                ("Allocation requested", _stamp(row["allocation_requested_at"])),
                ("Assigned", _stamp(row["assigned_at"])),
                ("Execution started", _stamp(row["execution_started_at"])),
                ("Outcome recorded", _stamp(row["ended_at"])),
                ("Release requested", _stamp(row["release_requested_at"])),
                ("Release confirmed", _stamp(row["released_at"])),
                ("Release status", row["release_status"]),
                ("Measured teardown ms", row["teardown_ms"]),
                (
                    "Assignment → confirmed release s",
                    _duration(row["assigned_at"], row["released_at"]),
                ),
            ]
        )
    return (
        f'<details id="receipt-{row["attempt_id"]}"><summary>{_value(workload["capability"])} · {_value(row["source"])} · '
        f"{_value(row['outcome'] or row['state'])} · {_value(_stamp(row['created_at']))}</summary>{content}</details>"
    )


def render(data, view, params):
    title = escape(dict(VIEWS)[view])
    links = []
    for slug, label in VIEWS:
        url = (
            "/"
            + slug
            + "?"
            + urlencode({k: v for k, v in params.items() if k != "offset"})
        )
        current = ' aria-current="page"' if slug == view else ""
        links.append(
            f'<a href="{escape(url, quote=True)}"{current}>{escape(label)}</a>'
        )
    filters = "".join(
        f'<label>{label}<input name="{key}" value="{escape(params.get(key, ""), quote=True)}" maxlength="120"></label>'
        for key, label in (
            ("start", "Start UTC"),
            ("end", "End UTC"),
            ("provider", "Provider"),
            ("resource", "Resource"),
            ("source", "Evidence source"),
            ("hardware", "Hardware"),
            ("account", "Account alias"),
            ("capability", "Capability"),
            ("implementation", "Implementation"),
            ("workload", "Workload class"),
            ("outcome", "Outcome"),
            ("request", "Request"),
            ("job", "Job"),
            ("attempt", "Attempt"),
        )
    )
    form = f'<form method="get" action="/{view}">{filters}<button>Apply</button></form>'
    body = ""
    if data["window_truncated"]:
        body += '<p class="alert">Summary unavailable for this window. Narrow the date range or filters.</p>'
    if data["unresolved"]:
        body += f'<p class="alert">{data["unresolved"]} owned assignments with pending or unresolved release in this view.</p>'
    if data["unknown_allocations"]:
        body += f'<p class="alert">{data["unknown_allocations"]} allocation acknowledgements outstanding.</p>'
    body += {"overview": _overview, "capacity": _capacity, "execution": _execution}.get(
        view, lambda _: ""
    )(data)
    if view == "execution":
        body += _benchmark_results(data, params)
    if view == "lifecycle":
        body += "<h2>Provider attempts awaiting reconciliation</h2>" + _table(
            (
                "Attempt",
                "Provider",
                "Account",
                "Created",
                "Allocation uncertain",
                "Release status",
            ),
            [
                (
                    r["attempt"],
                    r["provider"],
                    r["account"],
                    _stamp(r["created_at"]),
                    r["allocation_unknown"],
                    r["release_status"],
                )
                for r in data["provider_reconciliation"]
            ],
        )
        body += "<h2>Allocation queue measurements</h2>" + _table(
            (
                "Source",
                "Allocation requests",
                "Assigned",
                "Execution started",
                "Assigned queue samples",
                "Assigned queue p95 s",
                "Censored waits",
            ),
            [
                (
                    source,
                    item["allocation_requests"],
                    item["assigned"],
                    item["started"],
                    item["queue_assigned_samples"],
                    item["queue_assigned_p95_seconds"],
                    item["queue_censored_samples"],
                )
                for source, item in data["summary"].items()
                if item["allocation_requests"]
            ],
        )
    if view in {"execution", "routing", "lifecycle"}:
        receipts = data["receipts"]
        body += "<h2>Execution receipts</h2>" + (
            "".join(
                _receipt(row, view, data["receipt_phases"][row["attempt_id"]])
                for row in receipts
            )
            or '<p class="muted">No matching receipts.</p>'
        )
        pages = []
        offset, limit = data["offset"], data["limit"]
        for label, next_offset, show in (
            ("Previous", max(0, offset - limit), offset > 0),
            ("Next", offset + limit, offset + limit < data["matched"]),
        ):
            if show:
                query = escape(
                    urlencode({**params, "offset": next_offset, "limit": limit}),
                    quote=True,
                )
                pages.append(f'<a class="button" href="/{view}?{query}">{label}</a>')
        body += '<div class="pages">' + "".join(pages) + "</div>"
    return f"""<!doctype html><html lang="en"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{title} · Model Pool</title>
<style>{STYLE}</style><header><strong>Model Pool MCP</strong><small>Local · Read-only</small></header>
<main><nav aria-label="Compute views">{"".join(links)}</nav><h1>{title}</h1>
<p class="muted">Window {_value(_stamp(data["start"]))} → {_value(_stamp(data["end"]))}
 · As of {_value(_stamp(data["as_of"]))}</p>{form}{body}</main></html>"""


def make_server(ledger, port=8890, *, budget_rows=None, usage_view=None):
    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(2)
            super().setup()

        def log_message(self, *_):
            pass

        def do_GET(self):
            host = f"127.0.0.1:{self.server.server_port}"
            if (
                self.headers.get_all("Host") != [host]
                or self.headers.get("Origin") not in (None, "http://" + host)
                or self.headers.get("Sec-Fetch-Site") == "cross-site"
            ):
                self.send_error(403)
                return
            try:
                if len(self.path) > 2048:
                    raise ValueError
                url = urlsplit(self.path)
                view = url.path.removeprefix("/") or "overview"
                allowed = (
                    ("overview", "capacity") if usage_view is not None
                    else (*dict(VIEWS), "benchmark-export", "portfolio", "portfolio-export")
                )
                if url.netloc or view not in allowed:
                    self.send_error(404)
                    return
                pairs = parse_qsl(url.query, max_num_fields=17, keep_blank_values=False)
                params = dict(pairs)
                if len(params) != len(pairs):
                    raise ValueError
                filename = None
                if usage_view is not None:
                    body, mime = usage_view(ledger, params), "text/html"
                elif view in ("portfolio", "portfolio-export"):
                    studies = ledger.portfolios()
                    identity = params.get("study", studies[0][0] if studies else None)
                    if identity is not None and not fullmatch(r"[a-f0-9]{32}", identity):
                        raise ValueError
                    study = ledger.portfolio(identity) if identity else None
                    if (identity and not study) or (view == "portfolio-export" and not study):
                        self.send_error(404)
                        return
                    if view == "portfolio-export":
                        kind = params.get("format")
                        if kind not in ("json", "csv"):
                            raise ValueError
                        body, mime = (
                            (json.dumps(study, indent=2) + "\n", "application/json")
                            if kind == "json" else (export_portfolio_csv(study), "text/csv")
                        )
                        filename = f"scientific-portfolio-{identity}.{kind}"
                    else:
                        if params.keys() - {"study", "trace", "strategy", "task", "family", "resource", "memory"}:
                            raise ValueError
                        try:
                            body, mime = _portfolio_page(studies, study, params), "text/html"
                        except (KeyError, StopIteration):
                            self.send_error(404)
                            return
                elif view == "benchmark-export":
                    if params.keys() != {"attempt", "format"} or not fullmatch(
                        r"[a-f0-9]{32}", params["attempt"]
                    ):
                        raise ValueError
                    kind = params["format"]
                    if kind not in ("json", "csv", "svg"):
                        raise ValueError
                    receipt, _ = ledger.attempt(params["attempt"])
                    if not receipt or not receipt.slab_measurement:
                        self.send_error(404)
                        return
                    body, mime = export_slab(receipt, kind)
                    filename = f"absorbing-slab-{receipt.attempt_id}.{kind}"
                else:
                    data = report(ledger, params)
                    if view == "capacity" and budget_rows is not None:
                        data["hpc_budget_rows"] = budget_rows(ledger, data["filters"])
                    body, mime = (
                        render(data, view, params),
                        "text/html",
                    )
                result = body.encode()
            except ValueError:
                self.send_error(400)
                return
            except (OSError, SQLiteError):
                self.send_error(503)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            if filename:
                self.send_header(
                    "Content-Disposition", f'attachment; filename="{filename}"'
                )
            self.send_header("Content-Length", str(len(result)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; style-src 'unsafe-inline'; img-src data:; "
                "form-action 'self'; frame-ancestors 'none'; base-uri 'none'",
            )
            self.end_headers()
            self.wfile.write(result)

    return HTTPServer(("127.0.0.1", port), Handler)
