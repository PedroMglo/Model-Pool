"""Audit aggregate retrieval results without requiring the private index or ML extras."""

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Experiment, Scope, seal

PLAN = HERE / "math-rank-plan.json"
BUILD = HERE / "math-titles-plan.json"
RESULT = RESULTS / "math-titles.json"


def audit_pairs(data, pin):
    n = data["queries"]
    target = pin["primary"]
    hits = data["hits"]
    pairs = data["versus"]
    singles = pin["controls"][:3]
    ordinary = pin["controls"][-1]
    union = data["any_single"]
    require(
        n == 804
        and 2 <= data["units"] <= n <= data["positives"]
        and set(hits) == set(pin["arms"])
        and all(type(h) is int and 0 <= h <= n for h in hits.values())
        and set(pairs) == set(hits) - {target}
        and max(hits[k] for k in singles)
        <= union
        <= min(n, sum(hits[k] for k in singles))
        and 0 <= data["team_only"] <= min(n - union, hits[target])
        and 0 <= data["lost_by_team"] <= union
        and hits[target] == union - data["lost_by_team"] + data["team_only"]
        and 0 <= data["early_stops"] <= n
        and 0 <= data["changed_membership"] <= n,
        "Hit accounting",
    )
    for k, p in pairs.items():
        limit = {
            ordinary: data["changed_membership"],
            "agreement": data["early_stops"],
        }.get(k, n)
        low, high = p["interval"]
        require(
            p["n"] == n
            and p["units"] == data["units"]
            and p["improved"] + p["worse"] + p["unchanged"] == n
            and 0 <= p["improved"] <= min(hits[target], n - hits[k])
            and 0 <= p["worse"] <= min(hits[k], n - hits[target])
            and p["improved"] + p["worse"] <= limit
            and p["improved"] - p["worse"] == hits[target] - hits[k]
            and p["delta"] == (hits[target] - hits[k]) / n
            and -1 <= low <= high <= 1,
            "Paired comparison",
        )
    cuts = data["ordinary"]
    require(
        data["signal"] is all(pairs[k]["interval"][0] > 0 for k in pin["controls"])
        and data["promotion"] is False
        and cuts["8"]["any_single"] == union
        and set(cuts["8"]["hits"])
        == {k for k in hits if not k.startswith("reserved-") and k != "agreement"}
        and all(
            0 <= cuts["1"]["hits"][k] <= v == hits[k] <= cuts["16"]["hits"][k] <= n
            for k, v in cuts["8"]["hits"].items()
        ),
        "Diagnostic limits",
    )


def records():
    pin, facts, data = read(PLAN), read(BUILD), read(RESULT)
    stats = data["stats"]
    fusion = data["fusion"]
    require(
        data["plan"]
        == digest(PLAN)
        == "a99c26a2cdca29928b3550a3b24d99f6d6c7f4fac9b9cacbf6c0b9f3dd815553"
        and pin["build"] == digest(BUILD)
        and facts["protocol"] == LOCK
        and facts["delivery"] == digest(RESULTS / "delivery-dispatchclock.json")
        and facts["archive"] == read(RESULTS / "delivery-dispatchclock.json")["archive"]
        and all(digest(HERE / k) == v for k, v in facts["helpers"].items())
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items())
        and 0 < data["rank_seconds"] <= pin["max_seconds"]
        and 0 < stats["build_seconds"] <= 3600
        and stats["events"] == {"started": 2231, "server": 7, "worker": 2216, "cli": 8}
        and stats["first"]["loads"] == facts["jobs"]
        and stats["steady"]["loads"] == 2185
        and fusion["protocol"] == stats["protocol"]
        and fusion["calls"] == 1608
        and fusion["controls"] == 12
        and fusion["events"] == {"started": 5, "server": 1, "cli": 4}
        and set(fusion["times"]) == {pin["primary"], pin["controls"][-1]}
        and all(
            t["loads"] == 0 and 0 < t["p50"] <= t["p95"] <= t["max"] <= 60
            for t in fusion["times"].values()
        ),
        "Title retrieval provenance or execution",
    )
    for name, revision in facts["models"].items():
        model = stats["by_model"][name]
        require("@" + revision + ":" in model["representation"], "Wrong provider")
        for role, n in (("passage", 1045), ("query", 51)):
            cost = model[role]
            require(
                cost["loads"] == n
                and cost["all_calls"] == n + 6
                and 0
                < cost["p50"]
                <= cost["p95"]
                <= cost["max"]
                <= facts["policy"]["max_seconds"]
                and cost["max"] <= cost["seconds"] <= cost["all_seconds"]
                and 0 < cost["peak_kib"] <= 1024 * facts["policy"]["max_mib"],
                "Encoder resource limits",
            )
    audit_pairs(data, pin)
    n = data["queries"]
    for name, hits in sorted(data["hits"].items()):
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=seal([facts["files"], data["qrels"]]),
                partition=facts["partition"],
                origin="cqadupstack-mathematica",
                split="diagnostic",
                capability="embed",
                language="en",
                domain="duplicates",
                difficulty="2",
                risk="standard",
                hardware=facts["hardware"],
                channel="reference" if name == "bm25" else "joint",
                universe=n,
                eligible=n,
                budget=case_budget(facts["policy"], 4800),
            ),
            engine=facts["engine"],
            evaluator=pin["helpers"]["benchmarks/math_rank.py"],
            evidence=digest(RESULT),
            preregistration=digest(PLAN),
            configuration=name,
            configuration_sha256=seal([pin, name]),
            metric="hit_at_8",
            score=hits / n,
            direction="max",
            cases=n,
        )
