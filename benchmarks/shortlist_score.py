"""Audit sealed UI lookup ballots and the predeclared transfer on two catalogues."""

import hashlib
import json
import math
import sys
from statistics import mean, median

from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import seal

PLAN = HERE / "shortlist-plan.json"
RAW = HERE / "results/shortlist-observations.json"
REPORT = HERE / "results/shortlist.json"
APPS = ("make", "gparted", "gnome-shell")
LANGS = ("en", "pt")
CHARGES = {
    "e5": ["e5"],
    "mini": ["mini"],
    "duo": ["duo"],
    "cross": ["cross"],
    "encoders": ["duo"],
    "triple": ["duo", "cross"],
    "margin": ["cross"],
    "withhold": [],
}


def read(p):
    return json.loads(p.read_bytes())


def extract():
    import shortlist_trial as trial

    from examples.translation_review import suggest

    require(trial.plan() == read(PLAN), "Plan drift")
    work = trial.ROOT / "predictions"
    receipt = read(work / "seal")
    cases = []
    for i, (app, lang, q, candidates, gold) in enumerate(trial.inventory()[1]):
        row = read(work / f"{i}.json")
        require(row["job"] == seal([app, lang, q, candidates]), "Input drift")
        arms = row["arms"]
        cross = arms["cross"]
        replay = suggest(
            list(arms["duo"]["ranks"].values()),
            lambda cross=cross: (cross["top"], cross["gap"]),
        )
        require(replay == choices(arms, 0)["triple"], "Consumer drift")
        cases.append({"app": app, "lang": lang, "gold": gold, "run": row})
    return {"receipt": receipt, "cases": cases}


def winner(scores):
    ordered = sorted(range(len(scores)), key=scores.__getitem__, reverse=True)
    gap = scores[ordered[0]] - scores[ordered[1]]
    return (ordered[0] if gap > 1e-12 else None), gap


def check_run(pin, index, item, sha):
    run = item["run"]
    body = (json.dumps(run, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()
    require(hashlib.sha256(body).hexdigest() == sha, "Prediction changed")
    gold = item["gold"]
    require(
        item["app"] == APPS[index // 16]
        and item["lang"] == LANGS[index % 2]
        and (
            gold is None if index // 2 % 4 == 0 else type(gold) is int and 0 <= gold < 8
        ),
        "Partition",
    )
    arms = run["arms"]
    require(set(arms) == set(pin["arms"]), "Missing arms")
    for name, models in pin["arms"].items():
        row = arms[name]
        require(
            0 < row["peak"] <= 3500 * 1024
            and 0 < row["elapsed_ms"] <= row["total_ms"] <= 60000
            and row["steps"] == len(models) + (name != "cross")
            and (row["timing"] is None or row["timing"] > 0)
            and all(len(row[key]) == 64 for key in ("answer", "trace")),
            "Resources",
        )
        expected = {
            "cross": {"en": 1907, "pt": 1995},
            "e5": {"en": 1990.5},
            "duo": {"en": 1990.5},
        }
        ms = expected.get(name, {}).get(item["lang"])
        require(
            row["timing"] == ms and row["missing"] == len(models) - int(ms is not None),
            "Preview timing",
        )
        require(
            math.isfinite(row["gap"])
            and row["gap"] >= 0
            and (
                row["top"] is None
                if row["gap"] <= 1e-12
                else type(row["top"]) is int and 0 <= row["top"] < 8
            ),
            "Lead",
        )
        if name != "cross":
            ranks = row["ranks"]
            require(
                set(ranks) == set(models) and all(len(r) == 8 for r in ranks.values()),
                "Votes",
            )
            scores = [
                sum(1 / (60 + e) for e in ballot)
                for ballot in zip(*ranks.values(), strict=True)
            ]
            require(winner(scores) == (row["top"], row["gap"]), "Fusion")
    require(
        arms["duo"]["ranks"] == arms["e5"]["ranks"] | arms["mini"]["ranks"]
        and arms["duo"]["total_ms"] + arms["cross"]["total_ms"] <= 60000,
        "Combined ceiling",
    )


def calibrate(dev):
    require(len(dev) == 16 and all(r["app"] == "make" for r in dev), "Development only")
    return max(
        [0.0]
        + [
            v["gap"]
            for r in dev
            if (v := r["run"]["arms"]["cross"])["top"] is not None
            and v["top"] != r["gold"]
        ]
    )


def choices(arms, threshold):
    top = {k: r["top"] for k, r in arms.items()}
    agreed = top["e5"] if top["e5"] == top["mini"] else None
    cross = arms["cross"]
    vote = agreed if agreed == top["cross"] else None
    return {
        **top,
        "encoders": agreed,
        "triple": vote,
        "margin": top["cross"] if cross["gap"] > threshold else None,
        "withhold": None,
    }


def stats(times):
    return {
        "p50_ms": median(times),
        "p95_ms": sorted(times)[(95 * len(times) - 1) // 100],
        "total_ms": math.fsum(times),
    }


def group(rows, threshold):
    votes = [choices(r["run"]["arms"], threshold) for r in rows]
    outcomes = {}
    methods = {}
    n = len(rows)
    for k, names in CHARGES.items():
        correct = set()
        wrong = set()
        missing = 0
        omitted = 0
        times = []
        peaks = []
        for i, (r, picks) in enumerate(zip(rows, votes, strict=True)):
            answer = picks[k]
            if answer is None:
                omitted += r["gold"] is not None
            elif answer == r["gold"]:
                correct.add(i)
            else:
                wrong.add(i)
                missing += r["gold"] is None
            arms = r["run"]["arms"]
            times.append(sum(arms[m]["total_ms"] for m in names))
            peaks.extend(arms[m]["peak"] for m in names)
        outcomes[k] = (correct, wrong)
        accepted = len(correct) + len(wrong)
        methods[k] = {
            "accepted": accepted,
            "correct": len(correct),
            "wrong": len(wrong),
            "wrong_on_missing": missing,
            "withheld_available": omitted,
            "loss": 10 * len(wrong) + omitted,
            "coverage": accepted / n,
            "precision": len(correct) / accepted if accepted else None,
            "cost": {**stats(times), "max_rss_kib": max(peaks)} if names else None,
        }
    good, bad = outcomes["triple"]
    primary = methods["triple"]
    blockers = [
        k
        for k, v in {
            "precision": (primary["precision"] or 0) < 0.98,
            "coverage": primary["coverage"] < 0.5,
            "missing": primary["wrong_on_missing"] > 0,
            "loss": any(
                m["loss"] <= primary["loss"]
                for name, m in methods.items()
                if name != "triple"
            ),
        }.items()
        if v
    ]
    return {
        "n": n,
        "methods": methods,
        "blockers": blockers,
        "marginal": {
            k: {
                "gained": len(good - right),
                "lost": len(right - good),
                "introduced": len(bad - errors),
                "avoided": len(errors - bad),
                "shared_errors": len(errors & bad),
            }
            for k, (right, errors) in outcomes.items()
            if k != "triple"
        },
        "optional_replay": {
            "skippable_cross_calls": sum(p["encoders"] is None for p in votes),
            "charged_ms_if_stopped": math.fsum(
                r["run"]["arms"]["duo"]["total_ms"]
                + (
                    r["run"]["arms"]["cross"]["total_ms"]
                    if p["encoders"] is not None
                    else 0
                )
                for r, p in zip(rows, votes, strict=True)
            ),
        },
    }


def timing(rows, arm, lang):
    dev = [x["run"]["arms"][arm] for x in rows[:16] if x["lang"] == lang]
    test = [x["run"]["arms"][arm] for x in rows[16:] if x["lang"] == lang]
    estimate = median(r["elapsed_ms"] for r in dev)
    covered = [r for r in test if not r["missing"]]
    return {
        "dev_ms": estimate,
        "n": len(test),
        "complete": len(covered),
        "local_mae_ms": mean(abs(r["elapsed_ms"] - estimate) for r in test),
        "preview_mae_ms": mean(abs(r["elapsed_ms"] - r["timing"]) for r in covered)
        if covered
        else None,
        "observed": stats([r["elapsed_ms"] for r in test]),
    }


def score(data):
    pin = read(PLAN)
    receipt = data["receipt"]
    rows = data["cases"]
    require(
        pin["protocol"] == LOCK
        and receipt["plan"] == digest(PLAN)
        and all(digest(HERE / f) == v for f, v in pin["programs"].items())
        and pin["wheel"] == read(HERE / "results/delivery-costplan.json")["archive"]
        and pin["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and receipt["events"] == {"started": 241, "server": 1, "worker": 240}
        and len(rows)
        == len(set(receipt["files"]))
        == len({r["run"]["job"] for r in rows})
        == 48,
        "Evidence",
    )
    for i, (r, sha) in enumerate(zip(rows, receipt["files"], strict=True)):
        check_run(pin, i, r, sha)
    threshold = calibrate(rows[:16])
    apps = {}
    for app in APPS:
        subset = [r for r in rows if r["app"] == app]
        apps[app] = {
            **group(subset, threshold),
            "directions": {
                lang: group([r for r in subset if r["lang"] == lang], threshold)
                for lang in LANGS
            },
        }
    return {
        "adapter": digest(HERE / "shortlist_score.py"),
        "consumer": digest(HERE.parent / "examples/translation_review.py"),
        "plan": digest(PLAN),
        "observations": seal(data),
        "threshold": threshold,
        "applications": apps,
        "evaluation": group(rows[16:], threshold),
        "passed": all(not apps[a]["blockers"] for a in APPS[1:]),
        "timing": {
            k: {lang: timing(rows, k, lang) for lang in LANGS} for k in pin["arms"]
        },
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["extract"]:
        data = extract()
        score(data)
        print(json.dumps(data, indent=2, sort_keys=True, allow_nan=False))
    elif sys.argv[1:] == ["score"]:
        print(json.dumps(score(read(RAW)), indent=2, sort_keys=True, allow_nan=False))
    else:
        raise SystemExit(2)
