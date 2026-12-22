"""Development evidence. A forced top label is an evaluator decision."""

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "topic-review-plan.json"
REPORT = RESULTS / "topic-review.json"
SHA = "26d41143968e9dfb8a80df315d10316362e1e55f82fc6f9c82748c6ec25055dc"
METHODS = {
    "direct": "direct",
    "e5": "e5",
    "direct_guard": "direct",
    "e5_guard": "e5",
    "entailment_guard": "entailment",
    "team": "team",
}


def audit(report):
    require(
        set(report["panels"])
        == {
            f"{group}-{lang}" for group in ("daily", "devices") for lang in ("pt", "en")
        }
        and report["promotion"] is False,
        "Panel scope",
    )
    require(
        set(report["blocks"])
        == {
            f"{panel}-{i}.json" for panel in report["panels"] for i in range(0, 48, 12)
        },
        "Missing block",
    )
    for p in report["panels"].values():
        require(
            set(p["methods"]) == set(METHODS)
            and set(p["matched"])
            == {
                f"{k}_{v}"
                for k in ("direct", "e5", "entailment")
                for v in ("score", "gap")
            },
            "Methods",
        )
        for group in ("methods", "matched"):
            for name, m in p[group].items():
                n, k, bad, other = (
                    m[key]
                    for key in (
                        "accepted",
                        "correct",
                        "missing_accepted",
                        "wrong_supported",
                    )
                )
                require(
                    all(type(v) is int and v >= 0 for v in (n, k, bad, other))
                    and n == k + bad + other
                    and bad <= 16
                    and k + other <= 32
                    and m["precision"] == (k / n if n else None)
                    and m["coverage"] == n / 48
                    and m["supported_recall"] == k / 32,
                    "Counts",
                )
                if name in ("direct", "e5"):
                    require(n == 48, "Forced choice")
                if group == "matched":
                    require(
                        n == p["methods"]["team"]["accepted"], "Unequal review volume"
                    )
        for name, calls, steps in (
            ("direct", 48, 48),
            ("e5", 8, 8),
            ("team", 12, 56),
            ("entailment", 4, 192),
        ):
            c = p["costs"][name]
            require(
                c["calls"] == calls
                and c["steps"] == steps
                and 0 < c["peak_kib"] <= 3072 * 1024
                and 0 < c["p50_call"] <= c["p95_call"] <= 60
                and c["p95_call"] <= c["max_block_seconds"] <= 240
                and c["max_block_seconds"]
                <= c["seconds"]
                <= 4 * c["max_block_seconds"],
                "Cost coverage",
            )
        require(
            p["costs"]["team"]["seconds"] > p["costs"]["e5"]["seconds"],
            "Team omitted proposer",
        )


def records():
    pin, report = read(PLAN), read(REPORT)
    require(
        digest(PLAN)
        == report["plan"]
        == "d6fdd338d72d5d91ac3f99848a94d7ceefff576fb80f94e81e9f8c6205140b21"
        and digest(REPORT) == SHA
        and report["scorer"] == digest(HERE / "topic_score.py")
        and pin["protocol"] == LOCK
        and pin["partition"] == "dev"
        and pin["wheel"] == read(RESULTS / "delivery-traceaudit.json")["archive"]
        and all(digest(HERE / k) == v for k, v in pin["files"].items()),
        "Frozen topic evidence",
    )
    audit(report)
    for panel, p in report["panels"].items():
        group, lang = panel.split("-")
        for method, arm in METHODS.items():
            direct = method == "direct"
            m = p["methods"][method]
            c = p["costs"][arm]
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=pin["source"],
                    partition=pin["groups"][group],
                    origin="massive",
                    split="dev",
                    capability="classify",
                    language=lang,
                    domain="topics_" + group,
                    difficulty="2",
                    risk="standard",
                    hardware=None,
                    channel="ask" if direct else "joint",
                    universe=48,
                    eligible=48,
                    budget=case_budget(pin["policy"], 240),
                ),
                engine=pin["engine"],
                evaluator=report["scorer"],
                evidence=SHA,
                preregistration=digest(PLAN),
                configuration="topic_" + method,
                configuration_sha256=seal([report["plan"], method, lang, group]),
                metric="correct_per_case",
                score=m["correct"] / 48,
                direction="max",
                cases=48,
                decisions=Decisions(
                    accepted=m["accepted"],
                    correct=m["correct"],
                    failures=0,
                    unambiguous=48 if direct else None,
                    selected_correctly=48 if direct else None,
                    traced=48 if direct else None,
                    empty_successes=0,
                    budget_violations=0,
                ),
                resources=Resources(
                    total_ms=c["seconds"] * 1000,
                    p50_ms=c["p50_call"] * 1000,
                    p95_ms=c["p95_call"] * 1000,
                    max_rss_kib=c["peak_kib"],
                )
                if direct
                else None,
            )
