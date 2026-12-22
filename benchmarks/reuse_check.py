"""Verify a regression receipt separately from the last clean installation."""

import argparse
import hashlib
import json
import math
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from delivery import PACKAGE, ROOT, compare, read, tree
from rebuild_wheel import payload

RESULTS = HERE / "results"


def suite_hash(folder):
    files = {f.name: digest(f) for f in (ROOT / folder).glob("test_*.py")}
    return hashlib.sha256(
        json.dumps(files, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def check_interfaces(interfaces):
    expected = {
        "budget": ("error", "step_budget", 1, 0),
        "support": ("abstain", "insufficient_alignment_support", 1, 0),
        "overflow": ("error", "token_limit", 3, 2),
        "mixed": ("partial", "token_limit", 4, 2),
        "recovered": ("ok", None, 3, 2),
    }
    require(set(interfaces["cases"]) == set(expected), "Missing interface controls")
    workers = 0
    for case, (status, code, steps, loads) in expected.items():
        rows = interfaces["cases"][case]
        channels = {"cli", "analyze"}
        if case != "mixed":
            channels.update(("pt", "en"))
        require(
            set(rows) == channels
            and all(
                row == {"status": status, "code": code, "steps": steps, "loads": loads}
                for row in rows.values()
            ),
            "Interface drift",
        )
        workers += len(rows) * loads
    require(
        interfaces["observed"]
        == {"server": 1, "cli": 5, "worker": workers, "started": 6 + workers},
        "Unexpected processes",
    )


def check_revocations(control, candidate, old_wheel, wheel, isolation):
    require(
        old_wheel != wheel
        and control["wheel"] == old_wheel
        and candidate["wheel"] == wheel
        and all(
            control[k] == candidate[k]
            for k in ("helpers", "inputs", "models", "settings", "policy")
        )
        and candidate["network"] == control["network"] == isolation
        and candidate["protocol"] == control["protocol"] == LOCK
        and "grant_watch.py" in candidate["helpers"]
        and all(digest(HERE / k) == v for k, v in candidate["helpers"].items()),
        "Different revocation trials",
    )
    for row, attempts, phase in ((control, 2, "return"), (candidate, 1, "execution")):
        cases = row["revocations"]
        require(
            len(cases) == 4
            and {(r["owner"], r["revoked_index"]) for r in cases}
            == {(0, 0), (0, 1), (1, 0), (1, 1)}
            and all(
                r["workers"] == attempts
                and r["phase"] == phase
                and math.isfinite(r["return_ms"])
                and r["return_ms"] > 0
                for r in cases
            )
            and row["events"]
            == [{"server": 1, "worker": 2 * attempts + 2, "started": 2 * attempts + 3}]
            * 2
            and row["foreign_denied"] == row["revoked_denied"] == 8
            and row["peer_native"] == row["peer_busy"] == 4
            and row["restored"] == ["paraphrase-minilm", "e5-small"]
            and [s["MODEL_POOL_EXCLUDE_MODELS"] for s in row["settings"]]
            == row["restored"][::-1]
            and len({s["MODEL_POOL_CONSUMER"] for s in row["settings"]}) == 2,
            "Grant or worker drift",
        )


def check(wheel=None):
    verify()
    trial = RESULTS / "reuse-grantwatch.json"
    review = RESULTS / "daily-grantwatch.json"
    parity = RESULTS / "grantwatch-parity.json"
    matrix = read(trial)
    daily = read(review)
    interfaces = read(parity)
    check_interfaces(interfaces)
    require(
        matrix["wheel"] == interfaces["wheel"]
        and "alignment_failure.py" in interfaces["helpers"]
        and interfaces["network"] == matrix["isolation"]
        and interfaces["protocol"] == LOCK
        and all(
            digest(HERE / file) == value
            for file, value in interfaces["helpers"].items()
        ),
        "Different audit or engine",
    )
    require(
        [r["split"] for r in daily] == ["dev", "final"]
        and len({r["receipt"]["engine"] for r in daily}) == 1
        and all(
            r["receipt"]["evaluator"] == digest(ROOT / "scripts/daily_audit.py")
            and r["n"] == r["passed"] > 0
            and not r["failed"]
            and r["loads"] == r["generations"] == 0
            for r in daily
        ),
        "Daily audit drift",
    )
    require(
        matrix["protocol"] == LOCK
        and matrix["adapter"] == digest(HERE / "reuse_validation.py")
        and matrix["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
        "Regression adapter or network",
    )
    tests, evaluations = suite_hash("tests"), suite_hash("benchmarks")
    profiles = matrix["profiles"]
    require(set(profiles) == {"full", "ci311", "ci312", "ci313"}, "Incomplete matrix")
    total = profiles["full"]["suites"]["tests"]["ran"]
    for name, p in profiles.items():
        suite = p["suites"]["tests"]
        require(
            total > 0
            and p["wheel"] == matrix["wheel"]
            and suite["tests"] == tests
            and suite["ran"] == total
            and suite["passed"] + len(suite["skipped"]) == total
            and len(suite["skipped"]) == (0 if name == "full" else 7),
            "Engine test drift",
        )
        if name != "full":
            ev = p["suites"]["benchmarks"]
            require(
                p["python"].startswith(f"3.{name[3:]}.")
                and p["adapter"] == digest(HERE / "ci_matrix.py")
                and ev["tests"] == evaluations
                and not ev["skipped"]
                and ev["ran"] == ev["passed"] > 0,
                "Reduced profile",
            )
    package = tree(PACKAGE)
    if wheel:
        require(digest(wheel) == matrix["wheel"], "Wrong wheel")
        contents = {
            k.removeprefix("model_pool_mcp/"): v
            for k, v in payload(wheel).items()
            if k.startswith("model_pool_mcp/")
        }
        require(contents == package, "Source differs from wheel")
    prior = read(RESULTS / "source-alignguard.json")
    require(
        prior["adapter"] == digest(HERE / "archive/reuse_check_alignguard.py.txt")
        and prior["matrix"] == digest(RESULTS / "reuse-alignguard.json")
        and prior["review"] == digest(RESULTS / "daily-alignguard.json")
        and prior["parity"] == digest(RESULTS / "alignguard-parity.json"),
        "Previous regression receipt",
    )
    probes = [RESULTS / f"grantwatch-{name}.json" for name in ("control", "candidate")]
    check_revocations(
        read(probes[0]),
        read(probes[1]),
        prior["wheel"],
        matrix["wheel"],
        matrix["isolation"],
    )
    return {
        "scope": "Development regression with shared dependencies. No fresh installation or rollback qualification.",
        "adapter": digest(Path(__file__)),
        "pyproject": digest(ROOT / "pyproject.toml"),
        "matrix": digest(trial),
        "review": digest(review),
        "parity": digest(parity),
        "revocation": {p.name: digest(p) for p in probes},
        "wheel": matrix["wheel"],
        "previous": prior["wheel"],
        "changes": compare(package, prior["package"]),
        "package": package,
        "tests": tests,
        "benchmarks": evaluations,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    require(not args.create or args.wheel, "Expected tested wheel")
    current = check(args.wheel)
    if args.create:
        print(json.dumps(current, indent=2))
    else:
        require(current == read(RESULTS / "source-grantwatch.json"), "Receipt mismatch")
        print("Regression sources match", current["wheel"])
