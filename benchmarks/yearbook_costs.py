"""Preserve unknown costs after the interrupted GDP capture without imputing them."""

import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import yearbook as study
import yearbook_recovery as recovery
import yearbook_score as score
from bulletin_score import usage
from check import HERE, LOCK, digest, require


def measured(pages, mode):
    known = [p for p in pages if p[mode]["seconds"] is not None]
    unknown = [p["page"] for p in pages if p[mode]["seconds"] is None]
    rows = [p[mode] for p in pages]
    observed = usage([p for p in known if p[mode]["peak_kib"] is not None], mode)
    times = [p[mode]["seconds"] for p in known]
    peaks = [r["peak_kib"] for r in rows if r["peak_kib"] is not None]
    values = {
        "status": dict(Counter(r["status"] for r in rows)),
        "errors": dict(
            Counter(r["error"] or "unknown" for r in rows if r["status"] != "ok")
        ),
        "checks": [r["checks"] for r in rows if r["checks"]],
        "model_loads": dict(Counter(str(r["models"]) for r in rows)),
        "traced": sum(r["traced"] for r in rows),
        "unknown_seconds": unknown,
        "unknown_peak": [p["page"] for p in pages if p[mode]["peak_kib"] is None],
        "timed_seconds": sum(times),
        "total_seconds": None if unknown else sum(times),
        "observed_peak_kib": max(peaks),
        "peak_kib": max(peaks) if len(peaks) == len(pages) else None,
        "cold_seconds": rows[0]["seconds"],
        "observed_warm_p50": observed["warm_p50"],
        "observed_warm_p95": observed["warm_p95"],
    }
    return values


def report():
    path = HERE / "yearbook-recovery.json"
    first = json.loads(path.read_text())
    second = json.loads(recovery.RESTART.read_text())
    require(
        second["previous"] == digest(path)
        and first["adapter"]
        == second["prior_helper"]
        == digest(HERE / "archive/yearbook_recovery.py.txt")
        and second["adapter"] == digest(HERE / "yearbook_recovery.py")
        and first["plan"] == second["plan"] == digest(study.PLAN)
        and first["protocol"] == second["protocol"] == LOCK
        and digest(study.DATA / "gdp.log") == first["log"] == second["log"]
        and digest(study.DATA / "resume.log") == second["prior_log"]
        and all(second["prior"][k] == v for k, v in first["prior"].items()),
        "Recovery identity",
    )
    observed = {k: score.read(k) for k in study.SOURCES}
    pin = json.loads(study.PLAN.read_text())
    require(
        pin["protocol"] == LOCK
        and pin["sources"] == study.SOURCES
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and all(digest(study.DATA / k) == v for k, v in pin["files"].items()),
        "Original study",
    )
    _, record, pages, _ = observed["gdp"]
    require(
        record["recovery"] == digest(recovery.RESTART)
        and record["count"] is None
        and digest(study.DATA / "income/decisions")
        == second["other_capture"]
        == first["other_capture"]
        and all(record["files"][k] == v for k, v in second["prior"].items())
        and pages[7] == recovery.missing()
        and pages[8]["native"] == recovery.missing()["native"],
        "Capture identity",
    )
    results = {}
    for key, (proof, record, pages, answers) in observed.items():
        incomplete = [p["page"] for p in pages if p["render"] is None]
        require(incomplete == ([8] if key == "gdp" else []), "Render coverage")
        with patch.object(score, "usage", measured):
            # Score every cell. Sum only the observed rendering times.
            value = score.score(
                key,
                (
                    proof,
                    record,
                    [{**p, "render": p["render"] or 0} for p in pages],
                    answers,
                ),
            )
        value["observed_render_seconds"] = value["render_seconds"]
        if incomplete:
            value["render_seconds"] = None
        results[key] = value
    return {
        "receipt": pin,
        "adapter": digest(Path(__file__)),
        "recovery": digest(recovery.RESTART),
        "results": results,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
