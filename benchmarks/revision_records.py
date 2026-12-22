"""Audit revision transfers from public, aggregate receipts only."""

from collections import Counter
from statistics import median

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require
from zone_review import ARMS, POLICY, PROMPTS

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "revision-plan.json"
CONTROL = RESULTS / "revision-check.json"


def audit(group, plan, data, check):
    run = data["run"]
    rows = run["cases"]
    source = plan["sources"][group]
    names = [k for f in source["files"].values() for k in f["parts"]]
    n = len(names)
    verified = check["verified"]
    require(
        data["origin"] == group
        and not data["promotion"]
        and run["plan"] == digest(PLAN)
        and run["wheel"]
        == plan["wheels"]["naturalview"]
        == read(RESULTS / "offline-naturalview.json")["installation"]["candidate"][
            "wheel"
        ]
        and run["engine"] == plan["engine"]
        and run["isolation"]
        == plan["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and run["events"] == ["server", "server", "started", "started"]
        and run["stderr_bytes"] > 0
        and run["preview"] == 4 * n
        and run["cli"] == 4
        and run["denials"] == 9 * n
        and len(rows) == check["cases"] == len(set(names)) == n > 0
        and {r["case"] for r in rows} == set(names) == set(source["cases"])
        and set(data["combined"]) == set(source["files"])
        and all(
            r[k] is True
            for r in data["combined"].values()
            for k in ("forward", "reverse", "literal", "count")
        ),
        "Revision evidence",
    )
    expected = Counter(
        (k, lang) for k in (*PROMPTS, "compare") for lang in ("pt", "en")
    )
    for row in rows:
        jobs = row["jobs"]
        require(
            set(jobs) == set(PROMPTS) | {"ending"}
            and Counter((k, lang) for k, lang, *_ in row["checks"]) == expected
            and all(
                ok and match and len(trace) == 64
                for _, _, ok, match, trace in row["checks"]
            )
            and all(
                set(v["times"]) == set(ARMS)
                and len(v["response"]) == 64
                and type(v["correct"]) is bool
                for v in jobs.values()
            ),
            "Trace or language",
        )
        times = [t for v in jobs.values() for t in v["times"].values()]
        require(
            0 < min(times) <= max(times) < POLICY["max_seconds"]
            and sum(times) <= row["elapsed"] < plan["case_seconds"]
            and 0 < row["peak"] <= 1024 * POLICY["max_mib"],
            "Budget",
        )
    require(
        0 <= verified["no_match"] <= n
        and all(
            verified[j] == sum(r["jobs"][j]["correct"] for r in rows) for j in PROMPTS
        )
        and verified["ending"] == n
        and verified["last_blank"]
        == sum(not r["jobs"]["ending"]["correct"] for r in rows),
        "Independent control",
    )
    return rows


def records():
    require(
        digest(PLAN)
        == "31138c4692b56a2cde6fead5969c356b4c6d5956393666394fc46d19525e4a7d"
        and digest(CONTROL)
        == "b9685de4c7935b3424bc3e5cb13697093b168525f34e811327f2309db0c656e9",
        "Source locks",
    )
    plan, control = read(PLAN), read(CONTROL)
    require(
        control["plan"] == digest(PLAN)
        and control["adapter"] == digest(HERE / "revision_check.py")
        and plan["protocol"] == LOCK
        and plan["policy"] == POLICY
        and plan["prompts"] == PROMPTS
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and set(plan["sources"]) == set(control["groups"]),
        "Provenance",
    )
    for group, source in plan["sources"].items():
        check = control["groups"][group]
        path = RESULTS / f"revision-{group}.json"
        require(check["report"] == digest(path), "Changed report")
        rows = audit(group, plan, read(path), check)
        n = len(rows)
        for job in (*PROMPTS, "ending"):
            diagnostic = job == "ending"
            cap = "compare" if diagnostic else job
            correct = check["verified"][job]
            for arm in ARMS:
                times = sorted(r["jobs"][job]["times"][arm] * 1000 for r in rows)
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=seal(source["files"]),
                        partition=seal([source["cases"], job]),
                        origin=group,
                        split="diagnostic" if diagnostic else "evaluation",
                        capability=cap,
                        language="und" if arm == "analyze" else arm,
                        domain="release_files",
                        difficulty="1",
                        risk="standard",
                        hardware=plan["hardware"],
                        budget=case_budget(POLICY, plan["case_seconds"]),
                        channel="analyze" if arm == "analyze" else "ask",
                        universe=n,
                        eligible=n,
                    ),
                    engine=plan["engine"],
                    evaluator=plan["helpers"]["revision_trial.py"],
                    evidence=seal([digest(CONTROL), digest(path), job, arm]),
                    configuration="native",
                    configuration_sha256=seal(
                        [plan["wheels"], cap, arm, POLICY, plan["prompts"][cap]]
                    ),
                    metric="exact_result",
                    direction="max",
                    score=correct / n,
                    cases=n,
                    decisions=Decisions(
                        accepted=n,
                        correct=correct,
                        failures=0,
                        unambiguous=n,
                        selected_correctly=n,
                        traced=n,
                        forbidden_operations=0,
                        deterministic_model_calls=0,
                        exact_generation=0,
                        downloads=0,
                        leaks=0,
                        empty_successes=0,
                        budget_violations=0,
                    ),
                    resources=Resources(
                        p50_ms=median(times),
                        p95_ms=times[(95 * n - 1) // 100],
                        total_ms=sum(times),
                        max_rss_kib=max(r["peak"] for r in rows),
                    ),
                    preregistration=digest(PLAN),
                )
