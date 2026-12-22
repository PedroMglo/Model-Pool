"""Transfer of retrospective anomaly scores. No readings of labels until seal."""

import asyncio
import hashlib
import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import numpy as np
from check import HERE, LOCK, call, digest, require, server
from m4_weekly import cli
from tsb_inventory import DATA, EVALUATOR
from tsb_review import METRIC, POLICY, robust
from tsb_score import evaluate, load_metric
from tsb_sources import TRANSFER, inventory, payload, ranges, records

from model_pool_mcp.policy import fingerprint

PROMPTS = ["Deteta anomalias", "Detect anomalies"]
ARMS = {
    "retrospective": "sklearn-isolationforest",
    "temporal": "bidirectional_analogs_v1",
}
METHODS = [*ARMS, "robust", "agreement"]


def pin():
    require(
        inventory() == json.loads(TRANSFER.read_text())
        and digest(DATA / "basic_metrics.py") == EVALUATOR,
        "Inventory",
    )
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "inventory": digest(TRANSFER),
        "helpers": {
            f: digest(HERE / f)
            for f in [
                "check.py",
                "tsb_review.py",
                "tsb_sources.py",
                "tsb_score.py",
                "m4_weekly.py",
            ]
        },
        "metric": METRIC,
        "metric_sha256": EVALUATOR,
        "policy": POLICY,
        "case_seconds": 1200,
        "prompts": PROMPTS,
        "scope": "All univariate TODS, SMD and Exathlon. Consecutive 1024-sample blocks including short final blocks. Retrospective only. No labels or tuning. Per-file evaluation, no independence assumed between channels.",
        "short": "Under 32 samples the temporal method abstains. Assign neutral zero score and no alert. Include these observations in scoring.",
        "joint": "Minimum of sign-reversed Isolation Forest score divided by 0.1 and sign-reversed temporal score divided by 6. Positive iff both flag. Fixed scale factors, no fitting.",
        "parity": "First window per method and file via PT, EN and CLI. Compare scores and alerts with structured MCP.",
    }


def read(member, entry):
    raw = payload(member, entry)
    require(hashlib.sha256(raw).hexdigest() == entry["sha256"], "Payload")
    return records(raw)


def checked(out, mode, n):
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and ex["models_loaded"] == ex["generative_calls"] == 0
        and ex["steps"] == ["detect_anomalies"]
        and ex["engine"] == ARMS[mode]
        and out["evidence"],
        "Operation",
    )
    result = out["result"]
    scores = np.asarray(result["scores"])
    require(
        scores.shape == (n,)
        and np.isfinite(scores).all()
        and np.flatnonzero(scores < 0).tolist() == result["anomalies"],
        "Scores",
    )
    return (-scores).tolist()


async def solve(session, member, entry, limit):
    start = time.monotonic()
    matrix = np.asarray([[float(r[0])] for r in read(member, entry)])
    require(len(matrix) == entry["rows"], "Rows")
    values = {m: [] for m in METHODS}
    seconds = {m: [] for m in METHODS}
    audits = {}
    peak = missing = 0
    for i in range(0, len(matrix), 1024):
        window = matrix[i : i + 1024]
        tick = time.monotonic()
        values["robust"].extend(robust(window).tolist())
        seconds["robust"].append(time.monotonic() - tick)
        for mode in ARMS:
            inputs = {"matrix": window.tolist(), "anomaly_mode": mode}
            req = {
                "capabilities": ["detect_anomalies"],
                "inputs": inputs,
                "policy": POLICY,
            }
            plan = await call(session, "preview", {"request": req})
            require(not plan["execution"]["steps"], "Preview")
            tick = time.monotonic()
            out = await call(session, "analyze", {"request": req})
            seconds[mode].append(time.monotonic() - tick)
            if mode == "temporal" and len(window) < 32:
                require(
                    all(
                        x["status"] == "error"
                        and x["error"]["code"] == "invalid_input"
                        and not x["execution"]["steps"]
                        for x in (plan, out)
                    ),
                    "Short block",
                )
                missing += len(window)
                values[mode].extend([0.0] * len(window))
                continue
            require(plan["status"] == "preview", "Plan")
            scores = checked(out, mode, len(window))
            values[mode].extend(scores)
            peak = max(peak, out["execution"]["peak_tree_rss_kib"])
            if i == 0:
                others = [
                    await call(
                        session,
                        "ask",
                        {
                            "inputs": inputs,
                            "policy": POLICY,
                            "instruction": q,
                            "presentation": "diagnostic",
                        },
                    )
                    for q in PROMPTS
                ]
                others.append(await asyncio.to_thread(cli, req))
                audits[mode] = [checked(x, mode, len(window)) == scores for x in others]
        tick = time.monotonic()
        values["agreement"].extend(
            min(x / 0.1, y / 6.0)
            for x, y in zip(
                values["retrospective"][i:], values["temporal"][i:], strict=True
            )
        )
        seconds["agreement"].append(time.monotonic() - tick)
        require(time.monotonic() - start < limit, "Series budget")
    return {
        "values": values,
        "seconds": seconds,
        "missing": missing,
        "parity": audits,
        "peak_kib": peak,
        "elapsed": time.monotonic() - start,
    }


def aggregate(rows):
    result = {}
    for m in METHODS:
        counts = {
            k: sum(r["metrics"][m][k] for r in rows)
            for k in ("events", "detected", "alerts", "matched")
        }
        baseline = [r["metrics"]["retrospective"]["vus_pr"] for r in rows]
        vus = [r["metrics"][m]["vus_pr"] for r in rows]
        result[m] = {
            **counts,
            "macro_vus_pr": sum(vus) / len(rows),
            "improved": sum(x > y for x, y in zip(vus, baseline, strict=True)),
            "worse": sum(x < y for x, y in zip(vus, baseline, strict=True)),
            "seconds": sum(r["seconds"][m] for r in rows),
        }
    return {
        "series": len(rows),
        "observations": sum(r["n"] for r in rows),
        "temporal_missing": sum(r["missing"] for r in rows),
        "methods": result,
    }


def score(folder, files, members, receipt):
    seal = folder / "sealed.json"
    hashes = json.loads(seal.read_text())
    require(files.keys() == hashes.keys() and pin() == receipt, "Seal")
    metric = load_metric()
    results = {}
    for key, entry in files.items():
        path = folder / (entry["local"] + ".json")
        require(hashes[key] == digest(path), "Predictions")
        output = json.loads(path.read_text())
        labels = np.array([int(float(row[-1])) for row in read(members[key], entry)])
        require(set(labels) == {0, 1}, "Labels")
        measures = {}
        for m, series in output.pop("values").items():
            values = np.array(series)
            measures[m] = evaluate(
                labels, values, values > (3 if m == "robust" else 0), metric
            )
        costs = output.pop("seconds")
        total = {k: sum(v) for k, v in costs.items()}
        total["agreement"] += total["retrospective"] + total["temporal"]
        results[key] = {
            **output,
            "source": entry["source"],
            "split": entry["split"],
            "n": len(labels),
            "metrics": measures,
            "seconds": total,
            "windows": len(costs["temporal"]),
            "first_seconds": {k: v[0] for k, v in costs.items()},
        }
    groups = {}
    for source in sorted({r["source"] for r in results.values()}):
        groups[source] = {}
        for split in ("dev", "evaluation"):
            rows = [
                r
                for r in results.values()
                if r["source"] == source and r["split"] == split
            ]
            if rows:
                groups[source][split] = aggregate(rows)
    return {
        "receipt": receipt,
        "sealed": digest(seal),
        "series": results,
        "groups": groups,
    }


async def run():
    with (
        tempfile.TemporaryDirectory() as td,
        patch.dict(os.environ, MODEL_POOL_HOME=td),
    ):
        receipt = pin()
        folder = Path(tempfile.mkdtemp(dir=DATA, prefix="transfer-"))
        (folder / "receipt.json").write_text(json.dumps(receipt))
        files = json.loads(TRANSFER.read_text())["files"]
        members = {m.filename: m for m, _ in ranges()}
        hashes = {}
        async with server() as (session, _):
            require(
                "detect_anomalies"
                in (await call(session, "capabilities", {}))["contracts"],
                "Discovery",
            )
            for key, entry in sorted(
                files.items(), key=lambda x: (x[1]["source"] != "TODS", x[0])
            ):
                row = await solve(session, members[key], entry, receipt["case_seconds"])
                path = folder / (entry["local"] + ".json")
                path.write_text(json.dumps(row, allow_nan=False))
                hashes[key] = digest(path)
        require(receipt == pin(), "Drift")
        (folder / "sealed.json").write_text(json.dumps(hashes, sort_keys=True))
        return score(folder, files, members, receipt)


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), allow_nan=False, indent=2))
