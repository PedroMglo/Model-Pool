"""Reproduce the local CPU and synthetic qualification evidence for issue #18."""

import argparse
from datetime import datetime, timedelta, timezone
from functools import partial
import json
from math import isclose, sqrt
import os
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from threading import Thread
from time import perf_counter, process_time
from urllib.request import build_opener, ProxyHandler
from unittest.mock import patch

import psutil

from model_pool_mcp.catalog import root
from model_pool_mcp.compute.reports import report
from model_pool_mcp.benchmark import benchmark, percentile
from model_pool_mcp.compute.dashboard import make_server
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.placement import Job, Slot, compare
from model_pool_mcp.contracts import Request
from model_pool_mcp.extended import builtins
from model_pool_mcp.service import execute

FIXTURES = {
    "inspect_python": (
        {"code": "def add(a, b):\n    return a + b\n"},
        lambda r: "add" in str(r),
    ),
    "inspect_code": (
        {"code": "SELECT field FROM sample", "code_language": "sql"},
        lambda r: r["tables"] == ["sample"],
    ),
    "solve_linear": (
        {"matrix": [[2, 1], [1, -1]], "values": [7, 2]},
        lambda r: r["solution"] == "{(3, 1)}",
    ),
    "check_constraints": (
        {"matrix": [[1], [-1]], "values": [2, -2]},
        lambda r: r["status"] == "sat" and r["witness"] == [2],
    ),
    "optimize_selection": (
        {"values": [8, 12, 19], "weights": [2, 3, 6], "capacity": 5},
        lambda r: r["status"] == "OPTIMAL" and r["total_value"] == 20,
    ),
    "forecast": (
        {"values": [1, 2, 3, 4, 5], "horizon": 2},
        lambda r: abs(r["forecast"][0] - 6) < 1e-8,
    ),
    "detect_anomalies": (
        {"matrix": [[10], [11], [9], [10], [11], [10], [12], [9], [10], [100]]},
        lambda r: 9 in r["anomalies"],
    ),
}


def study_stats():
    from sklearn.ensemble import IsolationForest

    start = datetime(2026, 12, 1, tzinfo=timezone.utc)
    values = [20 + i * 0.6 + (i % 3 - 1) * 0.1 for i in range(30)]
    train, holdout = values[:24], values[24:]
    predictions = builtins("forecast", {"values": train, "horizon": len(holdout)})[
        "forecast"
    ]
    baseline = median(train)

    def mae(predicted):
        return sum(abs(a - b) for a, b in zip(predicted, holdout, strict=True)) / len(
            holdout
        )

    model = IsolationForest(n_estimators=64, random_state=42, n_jobs=1)
    model.fit([[10 + (i % 7) * 0.2] for i in range(30)])
    holdout_readings = [[10.3], [10.5], [10.9], [50]]
    return {
        "source": "synthetic",
        "train_count": len(train),
        "holdout_count": len(holdout),
        "observed_from": start.isoformat(),
        "holdout_from": (start + timedelta(hours=len(train))).isoformat(),
        "cadence_seconds": 3600,
        "observed": holdout,
        "predicted": predictions,
        "regression_mae": mae(predictions),
        "historical_median_mae": mae([baseline] * len(holdout)),
        "anomaly_holdout_scores": model.decision_function(holdout_readings).tolist(),
        "anomaly_holdout_labels": ["normal", "normal", "normal", "injected"],
        "use": "Research evidence only. Neither estimator participates in hard admission.",
    }


def study_dashboard(ledger, repeat):
    req = Request(capabilities=["inspect_python"], inputs=FIXTURES["inspect_python"][0])
    run = partial(benchmark, req, repeat)
    before = run()
    proc = psutil.Process()
    initial_rss = proc.memory_info().rss
    with make_server(ledger, 0) as server:
        server_thread = Thread(target=server.serve_forever, daemon=True)
        server_thread.start()
        opener = build_opener(ProxyHandler({}))
        url = f"http://127.0.0.1:{server.server_port}/execution"
        try:
            timings = []
            cpu = process_time()
            for _ in range(12):
                start = perf_counter()
                with opener.open(url, timeout=3) as response:
                    response.read()
                timings.append((perf_counter() - start) * 1000)
            request_cpu = process_time() - cpu
            after = run()
            end_rss = proc.memory_info().rss
        finally:
            server.shutdown()
            server_thread.join()
    return {
        "source": "local-loopback",
        "dashboard_off": before["samples"],
        "dashboard_idle": after["samples"],
        "http_wall_ms": timings,
        "http_p50_ms": percentile(timings, 0.5),
        "http_p95_ms": percentile(timings, 0.95),
        "http_parent_cpu_seconds": request_cpu,
        "parent_rss_delta_bytes": end_rss - initial_rss,
    }


def study_shadow(ledger):
    fixtures = {
        "embed": [
            (
                "en",
                {"texts": ["A train departs from Lisbon."], "embedding_role": "query"},
                None,
            ),
            (
                "pt",
                {"texts": ["O comboio parte de Lisboa."], "embedding_role": "passage"},
                None,
            ),
        ],
        "classify": [
            (
                "en",
                {
                    "text": "The goalkeeper stopped the penalty in the football match.",
                    "labels": ["sport", "cooking"],
                },
                "sport",
            ),
            (
                "pt",
                {
                    "text": "O guarda-redes defendeu o penálti no jogo de futebol.",
                    "labels": ["desporto", "culinária"],
                },
                "desporto",
            ),
            (
                "pt",
                {
                    "text": "Misture os ovos com farinha, açúcar e manteiga. Leve o bolo ao forno.",
                    "labels": ["desporto", "culinária"],
                },
                "culinária",
            ),
        ],
        "solve_linear": [
            ("en", FIXTURES["solve_linear"][0], "{(3, 1)}"),
            ("en", {"matrix": [[2]], "values": [1]}, "{(1/2,)}"),
            ("en", {"matrix": [[1], [1]], "values": [1, 2]}, "EmptySet"),
            ("en", {"matrix": [[1, 1]], "values": [2]}, "{(2 - tau0, tau0)}"),
        ],
    }
    evidence = {}
    for capability, cases in fixtures.items():
        evidence[capability] = []
        for language, inputs, expected in cases:
            req = Request(capabilities=[capability], language=language, inputs=inputs)
            with patch.dict(os.environ, {"MODEL_POOL_SHADOW_ROUTING": "0"}):
                baseline = execute(req)
            with patch.dict(os.environ, {"MODEL_POOL_SHADOW_ROUTING": "1"}):
                observed = execute(req)
            data = report(ledger, {"capability": capability, "limit": "2"})
            current, previous = data["receipts"]
            passed = baseline["status"] == observed["status"] == "ok"
            passed = (
                passed
                and bool(current["shadow_decision"])
                and previous["shadow_decision"] is None
                and current["decision"] == previous["decision"]
                and current["target"]["provider_id"]
                == previous["target"]["provider_id"]
                == "local"
            )
            quality = None
            if passed:
                base, actual = baseline["operations"][0], observed["operations"][0]
                before, after = base["result"], actual["result"]
                passed = base["provenance"] == actual["provenance"]
                if capability == "embed":
                    passed = passed and (
                        before["representation_id"] == after["representation_id"]
                        and base["provenance"]["revision"] in after["representation_id"]
                        and before["dimension"] == after["dimension"] == 384
                        and after["pooling"] == "masked_mean_l2"
                        and before["role"] == after["role"]
                        and before["vectors"] == after["vectors"]
                        and all(
                            isclose(sqrt(sum(x * x for x in v)), 1.0, abs_tol=1e-6)
                            for v in after["vectors"]
                        )
                    )
                elif capability == "classify":
                    observed_label = after["labels"][0]["label"]
                    quality = {
                        "expected_label": expected,
                        "baseline_label": before["labels"][0]["label"],
                        "shadow_label": observed_label,
                        "matched_expected": observed_label == expected,
                    }
                    passed = passed and before == after
                else:
                    passed = (
                        passed and before == after and after["solution"] == expected
                    )
            alternatives = (
                current["shadow_decision"]["alternatives"]
                if current["shadow_decision"]
                else []
            )
            evidence[capability].append(
                {
                    "language": language,
                    "passed": passed,
                    "semantic_fixture": quality,
                    "reference_revision": observed["operations"][0]["provenance"][
                        "revision"
                    ]
                    if observed["status"] == "ok"
                    else None,
                    "external_alternatives": {
                        item["target"]["provider_id"]: item["reasons"]
                        for item in alternatives
                        if item["target"]["provider_id"] != "local"
                    },
                }
            )
    return evidence


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument(
        "--shadow",
        action="store_true",
        help="Also test shadow parity with installed weights",
    )
    args = parser.parse_args()
    weights = root() / "models" if args.shadow else None
    if not 1 <= args.repeat <= 30:
        parser.error("--repeat must be between 1 and 30")
    with (
        TemporaryDirectory(prefix="model-pool-compute-study-") as directory,
        patch.dict(
            os.environ,
            {
                "MODEL_POOL_HOME": directory,
                "HF_HUB_OFFLINE": "1",
                "TRANSFORMERS_OFFLINE": "1",
                "CUDA_VISIBLE_DEVICES": "",
            },
        ),
    ):
        local = {}
        ledger = Ledger(Path(directory))
        if weights is not None:
            (Path(directory) / "models").symlink_to(weights, target_is_directory=True)
        for capability, (inputs, check) in FIXTURES.items():
            request = Request(capabilities=[capability], inputs=inputs)
            result = execute(request)
            passed = result["status"] == "ok" and check(
                result["operations"][0]["result"]
            )
            local[capability] = {
                "correctness_fixture_passed": passed,
                **benchmark(request, args.repeat),
            }
        solver = compare(
            [Job("short", 1, 8, 0, {"cpu": 7}), Job("priority", 9, 6, 0, {"cpu": 3})],
            [Slot("cpu", "host", 0, 8, 0)],
            {"host": 8},
        )
        shadow = study_shadow(ledger) if args.shadow else {}
        print(
            json.dumps(
                {
                    "local_cpu": local,
                    "placement": solver,
                    "statistics": study_stats(),
                    "dashboard": study_dashboard(ledger, args.repeat),
                    "shadow": shadow,
                },
                indent=2,
            )
        )
    return (
        0
        if all(
            item["correctness_fixture_passed"] and item["status"] == "ok"
            for item in local.values()
        )
        and all(row["passed"] for rows in shadow.values() for row in rows)
        else 1
    )


if __name__ == "__main__":
    raise SystemExit(main())
