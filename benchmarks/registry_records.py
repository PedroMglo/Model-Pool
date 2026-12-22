"""Four paired, language-specific numerical qualification records."""

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "registry-rate-plan.json"
REPORT = RESULTS / "registry-rate.json"
N = 192
ORIGINS = {"pci-ids", "iso-codes"}


def audit(pin, report):
    require(
        pin["protocol"] == LOCK
        and pin["groups_per_source"] == N
        and pin["policy"]["risk"] == "critical"
        and pin["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and report["promotion"] is False
        and 0 < report["wall_seconds"] <= pin["limit_seconds"],
        "Study scope",
    )
    for group in (
        pin["sources"],
        pin["groups"],
        report["evaluation"],
        report["records"],
        report["events"],
    ):
        require(set(group) == ORIGINS, "Source coverage")
    for origin, by_lang in report["evaluation"].items():
        require(
            set(by_lang) == {"pt", "en"} and len(report["records"][origin]) == 64,
            "Language or record coverage",
        )
        require(
            report["events"][origin]
            == {"worker": 2 * N, "server": 1, "started": 2 * N + 1},
            "Unexpected events",
        )
        require(
            sum(cell["seconds"] for cell in by_lang.values()) <= report["wall_seconds"],
            "Clock",
        )
        for cell in by_lang.values():
            counts = cell["status"]
            require(
                set(counts) <= {"correct", "display", "language"}
                and all(type(x) is int and x > 0 for x in counts.values())
                and sum(counts.values())
                == cell["cases"]
                == cell["accepted"]
                == cell["verified"]
                == N
                and cell["precision"] == counts.get("correct", 0) / N
                and cell["coverage"] == 1,
                "Decisions",
            )
            require(
                0
                < cell["p50"]
                <= cell["p95"]
                <= cell["max"]
                <= pin["policy"]["max_seconds"]
                and cell["max"] <= cell["seconds"] <= N * cell["max"]
                and 0 < cell["peak_kib"] <= pin["policy"]["max_mib"] * 1024,
                "Cost",
            )


def records():
    pin, report = read(PLAN), read(REPORT)
    require(
        report["plan"]
        == digest(PLAN)
        == "67a15529c2d11cddcf2f4d34e028e5f0cefaafe8eb51315ac707433c8468893c"
        and digest(REPORT)
        == "b5af2898fc96a92d5b09682d5a31fe13aac65988c015d18ca5d9d30cf48e1a9e"
        and report["scorer"] == digest(HERE / "registry_score.py")
        and pin["wheel"] == read(RESULTS / "delivery-rateproof.json")["archive"]
        and all(digest(HERE / k) == v for k, v in pin["files"].items()),
        "Frozen registry evidence",
    )
    audit(pin, report)
    for origin, by_lang in report["evaluation"].items():
        for lang, t in by_lang.items():
            correct = t["status"].get("correct", 0)
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=pin["sources"][origin],
                    partition=pin["groups"][origin],
                    origin=origin,
                    split="evaluation",
                    capability="estimate_rate",
                    language=lang,
                    domain="catalogue_flags",
                    difficulty="2",
                    risk="critical",
                    hardware=pin["hardware"],
                    channel="ask",
                    universe=N,
                    eligible=N,
                    budget=case_budget(pin["policy"], 20),
                ),
                engine=pin["engine"],
                evaluator=seal(
                    [report["scorer"], pin["files"]["registry_reference.py"]]
                ),
                evidence=digest(REPORT),
                preregistration=digest(PLAN),
                configuration="verified_rate",
                configuration_sha256=seal(
                    [pin["wheel"], pin["policy"], pin["prompts"][lang]]
                ),
                metric="correct_per_case",
                score=correct / N,
                direction="max",
                cases=N,
                decisions=Decisions(
                    accepted=N,
                    correct=correct,
                    verified=N,
                    unambiguous=N,
                    selected_correctly=N,
                    traced=N,
                    failures=0,
                    forbidden_operations=0,
                    deterministic_model_calls=0,
                    exact_generation=0,
                    downloads=0,
                    leaks=0,
                    empty_successes=0,
                    budget_violations=0,
                ),
                resources=Resources(
                    total_ms=t["seconds"] * 1000,
                    p50_ms=t["p50"] * 1000,
                    p95_ms=t["p95"] * 1000,
                    max_rss_kib=t["peak_kib"],
                ),
            )
