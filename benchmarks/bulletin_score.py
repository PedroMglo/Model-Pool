"""Reconcile evidence against separate annual CSVs after sealing predictions."""

import csv
import json
import math
import re
import time
from collections import Counter, defaultdict
from decimal import Decimal

import bulletin as study
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import seal

HEADER = re.compile(r"^\s*Table\s+7\s*\.\s*(\d)(?:\s*([a-d])\b)?(?:\s|$)", re.IGNORECASE)
ROW = re.compile(
    r"^\s*((?:19|20)\d{2})\b\s*(?:(?:Total|Average|End of Year|Year)\b)?[ .…:|]*", re.IGNORECASE
)
NUMBER = re.compile(r"[+-]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d{1,3})?")
MISSING = {"NA", "N/A", "(S)", "(Z)", "-", "--", "—", "(NA)"}
MODES = ("native", "raster", "agreement", "complement")


def parse(line, width):
    match = ROW.match(line)
    if not match:
        return None
    tail = line[match.end() :].replace("−", "-")
    cells = []
    for field in tail.split():
        if field in {"|", "R", "P", "E", "*"} or re.fullmatch("[a-z]", field):
            continue
        if field.upper() in MISSING:
            cells.append(None)
            continue
        value = re.sub(r"^[RPE](?=[+-]?\d)", "", field)
        if not NUMBER.fullmatch(value):
            return None
        cells.append(value.replace(",", ""))
    if len(cells) != width:
        return None
    return int(match.group(1)), cells


def locate(pages, mode):
    locations = defaultdict(list)
    rows = defaultdict(list)
    for page in pages:
        evidence = page[mode]
        if evidence["status"] != "ok":
            continue
        lines = evidence["text"].splitlines()
        keys = {
            ("0" + m[1] + (m[2] or "")).lower()
            for line in lines[:20]
            if (m := HEADER.match(line))
        }
        if len(keys) != 1:
            continue
        key = next((k for k in study.COLUMNS if k.lower() in keys), None)
        if not key:
            continue
        locations[key].append(page["page"])
        for n, line in enumerate(lines, 1):
            result = parse(line, study.COLUMNS[key])
            if result and result[0] in study.YEARS:
                rows[key, result[0]].append((page["page"], n, result[1]))
    answers = {}
    for (k, y), matches in rows.items():
        if len(matches) == 1:
            page, n, cells = matches[0]
            for j, c in enumerate(cells, 1):
                if c is not None:
                    answers[k, y, j] = [(page, n, c)]
    return dict(locations), answers


def combine(a, b):
    common, union = {}, {}
    for key in sorted(a.keys() | b.keys()):
        if key in a and key in b:
            left, right = a[key][0], b[key][0]
            if left[0] == right[0] and left[2] == right[2]:
                common[key] = a[key] + b[key]
                union[key] = common[key]
        else:
            union[key] = a.get(key, b.get(key))
    return common, union


def truth():
    out = {}
    for k, width in study.COLUMNS.items():
        with (study.DATA / f"{k}.csv").open(encoding="latin1") as stream:
            for r in csv.DictReader(stream):
                ym = r["YYYYMM"]
                y = int(ym[:4])
                if ym[4:] != "13" or y not in study.YEARS:
                    continue
                j = int(r["Column_Order"])
                key = k, y, j
                require(1 <= j <= width and key not in out, "Reference identity")
                value = r["Value"]
                out[key] = (
                    Decimal(value)
                    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", value)
                    else None
                )
    return out


def matches(answer, gold):
    if not answer or gold is None:
        return False
    value = Decimal(answer[0][2])
    return (
        abs(gold - value) <= Decimal("0.5") * Decimal(10) ** value.as_tuple().exponent
    )


def evaluate(keys, reference, predictions):
    eligible = {k for k in keys if reference.get(k) is not None}
    good = {}
    modes = {}
    for name in MODES:
        answers = predictions[name]
        accepted = eligible.intersection(answers)
        good[name] = {k for k in accepted if matches(answers[k], reference[k])}
        right = len(good[name])
        modes[name] = {
            "accepted": len(accepted),
            "correct": right,
            "wrong": len(accepted) - right,
            "unverified": len((keys - eligible).intersection(answers)),
            "coverage": len(accepted) / len(eligible) if eligible else None,
            "precision": right / len(accepted) if accepted else None,
        }
    for name in MODES:
        modes[name]["versus_native"] = {
            "recovered": len(good[name] - good["native"]),
            "lost": len(good["native"] - good[name]),
            "both_missed": len(eligible - good[name] - good["native"]),
        }
    a, b = predictions["native"], predictions["raster"]
    conflicts = eligible.intersection(a, b) - predictions["agreement"].keys()
    return {
        "total": len(keys),
        "absent": len(keys - reference.keys()),
        "eligible": len(eligible),
        "non_numeric": len(keys.intersection(reference) - eligible),
        "conflicts": len(conflicts),
        "native_only_correct_in_conflict": len(
            (conflicts & good["native"]) - good["raster"]
        ),
        "raster_only_correct_in_conflict": len(
            (conflicts & good["raster"]) - good["native"]
        ),
        "modes": modes,
    }


def usage(pages, mode):
    rows = [r[mode] for r in pages]
    times = [r["seconds"] for r in rows]
    return {
        "status": dict(Counter(r["status"] for r in rows)),
        "errors": dict(
            Counter(r["error"] or "unknown" for r in rows if r["status"] != "ok")
        ),
        "checks": [r["checks"] for r in rows if r["checks"]],
        "traced": sum(r["traced"] for r in rows),
        "model_loads": dict(Counter(str(r["models"]) for r in rows)),
        "peak_kib": max(r["peak_kib"] for r in rows),
        "cold_seconds": times[0],
        "warm_p50": sorted(times[1:])[(len(times) - 2) // 2],
        "warm_p95": sorted(times[1:])[math.ceil((len(times) - 1) * 0.95) - 1],
        "total_seconds": math.fsum(times),
    }


def report():
    started = time.monotonic()
    record = json.loads((study.DEST / "seal").read_text())
    plan = json.loads(study.PLAN.read_text())
    require(
        record["plan"] == digest(study.PLAN)
        and plan["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and all(digest(study.DATA / k) == v for k, v in plan["files"].items()),
        "Receipt",
    )
    pages = []
    for n in range(1, study.N + 1):
        path = study.DEST / f"{n}.json"
        require(record["files"][path.name] == digest(path), "Evidence")
        row = json.loads(path.read_text())
        require(row["page"] == n, "Coordinate")
        pages.append(row)
    locations, predictions = {}, {}
    for mode in ("native", "raster"):
        locations[mode], predictions[mode] = locate(pages, mode)
    predictions["agreement"], predictions["complement"] = combine(
        predictions["native"], predictions["raster"]
    )
    prediction_hash = seal(
        {name: sorted(items.items()) for name, items in predictions.items()}
    )
    reference = truth()
    keys = {
        k: {(k, y, j) for y in study.YEARS for j in range(1, n + 1)}
        for k, n in study.COLUMNS.items()
    }
    tables = {k: evaluate(group, reference, predictions) for k, group in keys.items()}
    evaluation = evaluate(
        set().union(*(v for k, v in keys.items() if k != "01")), reference, predictions
    )
    elapsed = record["seconds"] + time.monotonic() - started
    require(elapsed <= plan["case_seconds"], "Case budget")
    return {
        "receipt": plan,
        "evidence": seal(record),
        "predictions": prediction_hash,
        "pages": len(pages),
        "count": record["count"],
        "locations": locations,
        "usage": {k: usage(pages, k) for k in locations},
        "capture_seconds": record["seconds"],
        "render_seconds": math.fsum(p["render"] for p in pages),
        "total_seconds": elapsed,
        "tables": tables,
        "evaluation": evaluation,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
