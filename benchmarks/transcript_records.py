"""Reconcile aggregate transcript matches without loading text, weights or labels."""

import math
from statistics import median

from additional_records import RESULTS, case_budget, read, trial
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Resources, Scope, seal

PLAN = HERE / "transcript-plan.json"
REPORT = RESULTS / "transcript-review.json"
ORIGINS = {"pt": ("falar", 223, 6), "en": ("ami", 80, 5)}
MIXES = ("full", "partial", "none")
SPARSE = {"lexical", "weak", "strong"}
NEURAL = {"e5", "mini"}


def meets_rule(rows):
    correct, wrong = {}, {}
    for row in rows:
        for key, (t, w, _) in row["counts"].items():
            correct[key] = correct.get(key, 0) + t
            wrong[key] = wrong.get(key, 0) + w
    present = sum(b["present"] for b in rows)
    if not present:
        return wrong["review"] == 0
    t, w = correct["review"], wrong["review"]
    return (
        t >= 49 * w
        and 5 * t >= 4 * present
        and all(
            t - 49 * w > correct[k] - 49 * wrong[k] for k in correct if k != "review"
        )
    )


def verify_cost(method, rows, cost):
    models = (
        set()
        if method in SPARSE
        else {method.split("_")[-1]}
        if method.split("_")[-1] in NEURAL
        else NEURAL
    )
    calls = [b["calls"][k] for b in rows for k in models]
    duration = math.fsum(c["seconds"] for c in calls)
    if method not in NEURAL | {"agreement"}:
        duration += math.fsum(b["native"] for b in rows)
    require(
        math.isclose(cost["seconds"], duration, rel_tol=1e-12)
        and all(cost[k] == sum(c[k] for c in calls) for k in ("steps", "loads")),
        "Transcript cost",
    )


def audit(plan, report):
    require(
        plan["protocol"] == report["protocol"] == LOCK
        and report["plan"] == digest(PLAN)
        and report["scorer"] == digest(HERE / "transcript_score.py")
        and plan["delivery"] == digest(RESULTS / "delivery-grantwatch.json")
        and plan["wheel"] == read(RESULTS / "delivery-grantwatch.json")["archive"]
        and all(digest(HERE / k) == v for k, v in plan["programs"].items())
        and report["mcp_calls"] == {"analyze": 132, "preview": 132}
        and report["count_columns"] == ["correct", "wrong", "unsupported"]
        and set(report["cells"])
        == {f"{lang}-{mix}" for lang in ORIGINS for mix in MIXES},
        "Transcript provenance",
    )
    groups = report["inventory"]["groups"]
    batches = report["batches"]
    require(
        len(groups) == 11
        and set(batches)
        == {
            f"{lang}-{g}-{fold}-{mix}"
            for g, (lang, _, _) in enumerate(groups)
            for fold in (0, 1)
            for mix in MIXES
        },
        "Transcript batches",
    )
    for lang, (_, size, number) in ORIGINS.items():
        subset = [g for g in groups if g[0] == lang]
        require(
            len(subset) == number
            and sum(g[1] for g in subset) + report["inventory"]["missing"].get(lang, 0)
            == size,
            "Transcript inventory",
        )
    for name, b in batches.items():
        lang, group, _, mix = name.split("-")
        source, count, odd = groups[int(group)]
        n, p = b["rows"], b["present"]
        require(
            lang == source
            and odd == count % 2
            and n == count // 2
            and n >= 2
            and p == {"full": n, "partial": n // 2, "none": 0}[mix]
            and set(b["counts"]) == set(plan["arms"])
            and b["native"] > 0
            and set(b["calls"]) == NEURAL,
            "Transcript scope",
        )
        require(
            sum(c["seconds"] for c in b["calls"].values()) + b["native"]
            <= plan["policy"]["max_seconds"]
            and sum(c["steps"] for c in b["calls"].values())
            <= plan["policy"]["max_steps"],
            "Shared comparison budget",
        )
        for record in b["calls"].values():
            require(
                0 < record["peak"] <= plan["policy"]["max_mib"] * 1024
                and record["steps"] == 1 + 2 * math.ceil(n / 16)
                and record["loads"] == 2
                and record["seconds"] > 0
                and len(record["evidence"]) == 64,
                "Unmeasured model",
            )
        for t, w, u in b["counts"].values():
            require(
                all(type(x) is int for x in (t, w, u))
                and 0 <= t <= p
                and 0 <= u <= n - p
                and 0 <= w - u <= p - t,
                "Bad transcript link counts",
            )
    require(
        report["max_worker_kib"]
        == max(c["peak"] for b in batches.values() for c in b["calls"].values()),
        "Transcript peak",
    )
    for cell, details in report["cells"].items():
        rows = partition(batches, cell)
        language, mix = cell.split("-")
        successes = sum(
            meets_rule([batches[f"{lang}-{i}-{fold}-{mix}"] for fold in (0, 1)])
            for i, (lang, _, _) in enumerate(groups)
            if lang == language
        )
        require(successes == details["groups_meeting_rule"], "Transcript groups")
        n = sum(b["rows"] for b in rows)
        p = sum(b["present"] for b in rows)
        arms = details["arms"]
        require(
            set(arms) == set(plan["arms"]) and details["groups"] * 2 == len(rows),
            "Missing method",
        )
        for method, r in arms.items():
            verify_cost(method, rows, details["costs"][method])
            t, w, u = map(sum, zip(*(b["counts"][method] for b in rows), strict=True))
            d = details["review_minus_arm"][method]
            require(
                r
                == {
                    "queries": n,
                    "present": p,
                    "correct": t,
                    "wrong": w,
                    "unsupported": u,
                    "omitted": n - t - w,
                    "precision": t / (t + w) if t + w else None,
                    "coverage": (t + w) / n,
                    "recall": t / p if p else None,
                    "unsupported_rate": u / (n - p) if n > p else None,
                    "utility": t - 49 * w,
                }
                and t + d["recovered"] - d["lost"] == arms["review"]["correct"]
                and w + d["introduced"] - d["prevented"] == arms["review"]["wrong"],
                "Transcript aggregate",
            )
        require(meets_rule(rows) == details["meets_rule"], "Transcript decision")
    require(
        report["all_conditions"]
        == all(row["meets_rule"] for row in report["cells"].values()),
        "Transcript conclusion",
    )


def partition(batches, cell):
    language, mix = cell.split("-")
    return [
        b
        for name, b in batches.items()
        if name.startswith(language + "-") and name.endswith("-" + mix)
    ]


def records():
    require(
        digest(PLAN)
        == "731374ff73174cbef6128261398f18e49da64036e21ea80a437e3c687de54778"
        and digest(REPORT)
        == "834f591ea002b4f72d447f6f8b02262db0ab47688af7d979b3a73cd46a3ae4f9",
        "Transcript receipt changed",
    )
    plan, data = read(PLAN), read(REPORT)
    audit(plan, data)
    receipt = {
        "engine": plan["engine"],
        "lock": LOCK,
        "plan": data["plan"],
        "scorer": data["scorer"],
    }
    for cell, part in data["cells"].items():
        lang, mix = cell.split("-")
        origin, total, _ = ORIGINS[lang]
        batches = partition(data["batches"], cell)
        for method, row in part["arms"].items():
            channel = (
                "reference"
                if method in SPARSE
                else "analyze"
                if method in NEURAL
                else "joint"
            )
            scope = Scope(
                protocol=LOCK,
                dataset=seal(
                    [origin, plan["sources"][lang], plan["sources"][lang + "_index"]]
                ),
                partition=seal([data["plan"], cell, data["inventory"]]),
                origin=origin,
                split="diagnostic",
                capability="align",
                language=lang,
                domain="transcript-" + mix,
                difficulty="3-5",
                risk="standard",
                hardware=None,
                channel=channel,
                budget=case_budget(plan["policy"], plan["combined_seconds"]),
                universe=total,
                eligible=row["queries"],
            )
            resources = None
            if channel == "analyze":
                calls = [b["calls"][method] for b in batches]
                durations = sorted(c["seconds"] * 1000 for c in calls)
                resources = Resources(
                    p50_ms=median(durations),
                    p95_ms=durations[math.ceil(0.95 * len(calls)) - 1],
                    max_rss_kib=max(c["peak"] for c in calls),
                    total_ms=sum(durations),
                )
            yield trial(
                REPORT,
                receipt,
                scope,
                "transcript." + method,
                "utility_per_query",
                row["utility"] / row["queries"],
                resources=resources,
                decisions=Decisions(
                    accepted=row["correct"] + row["wrong"],
                    correct=row["correct"],
                    failures=0,
                ),
            )
