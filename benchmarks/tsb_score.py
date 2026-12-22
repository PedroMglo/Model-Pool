"""Score the sealed MGAB stratum with the pinned TSB-AD VUS implementation."""

import argparse
import importlib.util
import json
from pathlib import Path

import numpy as np
from check import HERE, LOCK, digest, require, verify
from tsb_inventory import DATA, EVALUATOR, INDEX
from tsb_review import ENGINE, METRIC, payload


def load_metric():
    path = DATA / "basic_metrics.py"
    require(digest(path) == EVALUATOR, "Unrecognized evaluator")
    spec = importlib.util.spec_from_file_location("tsb_basic_metrics", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module.generate_curve


def event_hits(mask, other):
    edges = np.diff(np.r_[0, mask, 0])
    spans = list(
        zip(np.flatnonzero(edges == 1), np.flatnonzero(edges == -1), strict=True)
    )
    return len(spans), sum(int(np.any(other[a:b])) for a, b in spans)


def evaluate(labels, scores, alerts, metric):
    require(
        len(labels) == len(scores) == len(alerts) and np.isfinite(scores).all(),
        "Missing scores",
    )
    actual, hits = event_hits(labels, alerts)
    predicted, matched = event_hits(alerts, labels)
    vus = metric(
        labels.astype(int),
        scores,
        METRIC["window"],
        METRIC["version"],
        METRIC["thresholds"],
    )[-1]
    require(np.isfinite(vus) and 0 <= vus <= 1, "Invalid VUS-PR")
    return {
        "vus_pr": float(vus),
        "events": actual,
        "detected": hits,
        "alerts": predicted,
        "matched": matched,
        "event_precision": matched / predicted if predicted else None,
        "event_coverage": hits / actual if actual else None,
    }


def aggregate(rows):
    by_method = {}
    for name in ("isolation_forest", "robust"):
        counts = {
            key: sum(row[name][key] for row in rows)
            for key in ("events", "detected", "alerts", "matched")
        }
        by_method[name] = {
            **counts,
            "macro_vus_pr": float(np.mean([row[name]["vus_pr"] for row in rows])),
            "event_precision": counts["matched"] / counts["alerts"]
            if counts["alerts"]
            else None,
            "event_coverage": counts["detected"] / counts["events"]
            if counts["events"]
            else None,
        }
    return by_method


def score(folder):
    verify()
    files = json.loads(INDEX.read_text())["acquired"]["MGAB"]["files"]
    receipt = json.loads((folder / "receipt.json").read_text())
    require(
        receipt["lock"] == LOCK
        and receipt["index"] == digest(INDEX)
        and receipt["engine"] == ENGINE
        and receipt["metric"] == METRIC
        and receipt["loader"] == digest(HERE / "tsb_inventory.py")
        and receipt["adapter"] == digest(HERE / "tsb_review.py")
        and receipt["transport"] == digest(HERE / "check.py"),
        "Receipt mismatch",
    )
    sealed = json.loads((folder / "sealed.json").read_text())
    require(
        set(sealed) == set(files)
        and all(digest(folder / (k + ".json")) == v for k, v in sealed.items()),
        "Seal mismatch",
    )
    metric = load_metric()
    results = {}
    for name, spec in files.items():
        row = json.loads((folder / (name + ".json")).read_text())
        labels = np.array([int(r[1]) for r in payload(name, spec)])
        require(set(labels) == {0, 1} and len(labels) == spec["rows"], "Invalid labels")
        scores = np.array(row["scores"])
        baseline = np.array(row["baseline"])
        flags = np.zeros(len(scores), dtype=bool)
        flags[row["alerts"]] = True
        require(np.array_equal(flags, scores > 0), "Threshold mismatch")
        results[name] = {
            "split": spec["split"],
            "calls": len(row["ms"]),
            "total_seconds": row["total_seconds"],
            "p50_ms": float(np.median(row["ms"])),
            "p95_ms": float(np.quantile(row["ms"], 0.95)),
            "max_rss_kib": max(row["rss_kib"]),
            "isolation_forest": evaluate(labels, scores, flags, metric),
            "robust": evaluate(
                labels, baseline, baseline > METRIC["mad_threshold"], metric
            ),
        }
    return {
        "receipt": receipt,
        "predictions_sha256": digest(folder / "sealed.json"),
        "scorer": digest(Path(__file__)),
        "series": results,
        "summary": {
            split: aggregate([r for r in results.values() if r["split"] == split])
            for split in ("dev", "evaluation")
        },
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    print(json.dumps(score(parser.parse_args().folder), indent=2, allow_nan=False))
