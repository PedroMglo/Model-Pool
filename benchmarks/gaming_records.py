"""Audit public Gaming aggregates without opening titles or loading any models."""

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Experiment, Scope, seal

PLAN = HERE / "gaming-rank-plan.json"
BUILD = HERE / "gaming-titles-plan.json"
RESULT = RESULTS / "gaming-titles.json"
PIN = "9bf23530a4d0b25a6e2cb5b3eeea85267c68ec7e4eb313c84131392d6e0dc93f"


def audit_pairs(data, pin, *, expected_queries=1595):
    n = data["queries"]
    target, ordinary = pin["primary"], pin["secondary"]
    lexical, left, right = pin["controls"]
    hits, pairs = data["hits"], data["versus"]
    union, both = data["any_single"], data["both_encoders"]
    encoders = hits[left] + hits[right] - both
    counts = [
        *hits.values(),
        union,
        both,
        data["lost_by_team"],
        data["team_only"],
        data["beyond_encoders"],
        data["lost_from_encoders"],
        data["changed_membership"],
    ]
    require(
        n == expected_queries
        and 2 <= data["units"] <= n <= data["positives"]
        and hits.keys() == pin["arms"].keys()
        and pairs.keys() == hits.keys() - {target}
        and all(type(h) is int and 0 <= h <= n for h in counts)
        and both <= min(hits[left], hits[right])
        and max(encoders, hits[lexical]) <= union <= encoders + hits[lexical]
        and data["team_only"] <= min(n - union, hits[target], data["beyond_encoders"])
        and data["lost_from_encoders"] <= min(encoders, data["lost_by_team"])
        and data["lost_by_team"] <= union
        and hits[target] == union - data["lost_by_team"] + data["team_only"]
        and hits[target]
        == encoders - data["lost_from_encoders"] + data["beyond_encoders"]
        and data["signal"] is all(pairs[k]["interval"][0] > 0 for k in pin["controls"])
        and data["reservation_signal"] is (pairs[ordinary]["interval"][0] > 0)
        and data["promotion"] is False,
        "Hit accounting",
    )
    for name, p in pairs.items():
        low, high = p["interval"]
        win, loss = p["improved"], p["worse"]
        require(
            p["n"] == n
            and p["units"] == data["units"]
            and all(type(k) is int and 0 <= k <= n for k in (win, loss, p["unchanged"]))
            and win + loss + p["unchanged"] == n
            and win <= min(hits[target], n - hits[name])
            and loss <= min(hits[name], n - hits[target])
            and win - loss == hits[target] - hits[name]
            and p["delta"] == (win - loss) / n
            and -1 <= low <= high <= 1
            and (name != ordinary or win + loss <= data["changed_membership"])
            and (
                name == ordinary
                or (win >= data["team_only"] and loss <= data["lost_by_team"])
            )
            and (
                name not in (left, right)
                or (
                    win >= data["beyond_encoders"]
                    and loss <= data["lost_from_encoders"]
                )
            ),
            "Paired comparison",
        )


def audit_costs(data, pin, facts):
    stats, fusion = data["stats"], data["fusion"]
    batches = {k: (n + 15) // 16 for k, n in facts["sizes"].items()}
    loads = sum(batches.values()) * len(facts["models"])
    jobs = facts["jobs"]
    workers = loads + 24
    require(
        0 < data["rank_seconds"] <= pin["max_seconds"]
        and 0 < stats["build_seconds"] <= 3600
        and stats["events"]
        == {"started": jobs + workers + 8, "server": jobs, "worker": workers, "cli": 8}
        and stats["first"]["loads"] == jobs
        and stats["steady"]["loads"] == loads - jobs
        and stats["by_model"].keys() == facts["models"].keys()
        and fusion["protocol"] == stats["protocol"]
        and fusion["calls"] == 2 * facts["sizes"]["query"]
        and fusion["controls"] == 12
        and fusion["events"] == {"started": 5, "server": 1, "cli": 4}
        and fusion["times"].keys() == {pin["primary"], pin["secondary"]}
        and all(
            t["loads"] == 0
            and 0 < t["p50"] <= t["p95"] <= t["max"] <= 60
            and t["max"] <= t["seconds"] <= data["rank_seconds"]
            for t in fusion["times"].values()
        ),
        "Build or fusion",
    )
    for name, revision in facts["models"].items():
        model = stats["by_model"][name]
        require("@" + revision + ":" in model["representation"], "Wrong provider")
        for role, n in batches.items():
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


def records():
    pin, facts, data = read(PLAN), read(BUILD), read(RESULT)
    delivery = RESULTS / "delivery-dispatchclock.json"
    require(
        data["plan"] == digest(PLAN) == PIN
        and pin["build"] == digest(BUILD)
        and facts["protocol"] == LOCK
        and facts["delivery"] == digest(delivery)
        and facts["archive"] == read(delivery)["archive"]
        and all(digest(HERE / k) == v for k, v in facts["helpers"].items())
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items()),
        "Gaming provenance",
    )
    audit_pairs(data, pin)
    audit_costs(data, pin, facts)
    yield from retrieval_records(
        pin,
        facts,
        data,
        origin="cqadupstack-gaming",
        plan=PLAN,
        result=RESULT,
        evaluator="benchmarks/gaming_rank.py",
        seconds=4800,
    )


def retrieval_records(pin, facts, data, *, origin, plan, result, evaluator, seconds):
    n = data["queries"]
    for name, hits in sorted(data["hits"].items()):
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=seal([facts["files"], data["qrels"]]),
                partition=facts["partition"],
                origin=origin,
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
                budget=case_budget(facts["policy"], seconds),
            ),
            engine=facts["engine"],
            evaluator=pin["helpers"][evaluator],
            evidence=digest(result),
            preregistration=digest(plan),
            configuration=name,
            configuration_sha256=seal([pin, name]),
            metric="hit_at_8",
            score=hits / n,
            direction="max",
            cases=n,
        )
