"""Report exact cell retrieval, independent coverage and the cost of each ablation."""

import json
import math
import time
from decimal import Decimal

import yearbook as study
from bulletin_score import usage
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import seal


def read(key):
    # Reconstruct all decisions and verify their identity before reading labels.
    saved = json.loads((study.DATA / key / "decisions").read_text())
    evidence, pages, locations, answers = study.predictions(key)
    require(
        saved["positions"] == locations
        and saved["capture"] == seal(evidence)
        and saved["predictions"]
        == {k: seal(sorted(v.items())) for k, v in answers.items()}
        and evidence["seconds"] <= saved["seconds"] <= study.bulletin.LIMIT,
        "Prediction drift",
    )
    return saved, evidence, pages, answers


def labels(key):
    from openpyxl import load_workbook

    book = load_workbook(study.DATA / f"{key}.xlsx", read_only=True, data_only=True)
    spec = study.SOURCES[key]["tables"]
    try:
        by_table = {s.title.split()[-1]: s for s in book if s.title != "Contents"}
        require(
            set(by_table) == set(spec) and len(book.sheetnames) == len(spec) + 1,
            "Unknown table",
        )
        reference = {}
        for name, (height, width) in spec.items():
            items = {}
            for r in by_table[name].iter_rows(values_only=True):
                if not isinstance(r[0], int):
                    continue
                require(
                    1 <= r[0] <= height
                    and r[0] not in items
                    and isinstance(r[1], str)
                    and len(r) >= width + 2
                    and all(v is None for v in r[2 + width :]),
                    "Unknown row",
                )
                values = r[2 : 2 + width]
                require(
                    all(isinstance(x, (int, float)) or x == "...." for x in values),
                    "Unknown field",
                )
                items[r[0]] = values
            require(len(items) == height, "Missing row")
            reference.update(
                {
                    (name, i, j): Decimal(str(v)) if v != "...." else None
                    for i, row in items.items()
                    for j, v in enumerate(row, 1)
                }
            )
        return reference
    finally:
        book.close()


def evaluate(keys, reference, outputs):
    n = len(keys)
    eligible = {k for k in keys if reference[k] is not None}
    good = {}
    data = {}
    for mode, cells in outputs.items():
        accepted = eligible.intersection(cells)
        good[mode] = {k for k in accepted if Decimal(cells[k][0][2]) == reference[k]}
        right = len(good[mode])
        data[mode] = {
            "accepted": len(accepted),
            "correct": right,
            "wrong": len(accepted) - right,
            "on_missing": len((keys - eligible).intersection(cells)),
            "precision": right / len(accepted) if accepted else None,
            "coverage": len(accepted) / len(eligible),
            "recall": right / len(eligible),
        }
    for mode, r in data.items():
        for base in ("native", "complement"):
            r["vs_" + base] = {
                "recovered": len(good[mode] - good[base]),
                "lost": len(good[base] - good[mode]),
                "shared_misses": len(eligible - good[base] - good[mode]),
            }
    conflicts = (
        eligible.intersection(outputs["native"], outputs["raster"])
        - outputs["agreement"].keys()
    )
    return {
        "total": n,
        "eligible": len(eligible),
        "missing": n - len(eligible),
        "conflicts": len(conflicts),
        "native_right_in_conflict": len(conflicts & good["native"]),
        "raster_right_in_conflict": len(conflicts & good["raster"]),
        "methods": data,
    }


def score(key, observed):
    started = time.monotonic()
    proof, record, pages, answers = observed
    reference = labels(key)
    require(
        all(set(v) <= reference.keys() for v in answers.values()),
        "Out-of-scope proposal",
    )
    held = {k for k in reference if (key, k[0]) != ("gdp", "1")}
    tables = {
        t: evaluate({k for k in reference if k[0] == t}, reference, answers)
        for t in study.SOURCES[key]["tables"]
    }
    evaluation = evaluate(held, reference, answers)
    elapsed = proof["seconds"] + time.monotonic() - started
    require(elapsed <= study.bulletin.LIMIT, "Study budget")
    return {
        "proof": proof,
        "costs": {m: usage(pages, m) for m in ("native", "raster")},
        "count": record["count"],
        "render_seconds": math.fsum(p["render"] for p in pages),
        "seconds": elapsed,
        "tables": tables,
        "evaluation": evaluation,
    }


def report():
    pin = json.loads(study.PLAN.read_text())
    require(
        pin["protocol"] == LOCK
        and pin["sources"] == study.SOURCES
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and all(digest(study.DATA / k) == v for k, v in pin["files"].items()),
        "Receipt drift",
    )
    observed = {k: read(k) for k in study.SOURCES}
    return {
        "receipt": pin,
        "results": {k: score(k, row) for k, row in observed.items()},
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
