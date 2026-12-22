"""Cross-check a development wheel's price ranges against every integer breakpoint."""

import json
import subprocess
import sys

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save

from model_pool_mcp.qualification import read_record

ROOT = HERE.parent / "artifacts/benchmarks"
RESULTS = HERE / "results"
WHEEL = ROOT / "v1/rebuilt-pricerange/model_pool_mcp-0.5.1-py3-none-any.whl"
SHA = "3479bd42788dd20e79c76e060557e49c774d0f32826ae799b968cfacd5e61576"
COHORT = "ab250410d6c177ff024170bd35053af770761ae8468458b98ef421d9a078a7ae"


def load(name):
    return json.loads((RESULTS / name).read_text())


def interval(passed):
    allowed = [i for i, yes in enumerate(passed) if yes]
    if not allowed:
        return None
    require(
        allowed == list(range(allowed[0], allowed[-1] + 1)),
        "Disjoint brute-force interval",
    )
    return {"minimum": allowed[0], "maximum": None if passed[-1] else allowed[-1]}


def check(report, rows, candidate):
    # A nonzero integer difference in errors dominates every difference in
    # withheld counts above the largest possible number of cases.
    bound = 1 + max(r.cases for r in rows)
    costs = list(range(bound + 1))
    by_origin = {}
    for row in rows:
        d = row.decisions
        require(
            d is not None and d.failures == 0 and row.cases == row.scope.eligible,
            "Incomplete decisions",
        )
        group = by_origin.setdefault(row.scope.origin, {})
        require(row.configuration not in group, "Duplicate configuration")
        group[row.configuration] = [
            row.cases - d.accepted + price * (d.accepted - d.correct) for price in costs
        ]
    require(
        report["mode"] == "offline_only"
        and report["candidate"] == candidate
        and set(report["origins"]) == set(by_origin)
        and "choice" not in report
        and "ready_for_review" not in report,
        "Unexpected decision",
    )
    for mode, limit in (("no_worse", 0), ("strictly_better", 1)):
        accepted = [True] * len(costs)
        for origin, arms in by_origin.items():
            detail = report["origins"][origin]
            require(
                set(detail["controls"]) == set(arms) - {candidate}, "Missing comparison"
            )
            passed = [True] * len(costs)
            for name, control in detail["controls"].items():
                flags = [
                    x - y >= limit
                    for x, y in zip(arms[name], arms[candidate], strict=True)
                ]
                require(interval(flags) == control[mode], "Control range")
                passed = [x and y for x, y in zip(flags, passed, strict=True)]
            require(interval(passed) == detail[mode], "Origin range")
            accepted = [x and y for x, y in zip(accepted, passed, strict=True)]
        require(report[mode] == interval(accepted), "Joint range")


def run(paths, candidate):
    cmd = [
        sys.executable,
        "-m",
        "model_pool_mcp.cli",
        "qualification",
        "--error-cost-range",
        candidate,
        *paths,
    ]
    process = subprocess.run(cmd, capture_output=True, check=True, timeout=60)
    reply = json.loads(process.stdout)
    rows = [read_record(path) for path in paths]
    check(reply, rows, candidate)
    return reply


def groups(study):
    def cohort(r):
        return r.configuration_sha256, r.scope.origin, r.engine, r.evaluator, r.metric

    if study == "cascade":
        rows = [
            r
            for r in load("promotion-review.json")["comparisons"]
            if r["cohort"] == COHORT
        ]
        ids = {k for r in rows for pair in r["pairs"] for k in pair}
        require(
            len(rows) == 5
            and len(ids) == 18
            and all(r["candidate"] == "cascade" for r in rows),
            "Changed cohort",
        )
        primary = [ROOT / "experiments" / (k + ".json") for k in sorted(ids)]
        common = {cohort(read_record(path)) for path in primary}
        other = []
        for k in sorted(load("ledger.json")["records"]):
            p = ROOT / "experiments" / (k + ".json")
            r = read_record(p)
            if r.scope.split == "diagnostic" and cohort(r) in common:
                other.append(p)
        require(len(other) == 18, "Missing diagnostic")
        yield "complete", primary
        yield "stress", other
    else:
        folder = ROOT / "v1/linkpolicy/records"
        for track in ("complete", "missing", "decoys"):
            paths = []
            for p in sorted(folder.glob("*.json")):
                r = read_record(p)
                if (
                    r.scope.domain == "conditional-" + track
                    and r.scope.channel == "joint"
                ):
                    paths.append(p)
            require(len(paths) == 24, "Missing link experiments")
            yield track, paths


def main(study):
    verify()
    require(study in ("cascade", "adaptive"), "Study")
    files = check_install(WHEEL, SHA)
    isolation = network()
    views = {name: run(paths, study) for name, paths in groups(study)}
    require(
        network() == isolation and check_install(WHEEL, SHA) == files,
        "Environment changed",
    )
    path = RESULTS / f"price-{study}.json"
    save(
        path,
        {
            "protocol": LOCK,
            "wheel": SHA,
            "installed_files": files,
            "network": isolation,
            "adapter": digest(HERE / "price_windows.py"),
            "selection": COHORT
            if study == "cascade"
            else digest(RESULTS / "link-policy.json"),
            "views": views,
            "promotion": False,
        },
    )
    print(digest(path))
    for k, v in views.items():
        print(k, v["no_worse"], v["strictly_better"])


if __name__ == "__main__":
    main(sys.argv[1])
