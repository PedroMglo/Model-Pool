"""Reconcile disjoint configurations. Weight configurations equally within domain."""

import json
from pathlib import Path
from statistics import fmean

from check import HERE, LOCK, digest, require, verify

RESULTS = HERE / "results"


def summarize():
    verify()
    files = [
        RESULTS / f"q05-{key}.json"
        for key in ("single", "grouped", "weather", "overlap")
    ]
    groups = {}
    engines = set()
    for path in files[:-1]:
        record = json.loads(path.read_text())
        require(
            record["receipt"]["protocol"] == LOCK
            and not (groups.keys() & record["groups"].keys()),
            "Incompatible strata",
        )
        engines.add(record["receipt"]["engine"])
        groups.update(record["groups"])
    require(len(engines) == 1, "Multiple engines")
    parts = HERE / "gift-partitions.json"
    manifest = json.loads(parts.read_text())["partitions"]
    replica = json.loads(files[-1].read_text())["groups"]
    require(
        not replica.keys() & groups.keys()
        and groups.keys() | replica.keys() == manifest.keys(),
        "Population",
    )
    domains = {}
    for domain in sorted({g["domain"] for g in groups.values()}):
        rows = [g for g in groups.values() if g["domain"] == domain]
        scored = [g for g in rows if g["methods"]]
        counts = {
            key: sum(g[key] for g in rows)
            for key in ("origins", "missing_history", "missing_target", "zero_scale")
        }
        n = (
            counts["origins"]
            - counts["missing_history"]
            - counts["missing_target"]
            - counts["zero_scale"]
        )
        methods = ["rolling", "local", "persistence"]
        for method in methods:
            require(
                sum(
                    r["methods"][method].get("scaled_cases", r["methods"][method]["n"])
                    for r in scored
                )
                == n,
                "Coverage",
            )
        domains[domain] = {
            "configurations": len(rows),
            "scored": len(scored),
            **counts,
            "scaled_origins": n,
            "macro_mase": {
                m: fmean(g["methods"][m]["mase"] for g in scored) for m in methods
            },
        }
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "inputs": {p.name: digest(p) for p in [parts, *files]},
        "engine": next(iter(engines)),
        "replication_origins": sum(manifest[k]["origins"] for k in replica),
        "domains": domains,
    }


if __name__ == "__main__":
    print(json.dumps(summarize(), indent=2, allow_nan=False))
