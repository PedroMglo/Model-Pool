"""Cross-check aggregate sparse catalogue measurements without indexing skipped work."""

import json

from check import HERE, LOCK, digest, require
from snips_records import ARMS, counts, transitions

from model_pool_mcp.qualification import Budget, Experiment, Scope, seal

SOURCE = HERE / "results/support-transfer.json"
PLAN = HERE / "support-transfer-plan.json"
DELIVERY = HERE / "results/delivery-pagelimits.json"
REV = "9bac08b980f0f570c4166e2d7243c2971df50d8f"
JOBS, LIMIT = 2, 240
THRESHOLDS = (8, 3)
SETS = {
    "ubuntu": ("AskUbuntuCorpus.json", 50, 109, 5),
    "webapps": ("WebApplicationsCorpus.json", 28, 59, 4),
}


def audit_cost(plan, arm, cost, n, size, skipped):
    encoded = cost["encoded_queries"]
    batches = cost["query_batches"]
    paired = arm in ("adaptive", "pair")
    require(
        0 < cost["wall_seconds"] <= LIMIT
        and type(encoded) is int
        and 0 <= encoded <= n
        and (
            encoded == 0
            if skipped or arm == "bm25"
            else arm == "adaptive" or encoded == n
        )
        and batches == (encoded + 15) // 16
        and cost["fusion_queries"] == (encoded if paired else 0)
        and sum(cost["reasons"].values()) == n
        and all(type(v) is int and v >= 0 for v in cost["reasons"].values()),
        "Cost",
    )
    if skipped:
        require(cost["reasons"] == {"insufficient_support": n}, "Early abstention")
    if encoded == 0:
        require(not cost["events"] and "embedding" not in cost, "Unnecessary work")
        return
    stats = cost["embedding"]
    model = dict(plan["arms"])[arm]
    require(
        0 < stats["build_seconds"] <= cost["wall_seconds"]
        and set(stats["by_model"]) == {model},
        "Build",
    )
    workers = 0
    cli = min(2, encoded) if paired else 0
    for role, expected in (("passage", (size + 15) // 16), ("query", batches)):
        data = stats["by_model"][model][role]
        edges = min(2, expected)
        require(
            data["loads"] == expected
            and data["all_calls"] == expected + 3 * edges
            and 0 < data["p50"] <= data["p95"] <= data["max"] <= 60
            and 0 < data["peak_kib"] <= 3500 * 1024,
            "Embedding",
        )
        workers += data["all_calls"]
        cli += edges
    servers = JOBS + int(paired)
    require(
        cost["events"]
        == {
            "server": servers,
            "worker": workers,
            "cli": cli,
            "started": servers + workers + cli,
        },
        "Observer",
    )


def audit_block(plan, block, site, k):
    _, size, n, m = SETS[site]
    support = block["support"]
    eligible = sorted(key for key, num in support.items() if num >= k)
    require(
        sum(support.values()) == size
        and "None" not in support
        and all(type(v) is int and v > 0 for v in support.values())
        and eligible == block["eligible"]
        and set(block["views"]) == {"all", "disjoint"}
        and set(block["costs"]) == ARMS,
        "Catalogue",
    )
    for arm, cost in block["costs"].items():
        audit_cost(plan, arm, cost, n, size, not eligible)
    for name, view in block["views"].items():
        sizes = view["by_intent"]
        outside = sizes.get("None", 0)
        known = view["cases"] - outside
        require(
            set(sizes) - {"None"} <= set(support)
            and sum(sizes.values()) == view["cases"]
            and all(
                type(v) is int
                and v > 0
                and v <= block["views"]["all"]["by_intent"][label]
                for label, v in sizes.items()
            )
            and 0 < known <= n - m
            and 0 <= outside <= m
            and (name != "all" or (known, outside) == (n - m, m))
            and set(view["quality"]) == ARMS,
            "Cases",
        )
        q = view["quality"]
        for arm, row in q.items():
            counts(row, known, outside)
            require(
                row["correct"] <= sum(sizes.get(label, 0) for label in eligible)
                and (eligible or row["accepted"] == 0),
                "Unattainable proposal",
            )
            if name == "all":
                require(
                    row["accepted"]
                    == block["costs"][arm]["reasons"].get("unanimous", 0),
                    "Votes",
                )
        transitions(view)
        primary = (
            q["pair"]["passes"]
            and (q["e5"]["passes"] or q["mini"]["passes"])
            and all(
                view["paired"]["pair-" + key]["savings"]["interval"][0] > 0
                for key in ("bm25", "e5", "mini")
            )
        )
        secondary = (
            q["adaptive"]["passes"]
            and q["adaptive"]["errors"] <= q["pair"]["errors"]
            and q["adaptive"]["loss"]["10"] <= q["pair"]["loss"]["10"]
        )
        require(
            view["primary"] is primary and view["adaptive_quality"] is secondary,
            "Quality",
        )
    fewer = all(
        block["costs"]["adaptive"][name] < block["costs"]["pair"][name]
        for name in ("query_batches", "encoded_queries")
    )
    require(
        block["primary"] is all(v["primary"] for v in block["views"].values())
        and block["secondary"]
        is (fewer and all(v["adaptive_quality"] for v in block["views"].values())),
        "Decision",
    )


def entries(plan, report):
    blocks = report["results"]
    require(
        plan["protocol"] == LOCK
        and plan["revision"] == REV
        and plan["delivery"] == digest(DELIVERY)
        and plan["votes"] == list(THRESHOLDS)
        and plan["jobs"] == JOBS
        and plan["seconds_per_arm"] == LIMIT
        and plan["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and report["plan"] == digest(PLAN)
        and report["promotion"] is False
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and set(blocks) == {f"{site}-{k}" for site in SETS for k in THRESHOLDS},
        "Receipt",
    )
    for flag in ("primary", "secondary"):
        require(
            report[flag] is all(blocks[f"{site}-3"][flag] for site in SETS), "Overall"
        )
    for site, (filename, _, n, m) in SETS.items():
        require(
            blocks[f"{site}-3"]["support"] == blocks[f"{site}-8"]["support"],
            "Support drift",
        )
        for k in THRESHOLDS:
            name = f"{site}-{k}"
            block = blocks[name]
            audit_block(plan, block, site, k)
            if not block["eligible"]:
                continue
            for arm, row in block["views"]["all"]["quality"].items():
                known = n - m
                for metric, eligible, loss, decisions in (
                    (
                        "loss_per_source_10",
                        known,
                        10 * row["wrong"] + row["withheld_supported"],
                        counts(row, known, m),
                    ),
                    ("unsupported_false_rate", m, row["false_outside"], None),
                ):
                    yield Experiment(
                        scope=Scope(
                            protocol=LOCK,
                            dataset=plan["files"][filename],
                            partition=seal([plan["partitions"][site], metric]),
                            origin="sebis",
                            split="diagnostic",
                            capability="embed",
                            language="en",
                            domain="open-set",
                            difficulty="3",
                            risk="standard",
                            hardware=plan["hardware"],
                            channel="reference" if arm == "bm25" else "joint",
                            universe=n,
                            eligible=eligible,
                            budget=Budget(
                                seconds=60,
                                mib=3500,
                                threads=1,
                                steps=1,
                                case_seconds=LIMIT,
                            ),
                        ),
                        engine=seal([plan["engines"], plan["delivery"]]),
                        evaluator=plan["helpers"]["support_transfer.py"],
                        evidence=digest(SOURCE),
                        preregistration=digest(PLAN),
                        configuration=f"{name}.{arm}",
                        configuration_sha256=seal([plan, arm, k]),
                        metric=metric,
                        score=loss / eligible,
                        direction="min",
                        cases=eligible,
                        decisions=decisions,
                    )


def records():
    yield from entries(json.loads(PLAN.read_bytes()), json.loads(SOURCE.read_bytes()))
