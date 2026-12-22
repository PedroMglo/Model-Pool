"""Recompute every preview from preceding observations only, including cold starts."""

import hashlib
import json
import math
import sys
from collections import defaultdict
from statistics import mean, median

from check import HERE, LOCK, digest, require

PLAN = HERE / "session-timing-plan.json"
RAW = HERE / "results/session-observations.json"
REPORT = HERE / "results/session-timing.json"
OLD = HERE / "results/shortlist-observations.json"
SIZES = (4, 8, 16)
ARMS = ("cross", "duo")


def read(path):
    return json.loads(path.read_bytes())


def extract():
    import session_timing as trial

    require(trial.plan() == read(PLAN), "Plan drift")
    work = trial.ROOT / "timed"
    receipt = read(work / "seal")
    return {
        "receipt": receipt,
        "rows": [read(work / f"{i}.json") for i in range(len(receipt["files"]))],
    }


def signature(i):
    app = "gettext-tools" if i < 96 else "gtk40" if i < 120 else "libc"
    j = i // 2
    lang = ("en", "pt")[j % 2]
    return app, lang, SIZES[(j // 2) % 3], ARMS[(i + j // 6 + j) % 2]


def check_estimate(value, history, names, seconds):
    if len(history) < 8:
        require(value is None, "Premature estimate")
        return
    typical = median(history)
    require(
        value
        == {
            "advisory_only": True,
            "providers": names,
            "successful_requests": len(history),
            "median_elapsed_ms": typical,
            "deadline_risk": typical > seconds * 1000,
        },
        "History mismatch",
    )


def audit(data, pin):
    receipt = data["receipt"]
    require(
        pin["protocol"] == LOCK
        and pin["GNU_make"] == digest(OLD)
        and pin["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and all(digest(HERE / k) == v for k, v in pin["files"].items())
        and pin["wheel"]
        == read(HERE / "results/offline-sessiontime.json")["installation"]["candidate"][
            "wheel"
        ]
        and receipt["plan"] == digest(PLAN)
        and receipt["events"] == {"started": 220, "server": 4, "worker": 216}
        and len(receipt["probes"]) == 12
        and len(data["rows"]) == len(receipt["files"]) == 144,
        "Study receipt",
    )
    history = defaultdict(list)
    for i, (r, sha) in enumerate(zip(data["rows"], receipt["files"], strict=True)):
        app, lang, size, arm = signature(i)
        require(
            (r["app"], r["lang"], r["options"], r["arm"]) == (app, lang, size, arm),
            "Rotation",
        )
        key = lang, size, arm
        check_estimate(r["estimate"], history[key], pin["arms"][arm], 60)
        require(
            r["pilot"] == ({"en": 1907, "pt": 1995}[lang] if arm == "cross" else None)
            and type(r["internal_ms"]) is int
            and 0 < r["internal_ms"] <= r["elapsed_ms"] + 1
            and 0 < r["elapsed_ms"] <= 60000
            and 0 < r["peak"] <= 3500 * 1024
            and r["steps"] == (1 if arm == "cross" else 3)
            and len(r["trace"]) == len(r["answer"]) == 64,
            "Cost",
        )
        body = json.dumps(r, sort_keys=True, allow_nan=False, indent=2) + "\n"
        require(hashlib.sha256(body.encode()).hexdigest() == sha, "Timing receipt")
        history[key].append(r["internal_ms"])
    require(
        len(history) == 12 and all(len(v) == 12 for v in history.values()), "Coverage"
    )
    for j, value in enumerate(receipt["probes"]):
        _, lang, size, _ = signature(j)
        arm = ARMS[j % 2]
        check_estimate(value, history[lang, size, arm], pin["arms"][arm], 1)
    return history


def summarize(rows, old):
    local = []
    baseline = []
    pilot = []
    matched = []
    for r in rows:
        t = r["elapsed_ms"]
        local.append(t - r["estimate"]["median_elapsed_ms"])
        baseline.append(t - old[r["lang"], r["arm"]])
        if r["pilot"] is not None:
            pilot.append(t - r["pilot"])
            matched.append(local[-1])
    times = sorted(r["elapsed_ms"] for r in rows)
    return {
        "n": len(rows),
        "session_mae": mean(map(abs, local)),
        "make_mae": mean(map(abs, baseline)),
        "pilot_n": len(pilot),
        "pilot_mae": mean(map(abs, pilot)) if pilot else None,
        "matched_session_mae": mean(map(abs, matched)) if matched else None,
        "improved": sum(abs(x) < abs(y) for x, y in zip(local, baseline, strict=True)),
        "underestimated": sum(x > 0 for x in local),
        "worst_underestimate_ms": max(0, max(local)),
        "p50_ms": median(times),
        "p95_ms": times[math.ceil(0.95 * len(times)) - 1],
        "max_worker_kib": max(r["peak"] for r in rows),
    }


def score(data):
    pin = read(PLAN)
    audit(data, pin)
    old = defaultdict(list)
    for item in read(OLD)["cases"]:
        if item["app"] == "make":
            for arm in ARMS:
                old[item["lang"], arm].append(item["run"]["arms"][arm]["elapsed_ms"])
    require(len(old) == 4 and all(len(v) == 8 for v in old.values()), "Prior estimates")
    typical = {k: median(v) for k, v in old.items()}
    later = data["rows"][96:]
    groups = {}
    for dims in (
        ("app",),
        ("options",),
        ("app", "options"),
        ("arm", "lang"),
        ("arm", "lang", "options"),
    ):
        split = defaultdict(list)
        for r in later:
            split["/".join(str(r[k]) for k in dims)].append(r)
        groups["/".join(dims)] = {k: summarize(v, typical) for k, v in split.items()}
    return {
        "plan": digest(PLAN),
        "observations": hashlib.sha256(
            json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "adapter": digest(HERE / "session_score.py"),
        "evaluation": summarize(later, typical),
        "one_second_warnings": sum(
            v["deadline_risk"] for v in data["receipt"]["probes"]
        ),
        "groups": groups,
        "not_improved": [
            [cell, k]
            for cell in ("app", "options", "app/options")
            for k, v in groups[cell].items()
            if v["session_mae"] >= v["make_mae"]
        ],
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["extract"]:
        result = extract()
        score(result)
    elif sys.argv[1:] == ["score"]:
        result = score(read(RAW))
    else:
        raise SystemExit(2)
    print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
