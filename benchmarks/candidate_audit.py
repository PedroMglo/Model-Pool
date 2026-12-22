"""Reconcile the archived RC matrix and separate standalone source-tree probes."""

import hashlib
import json
import sys
from pathlib import Path
from zipfile import ZipFile

import mixed_queue
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import seal

RESULTS = HERE / "results"
NETWORK = {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
WHEEL = "3dfd745909be5683ccd018f1c5e93bac8733c10aea8192819324575dfcbba92b"


def read(name):
    return json.loads((RESULTS / name).read_text())


def archive(path):
    package = read("delivery-rows.json")["package"]
    require(digest(path) == WHEEL, "Unexpected RC")
    with ZipFile(path) as z:
        files = {
            k.split("/", 1)[1]: z.read(k)
            for k in z.namelist()
            if k.startswith("model_pool_mcp/")
        }
    require(files["__init__.py"].count(b"0.6.0rc1") == 1, "RC label")
    files["__init__.py"] = files["__init__.py"].replace(b"0.6.0rc1", b"0.5.1")
    require(
        {k: hashlib.sha256(v).hexdigest() for k, v in files.items()} == package,
        "RC package drift",
    )


def matrix():
    full = read("candidate-060rc1.json")
    data = full["installation"]
    baseline = read("stdio-051.json")
    expected = {**baseline, "engine": "0.6.0rc1"}
    # The original wrapper was later moved to candidate_disconnected_trial.py
    # and its import changed. Authenticate the bytes actually run.
    source = (HERE / "candidate_disconnected_trial.py").read_bytes()
    historical = source.replace(
        b"from candidate_offline_trial import add_options, run\nfrom check import HERE, digest, require",
        b"from check import HERE, digest, require\nfrom offline_trial import add_options, run",
    )
    require(
        full["adapter"] == hashlib.sha256(historical).hexdigest()
        and full["probe"] == digest(HERE / "wheel_probe.py")
        and full["before_and_after"] == NETWORK
        and full["different_namespace"]
        and data["protocol"] == LOCK
        and data["adapter"] == digest(HERE / "candidate_offline_trial.py")
        and data["baseline"] == data["rollback"]
        and data["baseline"]["stdio"] == baseline
        and data["candidate"]["stdio"] == expected
        and data["candidate"]["wheel"] == WHEEL
        and data["offline"]
        and data["tests"] == 252
        and data["dependencies"] == 130,
        "Full install",
    )
    previous = read("delivery-rows.json")
    for minor in (11, 12, 13):
        rc = read(f"ci3{minor}-060rc1.json")
        old = f"ci3{minor}-rows.json"
        r = rc["installation"]
        t = rc["suites"]["tests"]
        b = rc["suites"]["benchmarks"]
        require(
            rc["protocol"] == LOCK
            and rc["adapter"] == digest(HERE / "candidate_ci.py")
            and rc["runner"] == digest(HERE / "ci_matrix.py")
            and rc["python"].startswith(f"3.{minor}.")
            and rc["isolation"] == NETWORK
            and rc["reference"] == digest(RESULTS / "stdio-051.json")
            and r["wheel"] == WHEEL
            and r["stdio"] == expected
            and r["probe"] == full["probe"]
            and previous["ci"][old] == digest(RESULTS / old)
            and rc["suites"] == read(old)["suites"]
            and t["tests"] == seal(previous["motor_tests"])
            and t["passed"] == 245
            and t["ran"] == 252
            and len(t["skipped"]) == 7
            and b["passed"] == b["ran"] == 331
            and not b["skipped"],
            "Reduced matrix",
        )


def recovery():
    data = read("provider-recovery-final.json")
    require(
        data["protocol"] == LOCK
        and data["adapter"] == digest(HERE / "provider_recovery.py")
        and data["helpers"] == {"check.py": digest(HERE / "check.py")}
        and data["mcp_transport_version"] == read("stdio-051.json")["protocol"]
        and data["isolation"] == NETWORK,
        "Recovery source",
    )
    models = read("overlap.json")["receipt"]["models"]
    choices = {
        "ordinary": "e5-small",
        "primary-unavailable": "paraphrase-minilm",
        "primary-excluded": "paraphrase-minilm",
        "both-unavailable": "model_unavailable",
        "budget-refusal": "resource_budget",
    }
    groups = set()
    signatures = {}
    for row in data["observations"]:
        key = (row["case"], row["language"])
        require(
            key not in groups
            and key[1] in ("pt", "en")
            and row["plan_status"] == "preview",
            "Recovery cases",
        )
        groups.add(key)
        expected = choices[key[0]]
        if expected in models:
            signature = (row["signature"], row["representation"])
            require(
                row["provider"] == expected
                and row["revision"] == models[expected]
                and row["revision"] in row["representation"]
                and signatures.setdefault(expected, signature) == signature
                and "error" not in row,
                "Representation",
            )
        else:
            require(
                row["error"] == expected
                and not {"provider", "representation", "signature"}.intersection(row),
                "Expected denial",
            )
    require(
        len(groups) == 10 and len({v[0] for v in signatures.values()}) == 2, "Coverage"
    )


def pressure():
    data = read("resident-pressure-measured.json")
    require(
        data["protocol"] == LOCK
        and data["isolation"] == NETWORK
        and data["adapter"] == digest(HERE / "resident_pressure.py")
        and data["traffic"] == digest(HERE / "mixed_queue.py")
        and data["shared_logical_cpus"] == 1
        and data["observed_seconds_per_case"] == 30,
        "Traffic",
    )
    served = []
    for row, active in zip(data["cases"], (False, True, True, False), strict=True):
        load = row["load"]
        require(
            row["resident_load"] is active
            and row["per_consumer"]
            and row["heavy"] == 0
            and row["markers_disclosed"] == 0
            and len(row["connections"]) == 3
            and len(row["consumers"]) == 2
            and row["model"] == read("overlap.json")["receipt"]["models"]["e5-small"]
            and (
                0 < load["cpu_seconds"] <= load["wall_seconds"]
                if active
                else load is None
            ),
            "Load",
        )
        for i, stats in enumerate(row["consumers"]):
            rows = [
                r
                for k, events in enumerate(row["connections"])
                if mixed_queue.OWNERS[k] == i
                for r in events
            ]
            require(
                all(r["ok"] for r in rows)
                and stats == mixed_queue.metrics(rows, 30, 1 if i else 8),
                "Service accounting",
            )
        served.append(sum(c["served"] for c in row["consumers"]))
    return served


if __name__ == "__main__":
    matrix()
    recovery()
    print(pressure())
    for arg in sys.argv[1:]:
        archive(Path(arg))
