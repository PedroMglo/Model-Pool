"""Aggregate adapters for joint trials and retrospective window scoring."""

import json

from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import (
    Budget,
    Decisions,
    Experiment,
    Resources,
    Scope,
    seal,
)

RESULTS = HERE / "results"


def read(path):
    return json.loads(path.read_text())


def trial(
    path,
    receipt,
    scope,
    name,
    metric,
    score,
    *,
    decisions=None,
    resources=None,
    direction="max",
    cases=None,
):
    require(receipt["lock"] == LOCK, "Protocol mismatch")
    return Experiment(
        scope=scope,
        engine=receipt["engine"],
        evaluator=seal(receipt),
        evidence=digest(path),
        configuration=name,
        configuration_sha256=seal([receipt, name]),
        metric=metric,
        direction=direction,
        score=score,
        cases=scope.eligible if cases is None else cases,
        decisions=decisions,
        resources=resources,
    )


def case_budget(policy, case_seconds):
    return Budget(
        seconds=policy["max_seconds"],
        mib=policy["max_mib"],
        steps=policy["max_steps"],
        threads=policy["max_threads"],
        case_seconds=case_seconds,
    )


def mgab():
    path = RESULTS / "q03-mgab.json"
    data = read(path)
    sources = HERE / "tsb-files.json"
    receipt = data["receipt"]
    require(
        receipt["index"] == digest(sources)
        and data["scorer"] == digest(HERE / "tsb_score.py"),
        "TSB score",
    )
    files = read(sources)["acquired"]["MGAB"]["files"]
    require(set(data["series"]) == set(files), "Series omitted")
    for split, summary in data["summary"].items():
        ids = sorted(k for k, v in files.items() if v["split"] == split)
        for method, row in summary.items():
            direct = method == "isolation_forest"
            scope = Scope(
                protocol=LOCK,
                dataset=digest(sources),
                partition=seal(ids),
                origin="mgab",
                split=split,
                capability="detect_anomalies",
                language="und",
                domain="synthetic",
                difficulty="2-4",
                risk="standard",
                hardware=None,
                channel="analyze" if direct else "reference",
                budget=case_budget(receipt["policy"], receipt["case_seconds"])
                if direct
                else None,
                universe=len(ids),
                eligible=len(ids),
            )
            yield trial(
                path, receipt, scope, method, "macro_vus_pr", row["macro_vus_pr"]
            )


def scifact(verification):
    path = RESULTS / ("r03-claims.json" if verification else "r03-retrieval.json")
    data = read(path)
    inventory = HERE / "scifact-files.json"
    spec = read(inventory)
    config = spec["retrieval"]
    receipt = data["receipt"]
    require(
        receipt["inventory"] == digest(inventory)
        and receipt["engine"] == config["engine"],
        "SciFact revisions",
    )
    require(
        data["scorer"]
        == digest(HERE / ("claim_score.py" if verification else "scifact_score.py")),
        "SciFact scorer",
    )
    # Both tasks share a source. The oracle arm uses a strict subset and must
    # never be paired with the whole-population retrieval or verification arms.
    for name, row in data["summary"].items():
        supplied = name == "supplied"
        eligible = row["eligible"] if verification else data["queries"]
        cohort = "supplied" if supplied else "dev" if verification else "test"
        scope = Scope(
            protocol=LOCK,
            dataset=digest(inventory),
            partition=seal([cohort, eligible]),
            origin="scifact",
            split="dev" if verification else "evaluation",
            capability="verify_claim" if verification else "semantic",
            language="en",
            domain="abstracts",
            difficulty="2-4",
            risk="standard",
            hardware=None,
            channel="analyze"
            if supplied
            else "reference"
            if name == "bm25"
            else "joint",
            budget=case_budget(receipt["policy"], receipt["case_seconds"])
            if verification
            else case_budget(config["policy"], config["case_seconds"])
            if name != "bm25"
            else None,
            universe=300,
            eligible=eligible,
        )
        if verification:
            decisions = Decisions(
                accepted=row["accepted"], correct=row["correct"], failures=row["error"]
            )
            resources = Resources(
                **{
                    key: row[key]
                    for key in ("p50_ms", "p95_ms", "max_rss_kib", "total_ms")
                }
            )
            yield trial(
                path,
                receipt,
                scope,
                name,
                "grounded_precision",
                row["grounded_precision"],
                decisions=decisions,
                resources=resources,
            )
        else:
            yield trial(path, receipt, scope, name, "ndcg_at_10", row["ndcg_at_10"])


def encoders():
    path = RESULTS / "r03-encoders.json"
    data = read(path)
    inventory = HERE / "scifact-files.json"
    pin = data["receipt"]
    require(
        pin["lock"] == LOCK
        and pin["inventory"] == digest(inventory)
        and pin["adapter"] == digest(HERE / "encoder_review.py"),
        "Encoder revisions",
    )
    # Keep both installed-environment fingerprints. The common harness reports
    # paired effects. Automatic qualification cannot treat different stores as identical.
    for name, row in data["train"]["summary"].items():
        scope = Scope(
            protocol=LOCK,
            dataset=digest(inventory),
            partition=seal([pin["query_sha256"], pin["titles_sha256"]]),
            origin="scifact",
            split="dev",
            capability="semantic",
            language="en",
            domain="titles",
            difficulty="2-4",
            risk="standard",
            hardware=None,
            channel="reference" if name == "bm25" else "joint",
            budget=case_budget(pin["policy"], pin["case_seconds"])
            if name != "bm25"
            else None,
            universe=809,
            eligible=data["train"]["queries"],
        )
        receipt = {
            **pin,
            "engine": pin["engines"].get(name, seal([pin["scorer"], "bm25"])),
        }
        yield trial(path, receipt, scope, name, "ndcg_at_10", row["ndcg_at_10"])


def m4(frequency):
    """Keep the M4 origin shared. Strata cannot count as independent sources."""
    path = RESULTS / f"q04-{frequency}.json"
    report = read(path)
    receipt = report["receipt"]
    spec = read(HERE / "m4-files.json")["archives"][frequency]
    require(
        receipt["lock"] == LOCK
        and receipt["inventory"] == digest(HERE / "m4-files.json"),
        "M4 receipt",
    )
    require(
        report["count"] == spec["count"] and not spec["possible_overlap_m3"],
        "M4 population",
    )
    for name, result in report["metrics"].items():
        direct = name in ("adaptive", "rolling", "local")
        n = result.get("cases", spec["count"])
        scope = Scope(
            protocol=LOCK,
            dataset=spec["sha256"],
            partition=seal(
                [frequency, "official", spec["count"], spec["horizon"], receipt["tail"]]
            ),
            origin="M4",
            split="evaluation",
            capability="forecast",
            language="multilingual",
            domain=frequency,
            difficulty="2-3",
            risk="standard",
            hardware=None,
            channel="analyze"
            if direct
            else "reference"
            if name in ("last", "naive2", "naive2_tail")
            else "component",
            budget=case_budget(receipt["policy"], receipt["case_seconds"])
            if direct
            else None,
            universe=spec["count"],
            eligible=n,
        )
        yield Experiment(
            scope=scope,
            engine=receipt["engine"],
            evaluator=seal(receipt),
            evidence=digest(path),
            configuration=name,
            configuration_sha256=seal([receipt, name]),
            metric="OWA",
            direction="min",
            score=result["owa"],
            cases=scope.eligible,
        )


def gift(batch):
    path = RESULTS / f"q05-{batch}.json"
    report = read(path)
    pin = report["receipt"]
    require(
        pin["protocol"] == LOCK
        and pin["parts"] == digest(HERE / "gift-partitions.json")
        and pin["adapter"] == digest(HERE / f"gift_{batch}.py"),
        "GIFT receipt",
    )
    configs = read(HERE / "gift-files.json")["entries"]
    replay = batch == "replication"
    if replay:
        require(
            pin["overlap"] == digest(RESULTS / "q05-overlap.json")
            and pin["recovery"]["adapter"]
            == digest(HERE / "archive/gift_replication_initial.py.txt")
            and pin["restart"]["adapter"]
            == digest(HERE / "archive/gift_replication_resume.py.txt")
            and sorted(report["groups"]) == pin["scope"],
            "Replication scope",
        )
    for key, group in report["groups"].items():
        spec = configs[key]
        if replay:
            require(spec["overlap"] in ("Q01", "Q04"), "Unrelated series")
        else:
            require(not spec["overlap"] and not spec["excluded"], "GIFT sample")
        for name, result in group["methods"].items():
            measured = result.get("scaled_cases", result["n"] - group["zero_scale"])
            if not measured:
                continue
            direct = name in ("rolling", "local", "phase", "phase_peak")
            scope = Scope(
                protocol=LOCK,
                dataset=spec["sha256"],
                partition=seal([key, group["origins"], pin["parts"]]),
                origin=key.split("/")[0],
                split="replay" if replay else "evaluation",
                capability="forecast",
                language="multilingual",
                domain=group["domain"].replace("/", "."),
                difficulty="3-4",
                risk="standard",
                hardware=None,
                channel="analyze"
                if direct
                else "reference"
                if name in ("persistence", "seasonal")
                else "component",
                budget=case_budget(pin["policy"], pin["case_seconds"])
                if direct
                else None,
                universe=group["origins"],
                eligible=result["n"],
            )
            yield Experiment(
                scope=scope,
                engine=pin["engine"],
                evaluator=seal(pin),
                evidence=digest(path),
                configuration=name,
                configuration_sha256=seal([pin, key, name]),
                metric="MASE",
                direction="min",
                score=result["mase"],
                cases=measured,
            )


def crossner():
    path = RESULTS / "r02-crossner.json"
    data = read(path)
    pin = data["receipt"]
    inventory = HERE / "crossner-files.json"
    spec = read(inventory)
    require(
        pin["inventory"] == digest(inventory)
        and spec["adapter"] == digest(HERE / "crossner.py")
        and pin["adapter"] == digest(HERE / "crossner_review.py")
        and pin["transport"] == digest(HERE / "check.py"),
        "CrossNER revisions",
    )
    for name, channel in (
        ("model", "analyze"),
        ("dictionary", "reference"),
        ("joint", "joint"),
    ):
        row = data["metrics"][name]
        require(row["domains"].keys() == spec["data"].keys(), "CrossNER domain")
        for domain, result in row["domains"].items():
            source = spec["data"][domain]
            scope = Scope(
                protocol=LOCK,
                dataset=pin["inventory"],
                partition=seal(source["hashes"]),
                origin="CrossNER",
                split="evaluation",
                capability="extract_entities",
                language="en",
                domain=domain,
                difficulty="1-2",
                risk="standard",
                hardware=None,
                channel=channel,
                budget=case_budget(pin["policy"], pin["case_seconds"])
                if channel == "analyze"
                else None,
                universe=source["test"],
                eligible=source["test"],
            )
            yield trial(path, pin, scope, name, "exact_span_f1", result["f1"])


def validation_entities():
    """One unit is one sentence. Only whole nonempty answers count as exact."""
    plan = HERE / "entity-validation-plan.json"
    pin = read(plan)
    parent = pin["parent"]
    path = RESULTS / "entity-validation.json"
    data = read(path)
    rules = HERE / "entity-gaps-plan.json"
    methods = ("model", "dictionary", "agreement", "joint", "fill", "supported")
    require(
        data["plan"] == digest(plan)
        and data["scorer"] == digest(HERE / "entity_validation_score.py")
        and pin["rules"] == digest(rules)
        and all(digest(HERE.parent / k) == v for k, v in read(rules)["files"].items())
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and parent["lock"] == LOCK
        and parent["transport"] == digest(HERE / "check.py")
        and parent["inventory"] == digest(HERE / "crossner-files.json")
        and pin["split"] == "dev"
        and not data["promotion"]
        and data["domains"].keys() == pin["data"].keys()
        and sum(v["sentences"] for v in pin["data"].values())
        == data["all"]["sentences"]
        == data["unseen"]["sentences"] + data["overlap"]["sentences"],
        "Entity validation receipt",
    )
    for method in methods:
        for field in ("tp", "fp", "fn", "exact", "unique", "delivered"):
            require(
                sum(r[method][field] for r in data["domains"].values())
                == data["unseen"][method][field]
                == data["all"][method][field] - data["overlap"][method][field],
                "Entity validation totals",
            )
    for domain, row in data["domains"].items():
        stats = row["cost"]
        eligible = row["sentences"]
        require(
            0
            < stats["p50"]
            <= stats["p95"]
            <= stats["max"]
            <= pin["policy"]["max_seconds"]
            and 0 < stats["peak_kib"] <= pin["policy"]["max_mib"] * 1024
            and 0 < stats["case_max"] <= pin["case_seconds"]
            and stats["empty"] == 0,
            "Entity validation costs",
        )
        for name in methods:
            answer = row[name]
            tp, fp, fn = (answer[k] for k in ("tp", "fp", "fn"))
            require(
                min(tp, fp, fn) >= 0
                and tp + fn == row["targets"]
                and answer["f1"] == 2 * tp / (2 * tp + fp + fn)
                and 0
                <= answer["unique"]
                <= answer["exact"]
                <= answer["delivered"]
                <= eligible,
                "Entity validation metrics",
            )
            direct = name == "model"
            channel = (
                "analyze"
                if direct
                else ("reference" if name == "dictionary" else "joint")
            )
            scope = Scope(
                protocol=LOCK,
                dataset=digest(plan),
                partition=row["partition"],
                origin="CrossNER",
                split="dev",
                capability="extract_entities",
                language="en",
                domain=domain,
                difficulty="1-2",
                risk="standard",
                hardware=pin["hardware"],
                channel=channel,
                universe=pin["data"][domain]["sentences"],
                eligible=eligible,
                budget=case_budget(pin["policy"], pin["case_seconds"]),
            )
            yield Experiment(
                scope=scope,
                engine=parent["engine"],
                evaluator=data["scorer"],
                evidence=digest(path),
                preregistration=digest(plan),
                configuration=name,
                configuration_sha256=seal([pin, name]),
                metric="exact_span_f1",
                score=answer["f1"],
                direction="max",
                cases=eligible,
                decisions=Decisions(
                    accepted=answer["delivered"],
                    correct=answer["exact"],
                    failures=0,
                    unambiguous=eligible,
                    selected_correctly=eligible,
                    traced=eligible,
                    downloads=0,
                    exact_generation=0,
                    deterministic_model_calls=0,
                    empty_successes=0,
                    budget_violations=0,
                    leaks=0,
                )
                if direct
                else None,
                resources=Resources(
                    p50_ms=1000 * stats["p50"],
                    p95_ms=1000 * stats["p95"],
                    max_rss_kib=stats["peak_kib"],
                    total_ms=1000 * stats["analyze_seconds"],
                )
                if direct
                else None,
            )


def passage_routes():
    """Only direct calls have latency. The other rankings reuse the recorded votes."""
    plan = HERE / "passage-plan.json"
    pin = read(plan)
    path = RESULTS / "passage.json"
    data = read(path)
    require(
        pin["protocol"] == LOCK
        and data["plan"] == digest(plan)
        and data["scorer"] == digest(HERE / "passage_score.py")
        and data["paired"] == digest(HERE / "paired.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and set(data["results"]) == {"por", "eng"}
        and not data["promotion"],
        "Passage receipt",
    )
    for lang, group in data["results"].items():
        n = group["n"]
        methods = group["methods"]
        require(
            n == pin["pairs"] == sum(x["n"] for x in group["routes"].values())
            and 0 < group["case_max"] <= pin["case_seconds"]
            and set(methods) == set(pin["arms"]) | set(data["replays"])
            and methods["adaptive"]["cost"]["loads"]
            == n + group["routes"]["escalated"]["n"],
            "Passage controls",
        )
        for name, row in methods.items():
            direct = name in pin["arms"]
            cost = row.get("cost")
            require(
                0 <= row["hits"] <= row["unique"] <= n
                and row["unique"] + row["ties"] + row["empty"] == n
                and row["hits"]
                == sum(r["hits"][name] for r in group["routes"].values())
                and row["recall_at_one"] == row["hits"] / n
                and row["coverage"] == row["unique"] / n
                and bool(cost) == direct,
                "Passage outcomes",
            )
            if direct:
                require(
                    0
                    < cost["p50"]
                    <= cost["p95"]
                    <= cost["max"]
                    <= pin["policy"]["max_seconds"]
                    and cost["peak_kib"] <= pin["policy"]["max_mib"] * 1024
                    and cost["steps"] == n + cost["loads"]
                    and (name != "native" or cost["loads"] == 0),
                    "Passage resources",
                )
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=digest(plan),
                    partition=group["partition"],
                    origin="belebele",
                    split="diagnostic",
                    capability="rerank",
                    language={"por": "pt", "eng": "en"}[lang],
                    domain="passage",
                    difficulty="2",
                    risk="standard",
                    hardware=pin["hardware"],
                    channel="analyze" if direct else "component",
                    universe=488,
                    eligible=n,
                    budget=case_budget(pin["policy"], pin["case_seconds"]),
                ),
                engine=pin["engine"],
                evaluator=data["scorer"],
                evidence=digest(path),
                preregistration=digest(plan),
                configuration=name,
                configuration_sha256=seal([pin, name]),
                metric="unique_top_one",
                score=row["recall_at_one"],
                direction="max",
                cases=n,
                decisions=Decisions(
                    accepted=row["unique"],
                    correct=row["hits"],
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
                )
                if direct
                else None,
                resources=Resources(
                    p50_ms=1000 * cost["p50"],
                    p95_ms=1000 * cost["p95"],
                    max_rss_kib=cost["peak_kib"],
                    total_ms=1000 * cost["seconds"],
                )
                if cost and cost["peak_kib"]
                else None,
            )


def passage_confirmation():
    """One direct adaptive call, six consumer alternatives sharing those votes."""
    plan = HERE / "peer-passages-plan.json"
    pin = read(plan)
    path = RESULTS / "peer-passages.json"
    data = read(path)
    parent = HERE / "passage-plan.json"
    require(
        pin["parent"] == digest(parent)
        and pin["diagnostic"] == digest(RESULTS / "passage.json")
        and read(parent)["protocol"] == LOCK
        and all(
            read(parent)[k] == pin[k]
            for k in ("engine", "policy", "case_seconds", "hardware", "network")
        )
        and all(digest(HERE.parent / k) == v for k, v in pin["files"].items())
        and data["plan"] == digest(plan)
        and data["scorer"] == digest(HERE / "peer_passages_score.py")
        and set(data["results"]) == {"por", "eng"}
        and not data["promotion"],
        "Passage confirmation receipt",
    )
    for lang, group in data["results"].items():
        n = group["n"]
        cost = group["cost"]
        require(
            n == pin["pairs"] == sum(g["n"] for g in group["routes"].values())
            and cost["loads"] == n + group["routes"]["escalated"]["n"]
            and 0 < cost["case_max"] <= pin["case_seconds"]
            and 0
            < cost["p50"]
            <= cost["p95"]
            <= cost["max"]
            <= pin["policy"]["max_seconds"]
            and 0 < cost["peak_kib"] <= pin["policy"]["max_mib"] * 1024,
            "Passage confirmation coverage",
        )
        for name, row in group["methods"].items():
            direct = name == "unique"
            require(
                row["correct"] + row["wrong"] + row["withheld"] == n
                and all(
                    row[k]
                    == sum(
                        x["methods"][name][k]
                        for x in group["routes"].values()
                        if x["n"]
                    )
                    for k in ("correct", "wrong", "withheld")
                )
                and row["cost"]
                == {str(w): w * row["wrong"] + row["withheld"] for w in (1, 10, 50)},
                "Passage confirmation costs",
            )
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=digest(plan),
                    partition=group["partition"],
                    origin="belebele",
                    split="diagnostic",
                    capability="rerank",
                    language={"por": "pt", "eng": "en"}[lang],
                    domain="passage",
                    difficulty="2",
                    risk="standard",
                    hardware=pin["hardware"],
                    channel="analyze" if direct else "joint",
                    universe=488,
                    eligible=n,
                    budget=case_budget(pin["policy"], pin["case_seconds"]),
                ),
                engine=pin["engine"],
                evaluator=data["scorer"],
                evidence=digest(path),
                preregistration=digest(plan),
                configuration="adaptive" if direct else name,
                configuration_sha256=seal([pin, name]),
                metric="loss_per_source_10",
                score=row["cost"]["10"] / n,
                direction="min",
                cases=n,
                decisions=Decisions(
                    accepted=n - row["withheld"],
                    correct=row["correct"],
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
                )
                if direct
                else None,
                resources=Resources(
                    p50_ms=1000 * cost["p50"],
                    p95_ms=1000 * cost["p95"],
                    max_rss_kib=cost["peak_kib"],
                    total_ms=1000 * cost["seconds"],
                )
                if direct
                else None,
            )


def faquad_retrieval():
    """All end-to-end decisions depend on the external candidate filter."""
    plan = HERE / "faquad-plan.json"
    pin = read(plan)
    path = RESULTS / "faquad.json"
    data = read(path)
    n = pin["n"]
    groups = data["groups"]
    methods = data["all"]["methods"]
    require(
        pin["protocol"] == LOCK
        and pin["previous"] == digest(RESULTS / "peer-passages.json")
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items())
        and data["plan"] == digest(plan)
        and data["scorer"] == digest(HERE / "faquad_score.py")
        and not data["promotion"]
        and data["parity"] == dict.fromkeys(("pt", "en", "cli"), n)
        and data["all"]["n"] == n == 63
        and 0 < data["case_max"] <= pin["case_seconds"]
        and set(methods)
        == {
            *pin["arms"],
            *pin["models"],
            "semantic_pair",
            "full",
            "supported",
            "unanimous",
            "preferred_lexical",
            "preferred_supported",
            "withhold",
        },
        "FaQuAD receipt",
    )
    for pair in (("present", "absent"), ("consensus", "escalated")):
        require(sum(groups[k]["n"] for k in pair) == n, "FaQuAD coverage")
        for name, row in methods.items():
            require(
                row["correct"] + row["wrong"] + row["withheld"] == n
                and all(
                    row[field]
                    == sum(
                        groups[k]["methods"][name][field]
                        for k in pair
                        if groups[k]["n"]
                    )
                    for field in ("correct", "wrong", "withheld")
                )
                and row["cost"]
                == {str(w): w * row["wrong"] + row["withheld"] for w in (1, 10, 50)}
                and (
                    not groups["absent"]["n"]
                    or groups["absent"]["methods"][name]["correct"] == 0
                ),
                "FaQuAD decisions",
            )
    for name, row in methods.items():
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=digest(plan),
                partition=pin["partition"],
                origin="faquad",
                split="diagnostic",
                capability="rerank",
                language="pt-BR",
                domain="passage",
                difficulty="2",
                risk="standard",
                hardware=pin["hardware"],
                channel="joint",
                universe=n,
                eligible=n,
                budget=case_budget(pin["policy"], pin["case_seconds"]),
            ),
            engine=pin["engine"],
            evaluator=data["scorer"],
            evidence=digest(path),
            preregistration=digest(plan),
            configuration=name,
            configuration_sha256=seal([pin, name]),
            metric="loss_per_source_10",
            score=row["cost"]["10"] / n,
            direction="min",
            cases=n,
            decisions=Decisions(
                accepted=n - row["withheld"], correct=row["correct"], failures=0
            ),
        )


def support_retrieval():
    """Corroboration on a shared external shortlist, including retrieval misses."""
    plan = HERE / "support-plan.json"
    pin = read(plan)
    path = RESULTS / "support.json"
    data = read(path)
    n = pin["n"]
    groups = data["subsets"]
    methods = data["all"]["methods"]
    costs = data["costs"]
    reasons = data["reasons"]
    bounded = methods["bounded"]
    ordinary = methods["preferred_supported"]
    require(
        pin["protocol"] == LOCK
        and pin["previous"] == digest(HERE / "squad-context-plan.json")
        and all(
            digest(RESULTS / f"{k}.json") == v for k, v in pin["development"].items()
        )
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items())
        and data["plan"] == digest(plan)
        and data["scorer"] == digest(HERE / "support_score.py")
        and data["cost_helper"] == digest(HERE / "faquad_score.py")
        and not data["promotion"]
        and pin["limit"] == 2
        and data["all"]["n"] == n == 48
        and 0 < data["case_max"] <= pin["case_seconds"]
        and set(methods)
        == {
            "unique",
            "supported",
            "unanimous",
            "preferred",
            "preferred_lexical",
            "preferred_supported",
            "withhold",
            "bm25",
            "bounded",
        },
        "Support receipt",
    )
    loads = costs["analyze"]["loads"]
    require(
        sum(reasons.values()) == n
        and reasons["bm25"] + reasons["paraphrase-minilm"] == n - bounded["withheld"]
        and groups["reviewed"]["n"]
        == reasons["paraphrase-minilm"] + reasons["unconfirmed"]
        and loads == n + groups["reviewed"]["n"]
        and costs["adaptive"]["loads"] - loads == groups["saved"]["n"]
        and all(costs[k]["loads"] == loads for k in ("pt", "en", "cli"))
        and data["checks"]
        == {
            "precision": bounded["precision"] >= 0.98,
            "lower_loss": bounded["cost"]["10"] < ordinary["cost"]["10"],
            "fewer_loads": loads < costs["adaptive"]["loads"],
        },
        "Support calls",
    )
    require(groups["present"]["n"] + groups["absent"]["n"] == n, "Support coverage")
    for row_name, row in methods.items():
        accepted = n - row["withheld"]
        require(
            row["correct"] + row["wrong"] == accepted
            and row["precision"] == (row["correct"] / accepted if accepted else None)
            and all(
                row[field]
                == sum(
                    groups[k]["methods"][row_name][field] for k in ("present", "absent")
                )
                for field in ("correct", "wrong", "withheld")
            )
            and row["cost"]
            == {str(w): w * row["wrong"] + row["withheld"] for w in (1, 10, 50)}
            and groups["absent"]["methods"][row_name]["correct"] == 0,
            "Support decisions",
        )
    yield from _squad_records(plan, pin, path, data)


def global_retrieval():
    """Global confirmations and shortlist-level votes share observed model calls."""
    plan = HERE / "global-plan.json"
    pin = read(plan)
    path = RESULTS / "global.json"
    data = read(path)
    history = read(RESULTS / "question-history.json")
    n = pin["n"]
    methods = data["all"]["methods"]
    expected = {
        "unique",
        "supported",
        "unanimous",
        "preferred",
        "preferred_lexical",
        "preferred_supported",
        "withhold",
        "index",
        "confirmed",
        "both",
    }
    require(
        pin["protocol"] == history["protocol"] == LOCK
        and pin["previous"] == digest(HERE / "support-plan.json")
        and pin["index"] == digest(HERE / "index-plan.json")
        and all(
            digest(RESULTS / f"{k}.json") == v for k, v in pin["development"].items()
        )
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items())
        and all(digest(HERE / k) == v for k, v in history["files"].items())
        and data["plan"] == digest(plan)
        and data["scorer"] == digest(HERE / "global_score.py")
        and data["history"] == digest(RESULTS / "question-history.json")
        and data["fresh"]["n"] == history["history"]["global"]["fresh"] == 95
        and not data["promotion"]
        and not history["promotion"]
        and pin["arms"] == ["words", "expanded"]
        and data["all"]["n"] == data["retrieval"]["n"] == n == 96
        and 0 < data["case_max"] <= pin["case_seconds"]
        and set(methods) == {f"{arm}.{k}" for arm in pin["arms"] for k in expected},
        "Global receipt",
    )
    for part in ("all", "fresh"):
        sample = data[part]
        control = sample["methods"]["words.preferred_lexical"]
        proposed = sample["methods"]["expanded.confirmed"]
        require(
            sample["gain"]["delta"]
            == (control["cost"]["10"] - proposed["cost"]["10"]) / sample["n"],
            "Savings direction",
        )
    for arm in pin["arms"]:
        groups = data["groups"][arm]
        costs = data["costs"][arm]
        require(
            groups["present"]["n"] + groups["absent"]["n"] == n
            and n <= costs["loads"] <= 2 * n
            and 0 < costs["peak_kib"] <= pin["policy"]["max_mib"] * 1024
            and 0 < costs["max"] <= pin["policy"]["max_seconds"],
            "Global costs",
        )
        for name in expected:
            row = methods[f"{arm}.{name}"]
            accepted = n - row["withheld"]
            require(
                row["correct"] + row["wrong"] == accepted
                and row["precision"]
                == (row["correct"] / accepted if accepted else None)
                and row["coverage"] == accepted / n
                and row["cost"]
                == {str(w): w * row["wrong"] + row["withheld"] for w in (1, 10, 50)}
                and all(
                    row[field]
                    == sum(g["methods"][name][field] for g in groups.values() if g["n"])
                    for field in ("correct", "wrong", "withheld")
                )
                and (
                    not groups["absent"]["n"]
                    or groups["absent"]["methods"][name]["correct"] == 0
                ),
                "Global decisions",
            )
    yield from _squad_records(plan, pin, path, data)


def science_retrieval():
    """Only labelled SciQ cases have exact source outcomes. Keep costs for all separately."""
    plan = HERE / "sciq-plan.json"
    pin = read(plan)
    path = RESULTS / "sciq.json"
    data = read(path)
    n = pin["n"]
    total = pin["known"]
    methods = data["known"]["methods"]
    groups = data["groups"]
    costs = data["costs"]
    require(
        pin["protocol"] == LOCK
        and pin["previous"] == digest(HERE / "global-plan.json")
        and pin["development"] == digest(RESULTS / "global.json")
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items())
        and data["plan"] == digest(plan)
        and not data["promotion"]
        and 0 < data["case_max"] + data["preparation"] <= pin["case_seconds"]
        and data["known"]["n"] == total == 887
        and n == 1000
        and set(methods)
        == set(data["bounds"])
        == {
            *pin["arms"],
            *pin["models"],
            "semantic_pair",
            "full",
            "unique",
            "supported",
            "unanimous",
            "preferred",
            "preferred_lexical",
            "preferred_supported",
            "withhold",
            "index",
            "confirmed",
            "local",
            "reviewer_confirmed",
        }
        and methods["local"] == methods["preferred_lexical"]
        and methods["unique"] == methods["adaptive"]
        and methods["preferred"] == methods["e5-small"]
        and set(costs) == {*pin["arms"], "pt", "en", "cli"},
        "Science receipt",
    )
    adaptive = costs["adaptive"]["all"]["loads"]
    require(n <= adaptive <= 2 * n, "Science adaptive calls")
    for arm, streams in costs.items():
        row = streams["all"]
        expected = {"primary": n, "secondary": n, "native": 0}.get(arm, adaptive)
        require(
            row["loads"]
            == expected
            == streams["first"]["loads"] + streams["later"]["loads"]
            and 0
            < row["p50"]
            <= row["p95"]
            <= row["max"]
            <= pin["policy"]["max_seconds"]
            and 0 <= row["peak_kib"] <= 1024 * pin["policy"]["max_mib"],
            "Science resources",
        )
    for pair in (("absent", "present"), ("consensus", "escalated")):
        require(sum(groups[k]["n"] for k in pair) == total, "Science groups")
        for name, row in methods.items():
            require(
                all(
                    row[field]
                    == sum(
                        groups[k]["methods"][name][field]
                        for k in pair
                        if groups[k]["n"]
                    )
                    for field in ("correct", "wrong", "withheld")
                )
                and (
                    not groups["absent"]["n"]
                    or groups["absent"]["methods"][name]["correct"] == 0
                ),
                "Science stratum",
            )
    for name, row in methods.items():
        limits = data["bounds"][name]
        accepted = row["correct"] + row["wrong"]
        answered = accepted + limits["unknown"]
        require(
            row["withheld"] == total - accepted
            and row["coverage"] == accepted / total
            and row["precision"] == (row["correct"] / accepted if accepted else None)
            and row["cost"]
            == {str(w): w * row["wrong"] + row["withheld"] for w in (1, 10, 50)}
            and limits["confirmed"] == row["correct"]
            and limits["negative"] == row["wrong"]
            and 0 <= limits["unknown"] <= n - total
            and limits["withheld"] == n - answered
            and limits["coverage"] == answered / n
            and limits["precision"]
            == (
                [
                    row["correct"] / answered,
                    (row["correct"] + limits["unknown"]) / answered,
                ]
                if answered
                else None
            ),
            "Science source coverage",
        )
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=pin["sha256"],
                partition=pin["partition"],
                origin="sciq",
                split="diagnostic",
                capability="rerank",
                language="en",
                domain="passage",
                difficulty="2",
                risk="standard",
                hardware=pin["hardware"],
                channel="joint",
                universe=n,
                eligible=total,
                budget=case_budget(pin["policy"], pin["case_seconds"]),
            ),
            engine=pin["engine"],
            evaluator=pin["helpers"]["benchmarks/sciq_score.py"],
            evidence=digest(path),
            preregistration=digest(plan),
            configuration=name,
            configuration_sha256=seal([pin, name]),
            metric="loss_per_source_10",
            score=row["cost"]["10"] / total,
            direction="min",
            cases=total,
            decisions=Decisions(accepted=accepted, correct=row["correct"], failures=0),
        )


def _squad_records(plan, pin, path, data):
    n = pin["n"]
    methods = data["all"]["methods"]
    for name, row in methods.items():
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=digest(plan),
                partition=pin["partition"],
                origin="squad",
                split="diagnostic",
                capability="rerank",
                language="en",
                domain="passage",
                difficulty="2",
                risk="standard",
                hardware=pin["hardware"],
                channel="joint",
                universe=n,
                eligible=n,
                budget=case_budget(pin["policy"], pin["case_seconds"]),
            ),
            engine=pin["engine"],
            evaluator=data["scorer"],
            evidence=digest(path),
            preregistration=digest(plan),
            configuration=name,
            configuration_sha256=seal([pin, name]),
            metric="loss_per_source_10",
            score=row["cost"]["10"] / n,
            direction="min",
            cases=n,
            decisions=Decisions(
                accepted=n - row["withheld"], correct=row["correct"], failures=0
            ),
        )


def title_retrieval():
    """Track only the conservative loss bound. Unknown labels stay unresolved."""
    plan = HERE / "title-retrieval-plan.json"
    pin = read(plan)
    path = RESULTS / "title-retrieval.json"
    report = read(path)
    require(
        pin["protocol"] == LOCK
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items())
        and report["plan"] == digest(plan)
        and report["scorer"] == digest(HERE / "title_retrieval_score.py")
        and report["cost_helper"] == digest(HERE / "faquad_score.py")
        and set(report["splits"]) == {"dev", "evaluation"}
        and pin["n"] == pin["observed"]["queries"] == 80
        and not report["promotion"],
        "Title retrieval receipt",
    )
    for split, group in report["splits"].items():
        n = group["n"]
        require(
            n == (16 if split == "dev" else 64)
            and 0
            <= group["with_confirmed_in_pool"]
            <= group["with_confirmed_link"]
            <= n
            and group["engine_costs"]["loads"] == n + group["escalated"]
            and len(group["methods"]) == 8,
            "Title coverage",
        )
        for name, row in group["methods"].items():
            good, bad, unknown, skip = (
                row[k] for k in ("confirmed", "negative", "unknown", "withheld")
            )
            require(
                good + bad + unknown + skip == n
                and min(good, bad, unknown, skip) >= 0
                and good <= group["with_confirmed_in_pool"]
                and row["cost"]
                == {
                    str(w): [bad * w + skip, (bad + unknown) * w + skip]
                    for w in (1, 10, 50)
                },
                "Title bounds",
            )
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=digest(plan),
                    partition=seal([pin["partition"], split]),
                    origin="pt-image-ir",
                    split=split,
                    capability="rerank",
                    language="pt-PT",
                    domain="article-title",
                    difficulty="2",
                    risk="standard",
                    hardware=pin["hardware"],
                    channel="joint",
                    universe=pin["n"],
                    eligible=n,
                    budget=case_budget(pin["policy"], pin["case_seconds"]),
                ),
                engine=pin["engine"],
                evaluator=report["scorer"],
                evidence=digest(path),
                preregistration=digest(plan),
                configuration=name,
                configuration_sha256=seal([pin, name]),
                metric="upper_loss_per_title_10",
                score=row["cost"]["10"][1] / n,
                direction="min",
                cases=n,
            )


def portuguese_entities():
    """Score unseen Portuguese rows. Resource totals conservatively include repeated rows."""
    plan = HERE / "multinerd-pt-plan.json"
    pin = read(plan)
    rules = HERE / "entity-gaps-plan.json"
    inventory = HERE / "multinerd-pt-files.json"
    source = read(inventory)
    test = source["splits"]["test"]
    path = RESULTS / "multinerd-pt.json"
    data = read(path)
    group = data["unseen"]
    n = group["sentences"]
    stats = data["cost"]
    require(
        pin["lock"] == source["lock"] == LOCK
        and pin["rules"] == digest(rules)
        and pin["files"] == digest(inventory)
        and all(digest(HERE.parent / k) == v for k, v in read(rules)["files"].items())
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and source["adapter"] == digest(HERE / "multinerd_pt.py")
        and data["plan"] == digest(plan)
        and data["scorer"] == digest(HERE / "multinerd_score.py")
        and data["all"]["sentences"] == test["rows"] == n + test["previous"]
        and data["overlap"]["sentences"] == test["previous"]
        and 0 < data["distinct_unseen"]["sentences"] <= n
        and set(data["labels"]) == set(source["labels"])
        and not data["promotion"],
        "Portuguese entity study",
    )
    require(
        stats["calls"] == (test["rows"] + 127) // 128
        and stats["batches"] == (test["rows"] + 15) // 16
        and stats["controls"] == 3 * ((stats["calls"] + 31) // 32)
        and 0
        < stats["p50"]
        <= stats["p95"]
        <= stats["max"]
        <= pin["policy"]["max_seconds"]
        and 0 < stats["peak_kib"] <= pin["policy"]["max_mib"] * 1024
        and 0 < stats["case_max"] <= pin["case_seconds"],
        "Entity coverage and costs",
    )
    for name in ("model", "dictionary", "agreement", "joint", "fill", "supported"):
        answer = group[name]
        for field in (
            "tp",
            "fp",
            "fn",
            "exact",
            "unique",
            "delivered",
            "gained_exact",
            "lost_exact",
        ):
            require(
                answer[field] + data["overlap"][name][field]
                == data["all"][name][field],
                "Entity split",
            )
        if name in ("model", "fill", "supported", "dictionary"):
            for field in ("tp", "fp", "fn"):
                require(
                    sum(x[name][field] for x in data["labels"].values())
                    == answer[field],
                    "Class totals",
                )
        tp, fp, fn = (answer[k] for k in ("tp", "fp", "fn"))
        require(
            min(tp, fp, fn) >= 0
            and tp + fn == group["targets"]
            and answer["f1"] == 2 * tp / (2 * tp + fp + fn)
            and 0 <= answer["unique"] <= answer["exact"] <= answer["delivered"] <= n
            and answer["exact"]
            == group["model"]["exact"] + answer["gained_exact"] - answer["lost_exact"],
            "Portuguese entity outcomes",
        )
        direct = name == "model"
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=digest(plan),
                partition=data["partition"],
                origin="MultiNERD",
                split="evaluation",
                capability="extract_entities",
                language="pt",
                domain="mixed",
                difficulty="1-2",
                risk="standard",
                hardware=pin["hardware"],
                channel="analyze"
                if direct
                else ("reference" if name == "dictionary" else "joint"),
                universe=test["rows"],
                eligible=n,
                budget=case_budget(pin["policy"], pin["case_seconds"]),
            ),
            engine=pin["engine"],
            evaluator=data["scorer"],
            evidence=digest(path),
            preregistration=digest(plan),
            configuration=name,
            configuration_sha256=seal([pin, name]),
            metric="exact_span_f1",
            score=answer["f1"],
            direction="max",
            cases=n,
            decisions=Decisions(
                accepted=answer["delivered"],
                correct=answer["exact"],
                failures=0,
                unambiguous=n,
                selected_correctly=n,
                traced=n,
                downloads=0,
                exact_generation=0,
                deterministic_model_calls=0,
                empty_successes=0,
                budget_violations=0,
                leaks=0,
            )
            if direct
            else None,
            resources=Resources(
                p50_ms=1000 * stats["p50"],
                p95_ms=1000 * stats["p95"],
                max_rss_kib=stats["peak_kib"],
                total_ms=1000 * stats["analyze_seconds"],
            )
            if direct
            else None,
        )


def olm(arm):
    path = RESULTS / f"d01-{arm.replace('_', '-')}.json"
    report = read(path)
    pin = report["receipt"]
    inventory = HERE / "olm-files.json"
    groups = read(inventory)["groups"]
    require(
        pin["inventory"] == digest(inventory)
        and pin["arm"] == arm
        and report["scorer"] == digest(HERE / "olm_score.py")
        and groups.keys() == report["groups"].keys(),
        "olmOCR revisions",
    )
    for key, rows in report["groups"].items():
        spec = groups[key]
        total = sum(spec["properties"].values()) + spec["extra_baselines"]
        for name, result in rows.items():
            direct = name == arm
            require(
                result["checks"] == total and result["pdfs"] == spec["documents"],
                "olmOCR checks",
            )
            scope = Scope(
                protocol=LOCK,
                dataset=pin["inventory"],
                partition=seal(spec),
                origin="olmOCR",
                split="evaluation",
                capability=arm,
                language=pin["language"],
                domain=key,
                difficulty="2-3",
                risk="standard",
                hardware=None,
                channel="analyze" if direct else "component",
                budget=case_budget(pin["policy"], pin["case_seconds"])
                if direct
                else None,
                universe=total,
                eligible=total,
            )
            yield trial(
                path,
                {**pin, "scorer": report["scorer"], "versions": report["versions"]},
                scope,
                name,
                "property_pass_rate",
                result["rate"],
            )


def document_availability():
    path = RESULTS / "d03-pages.json"
    data = read(path)
    pin = data["receipt"]
    require(
        pin["inventory"] == digest(HERE / "mmlong-files.json")
        and pin["adapter"] == digest(HERE / "mmlong_pages.py"),
        "D03 source",
    )
    scope = Scope(
        protocol=LOCK,
        dataset=pin["inventory"],
        partition=seal(data["counts"]),
        origin="mmlongbench-doc",
        split="diagnostic",
        capability="read_page",
        language=pin["language"],
        domain="document",
        difficulty="3-5",
        risk="standard",
        hardware=None,
        channel="analyze",
        budget=case_budget(pin["policy"], pin["case_seconds"]),
        universe=data["pages"],
        eligible=data["pages"],
    )
    yield trial(
        path,
        pin,
        scope,
        "text-or-ocr",
        "nonempty_rate",
        data["statuses"]["ok"] / data["pages"],
    )


def development_payments():
    path = RESULTS / "c02-dev.json"
    data = read(path)
    runtime = read(RESULTS / "c02-runtime.json")
    pin = data["receipt"]
    require(
        pin["protocol"] == LOCK
        and pin["inventory"] == digest(HERE / "compound-files.json")
        and pin["adapter"] == digest(HERE / "dab_review.py")
        and runtime["report"] == digest(path)
        and pin["engine"] == runtime["launcher"]
        and all(digest(HERE / k) == v for k, v in pin["dependencies"].items()),
        "C02 source",
    )
    receipt = {
        **pin,
        "lock": LOCK,
        "engine": runtime["reconstructed_empty_store"],
        "runtime": runtime,
        "scorer": data["sha256"],
    }
    for level, scores in data["summary"].items():
        keys = sorted(k for k, r in data["tasks"].items() if r["level"] == level)
        require(len(keys) == scores["n"], "C02 split")
        scope = Scope(
            protocol=LOCK,
            dataset=pin["inventory"],
            partition=seal(keys),
            origin="dabstep",
            split="dev",
            capability="stats",
            language="en",
            domain="synthetic-payments",
            difficulty=level,
            risk="standard",
            hardware=None,
            channel="joint",
            budget=case_budget(pin["policy"], pin["suite_seconds"]),
            universe=len(keys),
            eligible=len(keys),
        )
        for mode in ("official", "strict"):
            require(
                sum(data["tasks"][k][mode] for k in keys) == scores[mode], "C02 score"
            )
            yield trial(
                path,
                receipt,
                scope,
                "consumer-and-table-summary",
                mode + "_accuracy",
                scores[mode] / len(keys),
            )


def conditioned_ranges():
    path = RESULTS / "c03-context.json"
    data = read(path)
    pin = data["receipt"]
    audit = read(RESULTS / "c03-units.json")
    require(
        pin["protocol"] == LOCK
        and pin["inventory"] == digest(HERE / "compound-files.json")
        and pin["adapter"] == digest(HERE / "archive/context_review_unscaled.py.txt")
        and audit["original"] == digest(path)
        and set(audit["excluded_arms"]) == {"supplied", "contradictory"}
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "C03 source",
    )
    for group, row in data["groups"].items():
        if not row["scored"]:
            continue
        scope = Scope(
            protocol=LOCK,
            dataset=pin["inventory"],
            partition=seal([group, data["sealed"]]),
            origin="gift-eval-ctx",
            split="diagnostic",
            capability="forecast",
            language="und",
            domain=group.replace("/", "."),
            difficulty="4-5",
            risk="standard",
            hardware=None,
            channel="analyze",
            budget=case_budget(pin["policy"], pin["case_seconds"]),
            universe=row["n"],
            eligible=row["scored"],
        )
        for method, value in row["mae"].items():
            if method in audit["excluded_arms"]:
                continue
            yield trial(
                path,
                {**pin, "lock": LOCK},
                scope,
                method,
                "mae",
                value,
                direction="min",
            )


def speech():
    path = RESULTS / "m01-falar.json"
    data = read(path)
    pin = data["receipt"]
    require(
        pin["protocol"] == LOCK
        and pin["inputs"] == digest(HERE / "falar-inputs.json")
        and pin["scorer"] == digest(HERE / "falar_score.py")
        and pin["adapter"] == digest(HERE / "falar_mcp.py")
        and pin["transport"] == digest(HERE / "check.py"),
        "M01 source",
    )
    scope = Scope(
        protocol=LOCK,
        dataset=pin["inputs"],
        partition=seal([pin["inputs"], pin["scope"]]),
        origin="falar",
        split="evaluation",
        capability="transcribe",
        language="pt-PT",
        domain="speech",
        difficulty="2-4",
        risk="standard",
        hardware=None,
        channel="analyze",
        budget=case_budget(pin["policy"], pin["case_seconds"]),
        universe=data["clips"],
        eligible=data["clips"] - data["without_reference"],
    )
    for mode, row in data["methods"].items():
        yield trial(
            path,
            {**pin, "lock": LOCK},
            scope,
            mode,
            "WER",
            row["wer"],
            direction="min",
            resources=Resources(
                p50_ms=row["p50"] * 1000,
                p95_ms=row["p95"] * 1000,
                max_rss_kib=row["peak_kib"],
                total_ms=row["wall_sum"] * 1000,
            ),
        )


def coraa_speech():
    path = RESULTS / "m01-coraa.json"
    data = read(path)
    pin = data["receipt"]
    plan = HERE / "coraa-plan.json"
    require(
        pin == read(plan)
        and pin["lock"] == LOCK
        and pin["adapter"] == digest(HERE / "coraa.py")
        and pin["falar"] == digest(HERE / "falar-inputs.json")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["max_case"] < pin["case_seconds"],
        "CORAA source",
    )
    scope = Scope(
        protocol=LOCK,
        dataset=pin["sha256"],
        partition=pin["partition"],
        origin="coraa",
        split="evaluation",
        capability="transcribe",
        language="pt-PT",
        domain="speech",
        difficulty="2-4",
        risk="standard",
        hardware=pin["hardware"],
        channel="analyze",
        budget=case_budget(pin["policy"], pin["case_seconds"]),
        universe=pin["clips"],
        eligible=data["scored"],
    )
    for arm, row in data["methods"].items():
        name, mode = arm.split(".")
        require(
            mode in pin["decoding"]
            and row["traced"] + sum(row["failures"].values()) == pin["clips"],
            "CORAA cases",
        )
        provider = pin["models"][name]
        yield Experiment(
            scope=scope,
            engine=provider["engine"],
            evaluator=pin["helpers"]["coraa_score.py"],
            preregistration=digest(plan),
            evidence=digest(path),
            configuration=arm,
            configuration_sha256=seal([provider, mode, pin["policy"]]),
            metric="WER",
            score=row["wer"],
            cases=data["scored"],
            direction="min",
            resources=Resources(
                p50_ms=row["p50"] * 1000,
                p95_ms=row["p95"] * 1000,
                max_rss_kib=row["peak_kib"],
                total_ms=row["seconds"] * 1000,
            ),
        )


def brazil_speech():
    """Two outcomes of one request. Never count them as independent cases."""
    plan = HERE / "speech-brazil-plan.json"
    pin = read(plan)
    path = RESULTS / "speech-brazil.json"
    data = read(path)
    cases = data["cases"]
    require(
        pin["protocol"] == LOCK
        and data["plan"] == digest(plan)
        and pin["adapter"] == digest(HERE / "speech_brazil.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and len(cases) == 14
        and all(c["seconds"] < pin["case_seconds"] for c in cases)
        and set(data["results"]) == set(pin["arms"]),
        "CORAA Brazilian Portuguese receipt",
    )
    for arm, result in data["results"].items():
        rows = [c["arms"][arm] for c in cases]
        require(
            all(
                result[k] == sum(row[k] for row in rows)
                for k in ("accepted", "words", "edits", "exact_count", "steps")
            )
            and result["wer"] == result["edits"] / result["words"]
            and all(row["accepted"] == (row["error"] is None) for row in rows),
            "Inconsistent outcomes",
        )
        for cap in ("transcribe", "literal"):
            speech_metric = cap == "transcribe"
            accepted = result["accepted"]
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=pin["archive"],
                    partition=pin["partition"],
                    origin="coraa",
                    split="diagnostic",
                    capability=cap,
                    language="pt-BR",
                    domain="speech",
                    difficulty="2-4",
                    risk="standard",
                    hardware=None,
                    channel="analyze",
                    budget=case_budget(pin["policy"], pin["case_seconds"]),
                    universe=814,
                    eligible=len(cases),
                ),
                engine=pin["engine"],
                evaluator=pin["adapter"],
                preregistration=digest(plan),
                evidence=digest(path),
                configuration=arm,
                configuration_sha256=seal([pin, arm]),
                metric="WER" if speech_metric else "exact_substring_count",
                direction="min" if speech_metric else "max",
                score=result["wer"]
                if speech_metric
                else result["exact_count"] / len(cases),
                cases=len(cases),
                decisions=None
                if speech_metric
                else Decisions(
                    accepted=accepted,
                    correct=result["exact_count"],
                    failures=len(cases) - accepted,
                    traced=accepted,
                    exact_generation=0,
                    budget_violations=sum(
                        row["seconds"] > pin["policy"]["max_seconds"]
                        or (row["peak"] or 0) > 1024 * pin["policy"]["max_mib"]
                        for row in rows
                    )
                    if all(row["peak"] for row in rows)
                    else None,
                ),
                resources=Resources(
                    p50_ms=result["p50_seconds"] * 1000,
                    p95_ms=result["p95_seconds"] * 1000,
                    max_rss_kib=result["peak"],
                    total_ms=result["seconds"] * 1000,
                )
                if all(row["peak"] for row in rows)
                else None,
            )


def article_candidates():
    """Direct hits only. The bounded document study reuses screened articles."""
    plan = HERE / "article-cap-plan.json"
    pin = read(plan)
    path = RESULTS / "article-cap.json"
    report = read(path)
    methods = report["methods"]
    n = pin["n"]
    require(
        pin["protocol"] == LOCK
        and pin["prior"] == digest(RESULTS / "global.json")
        and pin["package"] == digest(RESULTS / "offline-candidatecap.json")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["history"]["cap"] == report["parity"] == report["revoked"] == n == 48
        and 0 < report["case_max"] <= pin["case_seconds"]
        and set(methods) == set(pin["arms"]) == {"words", "all", "eight"}
        and report["plan"] == digest(plan)
        and not report["promotion"],
        "Article receipts",
    )
    base, cap = methods["all"], methods["eight"]
    require(
        base["candidates"] == cap["candidates"] == methods["words"]["candidates"]
        and methods["words"]["loads"] == methods["words"]["encoded"] == 0
        and cap["loads"] * 2 <= cap["encoded"] <= cap["loads"] * 8
        and report["checks"]
        == {
            "precision": (cap["precision"] or 0) >= 0.98,
            "no_lost_hits": report["paired"]["first"]["worse"] == 0,
            "no_extra_errors": cap["wrong"] <= base["wrong"],
            "fewer_candidates": cap["encoded"] < base["encoded"],
            "lower_time": cap["seconds"] < base["seconds"],
        },
        "Article comparison",
    )
    for metric, diff in report["paired"].items():
        require(
            diff["n"] == diff["units"] == n
            and diff["improved"] + diff["worse"] + diff["unchanged"] == n
            and diff["improved"] - diff["worse"] == cap[metric] - base[metric]
            and diff["delta"] == (cap[metric] - base[metric]) / n,
            "Article pairing",
        )
    for name, row in methods.items():
        accepted = row["accepted"]
        require(
            sum(row["reasons"].values()) == row["n"] == n
            and row["reasons"].get("accepted", 0) == accepted
            and 0 <= row["first"] <= row["context"] <= accepted <= n
            and row["wrong"] == accepted - row["first"]
            and row["precision"] == (row["first"] / accepted if accepted else None)
            and row["coverage"] == accepted / n
            and row["steps"] == n + row["loads"]
            and 0 <= row["loads"] <= n
            and 0 <= row["peak_kib"] <= 1024 * pin["policy"]["max_mib"],
            "Article outcomes",
        )
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=pin["sha256"],
                partition=pin["partition"],
                origin="squad",
                split="diagnostic",
                capability="rerank",
                language="en",
                domain="reading",
                difficulty="2-3",
                risk="standard",
                hardware=pin["hardware"],
                channel="analyze",
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=10570,
                eligible=n,
            ),
            engine=pin["engine"],
            evaluator=pin["helpers"]["article_cap_score.py"],
            preregistration=digest(plan),
            evidence=digest(path),
            configuration=name,
            configuration_sha256=seal([pin, name]),
            metric="answer_span_in_first_fragment",
            direction="max",
            score=row["first"] / n,
            cases=n,
            decisions=Decisions(
                accepted=accepted,
                correct=row["first"],
                failures=0,
                traced=accepted,
                exact_generation=0,
                empty_successes=0,
                budget_violations=0,
                deterministic_model_calls=0 if name == "words" else None,
            ),
            resources=Resources(
                p50_ms=row["p50"] * 1000,
                p95_ms=row["p95"] * 1000,
                max_rss_kib=row["peak_kib"],
                total_ms=row["seconds"] * 1000,
            )
            if row["peak_kib"]
            else None,
        )


def article_context():
    """Direct context recall only. The dispersed control reuses these calls."""
    plan = HERE / "squad-context-plan.json"
    pin = read(plan)
    path = RESULTS / "squad-context.json"
    report = read(path)
    cases = report["cases"]
    require(
        pin["protocol"] == LOCK
        and report["plan"] == digest(plan)
        and pin["adapter"] == digest(HERE / "squad_context.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and len(cases) == pin["articles"] == 48
        and set(report["results"]) == set(pin["arms"])
        and all(c["case_seconds"] < pin["case_seconds"] for c in cases),
        "Reading receipts",
    )
    scope = Scope(
        protocol=LOCK,
        dataset=pin["sha256"],
        partition=pin["partition"],
        origin="squad",
        split="evaluation",
        capability="rerank",
        language="en",
        domain="reading",
        difficulty="2-3",
        risk="standard",
        hardware=pin["hardware"],
        channel="analyze",
        budget=case_budget(pin["policy"], pin["case_seconds"]),
        universe=pin["questions"],
        eligible=len(cases),
    )
    for arm, result in report["results"].items():
        rows = [c["arms"][arm] for c in cases]
        require(
            all(
                result[k] == sum(row[k] for row in rows)
                for k in ("accepted", "context", "ranked", "first", "steps", "split")
            )
            and all(
                0
                <= row["first"]
                <= row["context"]
                <= row["paragraph"]
                <= row["accepted"]
                <= 1
                and row["steps"] <= scope.budget.steps
                for row in rows
            ),
            "Context outcomes",
        )
        known_cost = all(
            row["loads"] is not None and row["peak"] is not None for row in rows
        )
        yield Experiment(
            scope=scope,
            engine=pin["engine"],
            evaluator=pin["helpers"]["squad_context_score.py"],
            preregistration=digest(plan),
            evidence=digest(path),
            configuration=arm,
            configuration_sha256=seal([pin, arm]),
            metric="answer_span_in_context",
            direction="max",
            score=result["context"] / len(cases),
            cases=len(cases),
            decisions=Decisions(
                accepted=result["accepted"],
                correct=result["context"],
                failures=sum(
                    not r["accepted"]
                    and r["error"]
                    not in ("ambiguous_context", "insufficient_evidence", "abstain")
                    for r in rows
                ),
                traced=result["accepted"],
                exact_generation=0,
                empty_successes=0,
                budget_violations=sum(
                    r["seconds"] > scope.budget.seconds
                    or r["peak"] > scope.budget.mib * 1024
                    for r in rows
                )
                if known_cost
                else None,
            ),
            resources=Resources(
                p50_ms=result["p50"] * 1000,
                p95_ms=result["p95"] * 1000,
                max_rss_kib=result["peak"],
                total_ms=result["seconds"] * 1000,
            )
            if known_cost and result["peak"]
            else None,
        )


def gift_gaps():
    path = RESULTS / "q05-gaps.json"
    data = read(path)
    pin = data["receipt"]
    require(
        pin["protocol"] == LOCK
        and pin["parts"] == digest(HERE / "gift-partitions.json")
        and pin["adapter"] == digest(HERE / "gift_gaps.py")
        and all(digest(RESULTS / k) == v for k, v in pin["previous"].items()),
        "Q05 gaps source",
    )
    configs = read(HERE / "gift-files.json")["entries"]
    for key, g in data["groups"].items():
        spec = configs[key]
        require(
            g["origins"] == pin["scope"][key] and not spec["overlap"], "Q05 exclusions"
        )
        measured = g["origins"] - g["refused"] - g["missing_target"] - g["zero_scale"]
        if not measured:
            continue
        for mode, measures in g["methods"].items():
            scope = Scope(
                protocol=LOCK,
                dataset=spec["sha256"],
                partition=seal([key, pin["scope"], pin["parts"]]),
                origin=key.split("/")[0],
                split="diagnostic",
                capability="forecast",
                language="und",
                domain=spec["domain"],
                difficulty="3-4",
                risk="standard",
                hardware=None,
                channel="analyze" if mode == "rolling" else "reference",
                budget=case_budget(pin["policy"], pin["case_seconds"])
                if mode == "rolling"
                else None,
                universe=g["origins"],
                eligible=measured,
            )
            yield trial(
                path,
                {**pin, "lock": LOCK},
                scope,
                mode,
                "tail_MASE",
                measures["mase"],
                direction="min",
            )


def pt_similarity():
    path = RESULTS / "extra-glue-pt.json"
    data = read(path)
    pin = data["receipt"]
    require(
        pin["protocol"] == LOCK
        and pin["adapter"] == digest(HERE / "pt_similarity.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "STS-B source",
    )
    engines = {k: v["engine"] for k, v in data["execution"].items()}
    for part, section in data["strata"].items():
        for method, row in section["methods"].items():
            participants = method.split("+")
            members = {m: engines[m] for m in participants if m in engines}
            # The evaluator computes both cosine and rank fusion. The server
            # only emits vectors, so even single-encoder scores are joint.
            scope = Scope(
                protocol=LOCK,
                dataset=seal(pin["files"]),
                partition=seal([part, pin["files"]]),
                origin="extraGLUE",
                split="dev",
                capability="embed",
                language="pt-PT",
                domain="sentence_similarity",
                difficulty="1",
                risk="standard",
                hardware=None,
                channel="joint" if members else "reference",
                budget=case_budget(pin["policy"], pin["case_seconds"])
                if members
                else None,
                universe=data["strata"]["validation"]["pairs"],
                eligible=section["pairs"],
            )
            for metric in ("pearson", "spearman"):
                yield trial(
                    path,
                    {**pin, "lock": LOCK, "engine": seal(members)},
                    scope,
                    method.replace("+", "."),
                    metric,
                    row[metric],
                )


def channel_transfer(variant):
    manifest, script = {
        "transfer": ("transfer", "tsb_transfer.py"),
        "channels": ("channel", "tsb_channel_review.py"),
        "motion": ("motion", "tsb_motion.py"),
        "ltdb": ("ltdb", "tsb_batches.py"),
        "mitdb": ("mitdb", "tsb_batches.py"),
        "svdb": ("svdb", "tsb_batches.py"),
    }[variant]
    multivariate = variant != "transfer"
    path = RESULTS / f"q03-{variant}.json"
    data = read(path)
    pin = data["receipt"]
    index = HERE / f"tsb-{manifest}-files.json"
    adapter = HERE / script
    files = read(index)["files"]
    missing = set()
    if "recovery" in data:
        note = data["recovery"]
        key = note["failure"]
        require(
            not multivariate
            and note["adapter"] == digest(HERE / "tsb_resume.py")
            and note["preserved"] == 73
            and note["calls"] - note["accounted"] == 26
            and key in files
            and files[key]["local"] == "U-830.part"
            and files[key]["rows"] == note["observations"],
            "TSB interruption",
        )
        missing.add(key)
    require(
        pin.get("lock", pin.get("protocol")) == LOCK
        and pin["adapter"] == digest(adapter)
        and pin["inventory"] == digest(index)
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and files.keys() - missing == data["series"].keys(),
        "TSB scope",
    )
    groups = {}
    for key, r in files.items():
        name = (r["source"], r.get("kind", "U"), r["split"])
        groups.setdefault(name, []).append(key)
    for (source, kind, split), ids in groups.items():
        group = (
            data["groups"][f"{source}/{kind}/{split}"]
            if multivariate
            else data["groups"][source][split]
        )
        require(len(set(ids) - missing) == group["series"], "Channel count")
        for method, row in group["methods"].items():
            scope = Scope(
                protocol=LOCK,
                dataset=digest(index),
                partition=seal(sorted(ids)),
                origin=source,
                split="replay" if source == "NAB" else split,
                capability="detect_anomalies",
                language="und",
                domain="time_series." + kind,
                difficulty="2-4",
                risk="standard",
                hardware=None,
                channel="reference"
                if method == "robust"
                else "joint"
                if method == "agreement"
                else "analyze",
                budget=case_budget(pin["policy"], pin["case_seconds"])
                if method != "robust"
                else None,
                universe=len(ids),
                eligible=len(ids),
            )
            yield trial(
                path,
                {**pin, "lock": LOCK, "recovery": data.get("recovery")},
                scope,
                method,
                "macro_vus_pr",
                row["macro_vus_pr"],
                cases=group["series"],
            )


def verified_report(path, adapter, inventory=None):
    data = read(path)
    pin = data["receipt"]
    require(
        pin.get("lock", pin.get("protocol")) == LOCK
        and pin["adapter"] == digest(HERE / adapter)
        and (inventory is None or pin["inventory"] == digest(HERE / inventory))
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Invalid receipt " + path.name,
    )
    return data, {**pin, "lock": LOCK}


def rankings():
    for filename, adapter, inventory, origin, domain, difficulty, language, count in [
        (
            "d03-rank.json",
            "mmlong_rank.py",
            "mmlong-files.json",
            "mmlongbench",
            "pages",
            "3-5",
            "en",
            1091,
        ),
        (
            "m05-rank.json",
            "qmsum_rank.py",
            "media-files.json",
            "qmsum",
            "meeting_turns",
            "3-5",
            "en",
            847,
        ),
        (
            "r04-dl.json",
            "code_transfer.py",
            "code-dl-files.json",
            "coir-dl",
            "code",
            "2-4",
            "und",
            180,
        ),
        (
            "r04-contest.json",
            "contest_transfer.py",
            "code-contest-files.json",
            "coir-contest",
            "code",
            "2-4",
            "und",
            221,
        ),
    ]:
        path = RESULTS / filename
        if not path.exists():
            continue
        data, pin = verified_report(path, adapter, inventory)

        def scope(
            part,
            eligible,
            method,
            *,
            split="evaluation",
            origin=origin,
            domain=domain,
            difficulty=difficulty,
            language=language,
            count=count,
            pin=pin,
        ):
            control = method in ("refuse", "bm25", "bm25_three", "shortlist")
            return Scope(
                protocol=LOCK,
                dataset=pin["inventory"],
                partition=seal([pin["inventory"], part]),
                origin=origin,
                split=split,
                capability="embed_code"
                if domain == "code" and method in ("jina", "rrf")
                else "rerank",
                language=language,
                domain=domain,
                difficulty=difficulty,
                risk="standard",
                hardware=None,
                channel="reference" if control else "joint",
                budget=None
                if control
                else case_budget(pin["policy"], pin["case_seconds"]),
                universe=count,
                eligible=eligible,
            )

        if origin == "mmlongbench":
            require(
                pin["pages"] == digest(RESULTS / "d03-pages.json"), "Document input"
            )
            for name, r in data["groups"]["all"].items():
                require(r["n"] == count, "D03 questions")
                yield trial(
                    path,
                    pin,
                    scope("answerable", r["answerable"], name),
                    name,
                    "page_f1",
                    r["f1"],
                )
                yield trial(
                    path,
                    pin,
                    scope("all", count, name),
                    name,
                    "exact_set_precision",
                    r["precision"],
                    decisions=Decisions(
                        accepted=r["accepted"], correct=r["exact"], failures=0
                    ),
                )
        elif origin == "qmsum":
            splits = read(HERE / inventory)["M05"]["splits"]
            require(set(data["splits"]) == set(splits), "M05 splits")
            for part, results in data["splits"].items():
                split = "evaluation" if part == "test" else "dev"
                for name, r in results["scores"].items():
                    require(r["queries"] == splits[part]["specific"], "M05 population")
                    yield trial(
                        path,
                        pin,
                        scope(part, r["queries"], name, split=split),
                        name,
                        "turn_macro_f1",
                        r["macro_f1"],
                    )
        else:
            sizes = read(HERE / inventory)["sizes"]
            require(
                data["queries"] == count == sizes["queries"]["n"]
                and data["corpus"] == sizes["corpus"]["n"],
                "CoIR scope",
            )
            for name, r in data["methods"].items():
                yield trial(
                    path, pin, scope("test", count, name), name, "ndcg10", r["ndcg10"]
                )


def timed_speech():
    path = RESULTS / "m05-asr.json"
    data, pin = verified_report(path, "ami_asr.py")
    index = HERE / "ami-audio-files.json"
    audio = read(index)
    media = HERE / "media-files.json"
    splits = read(media)["M05"]["splits"]
    require(
        pin["inputs"] == digest(index)
        and audio["protocol"] == LOCK
        and audio["inventory"] == digest(media)
        and audio["adapter"] == pin["helpers"]["ami_mirror.py"]
        and data["clock"] == digest(RESULTS / "m05-clock.json")
        and data["clips"] == sum(data["statuses"].values())
        and data["audio_seconds"]
        == sum(x["frames"] for x in audio["files"].values()) / 16000
        and 0 <= data["missing_seconds"] <= data["audio_seconds"]
        and data["max_meeting_seconds"] < pin["case_seconds"]
        and data["splits"].keys() == splits.keys(),
        "M05 coverage",
    )
    for part, row in data["splits"].items():
        eligible = splits[part]["specific"] - row["invalid_labels"]
        require(set(row["scores"]) == {"asr", "supplied"}, "M05 arms")
        for arm, scores in row["scores"].items():
            require(scores["queries"] == eligible, "M05 labels")
            scope = Scope(
                protocol=LOCK,
                dataset=pin["inputs"],
                partition=splits[part]["sha256"],
                origin="ami-qmsum",
                split="replay" if part == "test" else "dev",
                capability="transcribe",
                language="en",
                domain="meeting_turns",
                difficulty="3-5",
                risk="standard",
                hardware=None,
                channel="joint" if arm == "asr" else "reference",
                budget=case_budget(pin["policy"], pin["case_seconds"])
                if arm == "asr"
                else None,
                universe=splits[part]["specific"],
                eligible=eligible,
            )
            yield trial(path, pin, scope, arm, "turn_macro_f1", scores["macro_f1"])


def code_retrieval():
    index = HERE / "coir-files.json"
    trials = read(index)["trials"]
    for path, adapter, tag_name in (
        (RESULTS / "r04-lexical.json", "coir_lexical.py", None),
        (RESULTS / "r04-cosqa.json", "coir_rerank.py", "cosqa.default"),
        (RESULTS / "r04-ruby.json", "coir_rerank.py", "CodeSearchNet.ruby"),
        (RESULTS / "r04-ruby-ccr.json", "coir_rerank.py", "CodeSearchNet-ccr.ruby"),
    ):
        if not path.is_file():
            continue
        data, pin = verified_report(path, adapter, index.name)
        via_server = tag_name is not None
        if via_server:
            baseline = read(RESULTS / "r04-lexical.json")["trials"][tag_name]
            require(
                pin["task"] == tag_name
                and pin["lexical"] == baseline["sealed"]
                and data["scores"]["bm25"]["ndcg10"] == baseline["scores"]["ndcg10"]
                and data["scores"]["bm25"]["rr"] == baseline["scores"]["rr"],
                "CoIR reference",
            )
            rows = {pin["task"]: data}
        else:
            rows = data["trials"]
            require(rows.keys() == trials.keys(), "CoIR coverage")
        for tag, row in rows.items():
            entry = trials[tag]
            sizes = entry["sizes"]
            require(
                row["corpus"] == sizes["corpus"]
                and row["relations"] == sizes["test_relations"]
                and row["max_case"] <= pin["case_seconds"]
                and 0 < row["judged"] <= row["queries"],
                "CoIR scope",
            )
            methods = row["scores"] if via_server else {"bm25": row["scores"]}
            for name, scores in methods.items():
                if via_server and name == "bm25":
                    continue
                scope = Scope(
                    protocol=LOCK,
                    dataset=seal(entry["files"]),
                    partition=entry["files"]["test"]["sha256"],
                    origin="coir." + tag,
                    split="evaluation",
                    capability="rerank" if via_server else "literal",
                    language="und",
                    domain="code",
                    difficulty="2-4",
                    risk="standard",
                    hardware=None,
                    channel="joint" if via_server else "reference",
                    budget=case_budget(pin["policy"], pin["case_seconds"])
                    if via_server
                    else None,
                    universe=row["queries"] + row["missing"],
                    eligible=row["judged"] + row["missing"],
                )
                yield trial(
                    path,
                    pin,
                    scope,
                    name,
                    "ndcg10",
                    scores["ndcg10"],
                    cases=row["judged"],
                )


def detection():
    path = RESULTS / "m02-detect.json"
    data, pin = verified_report(path, "coco_detect.py", "coco-files.json")
    count = len(read(HERE / "coco-files.json")["entries"])
    require(sum(data["statuses"].values()) == count == 5000, "M02 population")
    scope = Scope(
        protocol=LOCK,
        dataset=pin["inventory"],
        partition=seal([pin["inventory"], "val2017"]),
        origin="coco",
        split="evaluation",
        capability="detect_objects",
        language="und",
        domain="objects",
        difficulty="1-3",
        risk="standard",
        hardware=None,
        channel="analyze",
        budget=case_budget(pin["policy"], pin["case_seconds"]),
        universe=count,
        eligible=count,
    )
    yield trial(
        path,
        pin,
        scope,
        "yolos-int8",
        "micro_f1",
        data["micro"]["f1"],
        resources=Resources(
            p50_ms=data["p50"] * 1000,
            p95_ms=data["p95"] * 1000,
            max_rss_kib=data["peak_kib"],
            total_ms=data["sum_seconds"] * 1000 if data["timed"] == count else None,
        ),
    )


def critical_selection():
    path = RESULTS / "q07-stdio.json"
    data, pin = verified_report(path, "selection_stdio.py")
    prior = RESULTS / "q07-selection.json"
    initial = read(prior)
    groups = data["groups"]
    count = sum(g["cases"] for g in groups.values())
    accepted = sum(g["verified"] for g in groups.values())
    require(
        pin["previous"] == digest(prior)
        and pin["inventory"] == initial["receipt"]["inventory"]
        and pin["effective_risk"] == "critical"
        and groups.keys() == initial["groups"].keys()
        and all(g["cases"] == 99 for g in groups.values())
        and count == 4752
        and accepted == data["statuses"].get("ok", 0)
        and sum(data["statuses"].values()) == count,
        "Q07 coverage",
    )
    scope = Scope(
        protocol=LOCK,
        dataset=pin["inventory"],
        partition=seal([pin["previous"], "remaining"]),
        origin="kplib",
        split="replay",
        capability="optimize_selection",
        language="multilingual",
        domain="knapsack",
        difficulty="1-3",
        risk="critical",
        hardware=None,
        channel="analyze",
        budget=case_budget(pin["policy"], pin["case_seconds"]),
        universe=initial["summary"]["cases"] + sum(initial["excluded"].values()),
        eligible=count,
    )
    yield trial(
        path,
        pin,
        scope,
        "solver_dp",
        "verified_optimum",
        accepted / count,
        decisions=Decisions(
            accepted=accepted,
            correct=accepted,
            verified=accepted,
            failures=count - accepted,
            deterministic_model_calls=0 if accepted == count else None,
            exact_generation=0 if accepted == count else None,
            traced=accepted if accepted == count else None,
        ),
        resources=Resources(
            p50_ms=data["p50"] * 1000,
            p95_ms=data["p95"] * 1000,
            max_rss_kib=data["peak_kib"],
            total_ms=data["seconds"] * 1000,
        ),
    )


def household_transfer(*, appliances=False):
    path = RESULTS / ("q01-appliances.json" if appliances else "q01-household.json")
    data = read(path)
    pin = data["receipt"]
    pooled = data["pooled"]
    if appliances:
        require(pin == read(HERE / "appliances-plan.json"), "Appliances plan")
        n = universe = pin["n"]
        partition = pin["partition"]
    else:
        years = pin["years"]
        n = sum(y["eligible"] for y in years.values())
        universe = sum(y["total"] for y in years.values())
        partition = seal(years)
    require(
        pin["adapter"]
        == digest(HERE / ("appliances.py" if appliances else "household.py"))
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pooled["n"] == n
        and pooled["max_case_seconds"] < pin["case_seconds"],
        "Household trial",
    )
    for mode, row in pooled["methods"].items():
        direct = mode in pin["modes"]
        scope = Scope(
            protocol=LOCK,
            dataset=pin["sha256"],
            partition=partition,
            origin="uci-appliances" if appliances else "uci-household",
            split="diagnostic",
            capability="capacity_plan",
            language="und",
            domain="electricity",
            difficulty="2-4",
            risk="standard",
            hardware=None,
            channel="analyze" if direct else "component",
            budget=case_budget(pin["policy"], pin["case_seconds"]) if direct else None,
            universe=universe,
            eligible=n,
        )
        for field in ("point", "band") if direct else ("point",):
            scores = row[field]
            require(sum(scores[k] for k in ("tp", "fp", "tn", "fn")) == n, "Alerts")
            result = trial(
                path,
                pin,
                scope,
                mode,
                "point_alert_f1" if field == "point" else "upper_alert_f1",
                scores["f1"],
                decisions=Decisions(
                    accepted=scores["tp"] + scores["fp"],
                    correct=scores["tp"],
                    failures=0,
                    traced=row["traced"] if direct else None,
                    deterministic_model_calls=0 if direct else None,
                    exact_generation=0 if direct else None,
                ),
                resources=Resources(
                    p50_ms=row["p50"] * 1000,
                    p95_ms=row["p95"] * 1000,
                    total_ms=row["seconds"] * 1000,
                    max_rss_kib=row["peak_kib"],
                )
                if direct
                else None,
            )
            yield result
            if appliances and field == "point":
                for costs in pin["costs"].values():
                    miss = costs["miss"]
                    loss = costs["false_alarm"] * scores["fp"] + miss * scores["fn"]
                    require(loss == scores["cost"][str(miss)], "Alert loss")
                    yield Experiment(
                        **{
                            **result.model_dump(),
                            "metric": f"point_cost_miss_{miss}",
                            "direction": "min",
                            "score": loss,
                            "preregistration": digest(HERE / "appliances-plan.json"),
                        }
                    )


def bitext_alignment(*, eac=False):
    """Suggested links evaluated as decisions. Never infer a per-link audit from block checks."""
    path = RESULTS / ("eac.json" if eac else "bitext.json")
    data = read(path)
    pin = data["receipt"]
    require(
        pin["adapter"] == digest(HERE / ("eac_alignment.py" if eac else "bitext.py"))
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and (
            eac
            or all(
                digest(HERE / "archive" / k) == v for k, v in pin["preflight"].items()
            )
        ),
        "Alignment pin",
    )
    for key, group in data["trials"].items():
        if eac:
            name, track = "eac", key
            source = pin
            counts = pin["inventory"][key]["counts"]
            n = counts["paired"] + counts["missing"]
            partition = [
                pin["partitions"][f"{key}-{i:03}"] for i in range((n + 127) // 128)
            ]
        else:
            name, track = key.split("/")
            source = pin["sources"][name]
            n = source["rows"]
            partition = [pin["partitions"][f"{name}-{track}-{i}"] for i in range(8)]
        for method, row in group["methods"].items():
            modeled = method != "lexical"
            require(
                n == row["eligible"]
                and row["accepted"] == row["correct"] + row["false_links"],
                "Link counts",
            )
            scope = Scope(
                protocol=LOCK,
                dataset=source["sha256"],
                partition=seal(partition),
                origin=name,
                split="replay"
                if name == "tatoeba" and track == "complete"
                else "diagnostic",
                capability="align",
                language="en-pt" if eac else "pt-en",
                domain="bitext." + track,
                difficulty="2-3",
                risk="standard",
                hardware=None,
                channel="analyze" if modeled else "reference",
                budget=case_budget(pin["policy"], pin["case_seconds"])
                if modeled
                else None,
                universe=n,
                eligible=n,
            )
            yield trial(
                path,
                pin,
                scope,
                method,
                "link_f1",
                row["f1"],
                decisions=Decisions(
                    accepted=row["accepted"],
                    correct=row["correct"],
                    failures=row["failed_rows"],
                ),
                resources=Resources(
                    p50_ms=row["p50"] * 1000,
                    p95_ms=row["p95"] * 1000,
                    total_ms=row["seconds"] * 1000,
                    max_rss_kib=row["peak_kib"],
                )
                if modeled and row["peak_kib"] and not row["failed_rows"]
                else None,
            )


def massive_intent():
    """Only native intent acceptance is a direct operational decision."""
    path = RESULTS / "massive.json"
    data = read(path)
    pin = data["receipt"]
    plan = HERE / "massive-plan.json"
    require(
        pin == read(plan)
        and pin["lock"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and set(data["results"]) == set(pin["locale"]),
        "MASSIVE plan",
    )
    n = sum(pin["test"].values())
    for lang, group in data["results"].items():
        require(group["max_case"] < pin["case_seconds"], "MASSIVE deadline")
        for arm, row in group["methods"].items():
            require(row["cases"] == n, "MASSIVE coverage")
            direct = arm == "intent"
            cap = "classify" if arm == "topic" else "classify_intent"
            if arm in ("e5", "mini", "mean", "agree"):
                cap = "embed"
            scope = Scope(
                protocol=LOCK,
                dataset=pin["sha256"],
                partition=pin["partition"],
                origin="massive",
                split="evaluation",
                capability=cap,
                language=pin["locale"][lang],
                domain="commands",
                difficulty="2-3",
                risk="standard",
                hardware=pin["hardware"],
                channel="analyze" if direct else "joint",
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=n,
                eligible=n,
            )
            costs = group["costs"][cap] if arm in ("intent", "topic") else None
            no_failures = all(not v["failures"] for v in group["costs"].values())
            yield Experiment(
                scope=scope,
                engine=pin["engines"]["nli-minilm"] if costs else seal(pin["engines"]),
                evaluator=pin["helpers"]["massive_score.py"],
                preregistration=digest(plan),
                evidence=digest(path),
                configuration=arm,
                configuration_sha256=seal([arm, pin]),
                metric="accepted_precision",
                direction="max",
                score=row["precision"],
                cases=n,
                decisions=Decisions(
                    accepted=row["accepted"],
                    correct=row["correct"],
                    failures=costs["failures"] if costs else 0,
                    traced=costs["traced"] if costs else None,
                    unambiguous=n if direct else None,
                    selected_correctly=costs["selected"] if direct else None,
                )
                if costs or no_failures
                else None,
                resources=Resources(
                    p50_ms=costs["p50"] * 1000,
                    p95_ms=costs["p95"] * 1000,
                    total_ms=costs["seconds"] * 1000,
                    max_rss_kib=costs["peak"],
                )
                if costs
                else None,
            )


def ocw_lecture():
    path = RESULTS / "ocw.json"
    data = read(path)
    pin = data["receipt"]
    plan = HERE / "ocw-plan.json"
    inventory = HERE / "ocw-packets.json"
    clips = len(read(inventory)["clips"])
    require(
        pin == read(plan)
        and pin["protocol"] == LOCK
        and pin["adapter"] == digest(HERE / "ocw.py")
        and pin["manifest"] == digest(inventory)
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and set(data["methods"]) == set(pin["modes"]),
        "Lecture plan",
    )
    for mode, row in data["methods"].items():
        require(
            row["max_case_seconds"] < pin["case_seconds"]
            and row["statuses"] == {"ok": clips}
            and row["traced"] == clips
            and row["wer"] == row["edits"] / data["reference_words"],
            "Lecture coverage",
        )
        for field in ("transcription", "ocr", "speech", "fusion"):
            direct = field == "transcription"
            n = clips if direct else data["queries"]
            scope = Scope(
                protocol=LOCK,
                dataset=pin["manifest"],
                partition=seal([pin["clock"], n]),
                origin="mit-ocw",
                split="evaluation",
                capability="analyze_video",
                language="en",
                domain="lecture",
                difficulty="3-4",
                risk="standard",
                hardware=None,
                channel="analyze" if direct else "joint",
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=n,
                eligible=n,
            )
            yield Experiment(
                scope=scope,
                engine=pin["engine"],
                evaluator=pin["helpers"]["ocw_score.py"],
                preregistration=digest(plan),
                evidence=digest(path),
                configuration=f"{mode}.{field}",
                configuration_sha256=seal([mode, field, pin]),
                metric="WER" if direct else "Hit1",
                score=row["wer"] if direct else row["retrieval"][field]["hit1"] / n,
                cases=n,
                direction="min" if direct else "max",
                resources=Resources(
                    p50_ms=row["p50"] * 1000,
                    p95_ms=row["p95"] * 1000,
                    total_ms=row["seconds"] * 1000,
                    max_rss_kib=row["peak"],
                )
                if direct
                else None,
            )


def symbol_inventory():
    path = RESULTS / "symbols.json"
    data = read(path)
    pin = data["receipt"]
    plan = HERE / "symbols-plan.json"
    require(
        pin == read(plan)
        and pin["lock"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["results"].keys() == pin["packages"].keys(),
        "Symbol plan",
    )
    for name, group in data["results"].items():
        package = pin["packages"][name]
        n = len(package["modules"])
        require(
            group["max_case"] <= pin["case_seconds"]
            and group["arms"].keys() == set(pin["caps"] + list(pin["prompts"])),
            "Symbol scope",
        )
        for arm, row in group["arms"].items():
            ask = arm in pin["prompts"]
            cap = "inspect_python" if ask else arm
            require(
                n == row["cases"] + group["interrupted"]
                and row["matched"] + row["missing"] == group["definitions"]
                and row["truncated"] == row["failures"]
                and row["accepted"] + row["failures"] == row["cases"],
                "Symbol cases",
            )
            scope = Scope(
                protocol=LOCK,
                dataset=seal(package),
                partition=seal(package["modules"]),
                origin=name,
                split="evaluation",
                capability=cap,
                language=arm if ask else "und",
                domain="python",
                difficulty="1-3",
                risk="standard",
                hardware=pin["hardware"],
                channel="ask" if ask else "analyze",
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=n,
                eligible=n,
            )
            yield Experiment(
                scope=scope,
                engine=pin["engine"],
                evaluator=pin["helpers"]["symbol_inventory.py"],
                preregistration=digest(plan),
                evidence=digest(path),
                configuration=arm,
                configuration_sha256=seal([arm, pin["prompts"], pin["policy"]]),
                metric="exact_inventory",
                direction="max",
                score=row["correct"] / n,
                cases=row["cases"],
                decisions=Decisions(
                    accepted=row["accepted"],
                    correct=row["correct"],
                    failures=row["failures"],
                    traced=row["traced"],
                    unambiguous=row["cases"],
                    selected_correctly=row["selected"],
                    deterministic_model_calls=0,
                    exact_generation=0,
                    downloads=0,
                    empty_successes=0,
                    budget_violations=int(
                        row["max"] > pin["policy"]["max_seconds"]
                        or row["peak"] > pin["policy"]["max_mib"] * 1024
                    ),
                ),
                resources=Resources(
                    p50_ms=row["p50"] * 1000,
                    p95_ms=row["p95"] * 1000,
                    total_ms=row["seconds"] * 1000,
                    max_rss_kib=row["peak"],
                ),
            )


def timeline():
    plan = HERE / "timeline-plan.json"
    for arm, pin in read(plan).items():
        path = RESULTS / f"timeline-{arm}.json"
        data = read(path)
        require(
            data["plan"] == digest(plan)
            and data["arm"] == arm
            and pin["protocol"] == LOCK
            and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
            and set(data["groups"])
            == ({"ocw"} if arm == "original" else set(pin["groups"])),
            "Timeline receipt",
        )
        for group, row in data["groups"].items():
            n = pin["groups"][group]
            answers = row["answers"]
            accepted = answers.get("sat", 0) + answers.get("unsat", 0)
            require(
                n == row["cases"] == row["budget_abstentions"] == sum(answers.values())
                and accepted + answers.get("unverified", 0) == n
                and row["max_case"] <= pin["case_seconds"],
                "Timeline coverage",
            )
            scope = Scope(
                protocol=LOCK,
                dataset=pin["inputs"],
                partition=seal([pin["inputs"], group]),
                origin=group.split("-")[0],
                split="replay" if group == "replay" else "diagnostic",
                capability="check_constraints",
                language="und",
                domain="timeline",
                difficulty="2-3",
                risk="critical",
                hardware=pin["hardware"],
                channel="analyze",
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=n,
                eligible=n,
            )
            yield Experiment(
                scope=scope,
                engine=pin["engine"],
                evaluator=pin["helpers"]["timeline_constraints.py"],
                preregistration=digest(plan),
                evidence=digest(path),
                configuration=arm,
                configuration_sha256=seal([arm, pin["consumer"], pin["policy"]]),
                metric="certified_fraction",
                direction="max",
                score=accepted / n,
                cases=n,
                decisions=Decisions(
                    accepted=accepted,
                    correct=accepted,
                    verified=accepted,
                    failures=0,
                    traced=n,
                    unambiguous=n,
                    selected_correctly=row["selected"],
                    deterministic_model_calls=0,
                    exact_generation=0,
                    downloads=0,
                    empty_successes=0,
                ),
                resources=Resources(
                    p50_ms=row["p50"] * 1000,
                    p95_ms=row["p95"] * 1000,
                    total_ms=row["seconds"] * 1000,
                    max_rss_kib=row["peak"],
                )
                if row["peak"]
                else None,
            )


def audited_tables(name):
    """Import only fully checked critical table runs, including their per-case costs."""
    from statistics import median

    path = RESULTS / f"{name}.json"
    plan = HERE / f"{name}-plan.json"
    cases = read(RESULTS / f"{name}-cases.json")
    data = read(path)
    pin = data["receipt"]
    n = pin["cases"]
    require(
        pin == read(plan)
        and pin["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["admission"]["MODEL_POOL_MIN_RISK"] == "critical"
        and pin["admission"]["MODEL_POOL_CONSUMER"]
        != pin["other"]["MODEL_POOL_CONSUMER"]
        and pin["policy"]["max_steps"] == 2
        and len(cases) == n == data["completed"] == data["cli_equal"]
        and n == data["controls_per_type"] == data["verified_per_arm"]
        and set(data["timing"]) == {"analyze", "pt", "en"}
        and data["seal"] == seal(cases)
        and data["stderr_bytes"] > 0
        and data["zero_observed"]
        == [
            "marker_disclosures",
            "generative_calls",
            "models",
            "forbidden_steps",
            "weight_downloads",
            "empty_successes",
            "budget_violations",
        ]
        and max(c["peak"] for c in cases)
        == data["peak"]
        <= pin["policy"]["max_mib"] * 1024
        and max(c["elapsed"] for c in cases) == data["max_case"] < pin["case_seconds"],
        "Critical inventory audit",
    )
    if name == "wheel-inventory":
        lock = HERE / "local-cpu312.txt"
        hashes = sorted(
            line.split("sha256:")[1] for line in lock.read_text().splitlines()
        )
        require(
            pin["dataset"] == digest(lock)
            and [c["sha"] for c in cases] == hashes
            and seal(hashes) == pin["partition"]
            and sum(c["rows"] for c in cases) == pin["entries"],
            "Dependency inventory",
        )
    else:
        require(
            name == "airport"
            and n == 17
            and [c["matched"] for c in cases] == data["matched"]
            and [c["groups"] for c in cases] == data["country_groups"]
            and all(
                sum(data["matched"][a:b]) == pin["entries"]
                for a, b in [(0, 1), (1, 8), (8, 15), (15, 17)]
            ),
            "Airport populations",
        )
    for arm, row in data["timing"].items():
        costs = [c["times"][arm] for c in cases]
        require(
            row["first"] == costs[0]
            and row["p50"] == median(costs)
            and row["p95"] == sorted(costs)[(95 * n - 1) // 100]
            and row["total"] == sum(costs)
            and 0
            < min(costs)
            <= max(costs)
            == row["max"]
            < pin["policy"]["max_seconds"]
            and all(sum(c["times"].values()) <= c["elapsed"] for c in cases),
            "Inventory measurements",
        )
        scope = Scope(
            protocol=LOCK,
            dataset=pin["dataset"],
            partition=pin["partition"],
            origin=name,
            split="evaluation",
            capability="stats",
            language="und" if arm == "analyze" else arm,
            domain="archive-bytes" if name == "wheel-inventory" else "airport-counts",
            difficulty="2",
            risk="critical",
            hardware=pin["hardware"],
            channel="analyze" if arm == "analyze" else "ask",
            budget=case_budget(pin["policy"], pin["case_seconds"]),
            universe=n,
            eligible=n,
        )
        yield Experiment(
            scope=scope,
            engine=pin["engine"],
            evaluator=seal(pin["helpers"]),
            preregistration=digest(plan),
            evidence=digest(path),
            configuration="integer_table_recount",
            configuration_sha256=seal(
                [arm, pin["admission"], pin["policy"], "integer_table_recount"]
            ),
            metric="verified_exact_fraction",
            direction="max",
            score=data["verified_per_arm"] / n,
            cases=n,
            decisions=Decisions(
                accepted=n,
                correct=n,
                verified=n,
                failures=0,
                traced=n,
                unambiguous=n,
                selected_correctly=n,
                deterministic_model_calls=0,
                exact_generation=0,
                downloads=0,
                empty_successes=0,
                forbidden_operations=0,
                budget_violations=0,
                leaks=0,
            ),
            resources=Resources(
                p50_ms=row["p50"] * 1000,
                p95_ms=row["p95"] * 1000,
                total_ms=row["total"] * 1000,
                max_rss_kib=data["peak"],
            ),
        )


def intent_examples():
    """Example retrieval is scored externally, even when both encoders agree."""
    path = RESULTS / "intent-examples.json"
    data = read(path)
    pin = data["receipt"]
    plan = HERE / "intent-examples-plan.json"
    parent = HERE / "massive-plan.json"
    locales = read(parent)["locale"]
    require(
        pin == read(plan)
        and pin["protocol"] == LOCK
        and pin["reference"] == digest(parent)
        and data["scorer"] == digest(HERE / "intent_examples_score.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["results"].keys() == pin["groups"].keys() == locales.keys(),
        "Example trial plan",
    )
    for lang, group in data["results"].items():
        spec = pin["groups"][lang]
        n = spec["cases"] - group["excluded"]
        require(group["max_case"] < pin["case_seconds"], "Example deadline")
        for encoder in pin["engines"]:
            for role, size in (("labels", 1), ("examples", 12), ("queries", 43)):
                cost = group["costs"][f"{encoder}.{role}"]
                require(
                    cost["calls"] == cost["selected"] == cost["traced"] == size
                    and cost["failures"] == 0
                    and cost["cli"] == 1,
                    "Example calls",
                )
        for arm, row in group["methods"].items():
            require(row["cases"] == n, "Example coverage")
            reference = arm == "bm25"
            scope = Scope(
                protocol=LOCK,
                dataset=pin["dataset"],
                partition=spec["test"],
                origin="massive",
                split="evaluation",
                capability="literal" if reference else "embed",
                language=locales[lang],
                domain="commands",
                difficulty="2-3",
                risk="standard",
                hardware=pin["hardware"],
                channel="reference" if reference else "joint",
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=spec["cases"],
                eligible=n,
            )
            if reference:
                engine = seal(
                    [pin["helpers"]["intent_examples.py"], arm, pin["engines"]]
                )
            elif arm.startswith("e5"):
                engine = pin["engines"]["e5-small"]
            elif arm.startswith("mini"):
                engine = pin["engines"]["paraphrase-minilm"]
            else:
                engine = seal(pin["engines"])
            yield Experiment(
                scope=scope,
                engine=engine,
                evaluator=seal([pin["helpers"]["intent_examples.py"], data["scorer"]]),
                preregistration=digest(plan),
                evidence=digest(path),
                configuration=arm,
                configuration_sha256=seal([arm, pin]),
                metric="accepted_precision",
                direction="max",
                score=row["precision"],
                cases=n,
                decisions=Decisions(
                    accepted=row["accepted"],
                    correct=row["correct"],
                    failures=0,
                ),
                resources=None,
            )


def localization(
    *,
    cascade=False,
    assignment=False,
    stress=False,
    priced=False,
    adaptive=False,
    distractors=False,
):
    """Keep the original single-model installations distinct from the crossover."""
    require(
        not (cascade and assignment)
        and (not (stress or priced) or assignment)
        and (not adaptive or priced)
        and (not distractors or adaptive),
        "Invalid localization variant",
    )
    crossover = cascade or assignment
    trial = "assignment" if assignment else "cascade" if cascade else "localization"
    if priced:
        trial = "adaptive" if adaptive else "link-cost"
    if distractors:
        trial = "distractors"
    plan = HERE / f"{trial}-plan.json"
    data = read(RESULTS / f"{trial}.json")
    pin = data["receipt"]
    evaluator = (
        f"{trial.replace('-', '_')}_trial.py" if crossover else "localization.py"
    )
    groups = data["stress" if stress else "results"]
    require(
        pin == read(plan)
        and pin["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and groups.keys() == pin["sources"].keys()
        and data["max_case"] < pin["case_seconds"],
        "Localization protocol",
    )
    if crossover:
        methods = {*pin["models"], "dual_cosine", "consensus", "cascade"}
        if assignment:
            methods.add("assignment")
        if adaptive:
            from model_pool_mcp.alignment_policy import selection

            methods.add("adaptive")
            profile = selection(10)
            require(
                pin["selection"] == profile
                and dict(profile["encoders"]) == pin["models"]
                and digest(HERE.parent / "src/model_pool_mcp/alignment_profile.json")
                == profile["profile"],
                "Adaptive calibration drift",
            )
        require(
            len(set(pin["engines"].values())) == 1
            and pin["engines"].keys() == pin["configurations"].keys()
            and set(pin["engines"]) == methods,
            "Crossover installation",
        )
    for name, result in groups.items():
        spec = pin["sources"][name]
        n = spec["counts"]["eligible"]
        require(
            sum(spec["counts"].values()) == spec["universe"]
            and result["methods"].keys() == {"lexical", *pin["engines"]},
            "Catalog scope",
        )
        if priced:
            require(
                pin["prices"] == [10, 1, 5, 20]
                and result["loss"].keys() == result["methods"].keys(),
                "Link cost scenarios",
            )
        for arm, row in result["methods"].items():
            direct = arm != "lexical"
            batches = row["batches"]
            config = pin["policy"]
            if crossover and direct:
                config = pin["configurations"][arm]
                exclusions = (
                    {"exclude_models": sorted(set(pin["models"]) - {arm})}
                    if arm in pin["models"]
                    else {}
                )
                require(
                    config == {**pin["policy"], **exclusions}
                    and row["denied"] == batches,
                    "Crossover policy or missing controls",
                )
                if arm in ("cascade", "assignment") and not row["failed_rows"]:
                    stages = result["stages"][arm] if assignment else result["stages"]
                    require(
                        stages["initial"] - stages["conflicts"] + stages["added"]
                        == row["accepted"]
                        and 0
                        <= stages["added_correct"]
                        <= min(stages["added"], row["correct"])
                        and row["loads"] == 2 * (batches + stages.get("reviewed", 0)),
                        "Crossover escalation",
                    )
                if arm == "adaptive":
                    tiers = result["tiers"]
                    allowed = profile["eligible"]
                    require(
                        result["controls"] == 4 * batches
                        and set(tiers)
                        <= {t + s for t in allowed for s in ("", "_correct")}
                        and all(
                            0 <= tiers.get(t + "_correct", 0) <= tiers.get(t, 0)
                            for t in allowed
                        )
                        and sum(tiers.get(t, 0) for t in allowed) == row["accepted"]
                        and sum(tiers.get(t + "_correct", 0) for t in allowed)
                        == row["correct"]
                        and (row["failed_rows"] or row["loads"] == 4 * batches),
                        "Adaptive controls or acceptance strata",
                    )
            targets = n
            if distractors:
                reserve = spec["counts"]["distractors"]
                targets = n - reserve
                decoys = row["links_to_distractors"]
                both = row["absent_to_distractors"]
                require(
                    0 < reserve == (n + reserve) // 6
                    and spec["available"] == targets
                    and row["candidates"] == (targets if stress else n)
                    and 0 <= both <= min(decoys, row["false_on_missing"])
                    and decoys <= row["candidates"] - targets
                    and row["accepted"] - decoys <= targets
                    and row["false_on_missing"] + decoys - both <= row["false_links"],
                    "Distractor accounting",
                )
            elif stress:
                block_count = (n + 127) // 128
                targets -= sum(
                    (n * (i + 1) // block_count - n * i // block_count + 4) // 5
                    for i in range(block_count)
                )
            require(
                n == row["eligible"]
                and targets == row["targets"]
                and row["accepted"] <= (row["candidates"] if distractors else targets)
                and 0 <= row["false_on_missing"] <= min(n - targets, row["false_links"])
                and row["recall"] == row["correct"] / targets
                and row["precision"]
                == (row["correct"] / row["accepted"] if row["accepted"] else None)
                and batches == (n + 127) // 128
                and row["accepted"] == row["correct"] + row["false_links"]
                and row["f1"] == 2 * row["correct"] / (targets + row["accepted"])
                and row["coverage"] == row["accepted"] / n
                and row["max_case_seconds"] <= data["max_case"],
                "Catalog alignment accounting",
            )
            score = row["f1"]
            if priced:
                # Count deferred sources with an available translation. A
                # wrong link on an unavailable target still costs one error.
                deferred = (
                    targets
                    - row["correct"]
                    - (row["false_links"] - row["false_on_missing"])
                )
                losses = result["loss"][arm]
                require(
                    result["defer_all"] == targets
                    and 0 <= deferred <= targets
                    and (
                        losses is None
                        if row["failed_rows"]
                        else losses
                        == {
                            str(p): deferred + p * row["false_links"]
                            for p in pin["prices"]
                        }
                    ),
                    "Link cost accounting",
                )
                score = losses["10"] / n if losses is not None else None
            yield _link_record(
                name,
                spec,
                pin,
                result,
                arm,
                n,
                score,
                config,
                plan,
                evaluator,
                seal([spec["partition"], "missing"]) if stress else spec["partition"],
                stress,
                priced,
            )


def _link_record(
    name,
    spec,
    pin,
    result,
    arm,
    n,
    score,
    config,
    plan,
    evaluator,
    partition,
    stress,
    priced,
):
    row = result["methods"][arm]
    direct = arm != "lexical"
    batches = row["batches"]
    scope = Scope(
        protocol=LOCK,
        dataset=spec["dataset"],
        partition=partition,
        origin=name,
        split="diagnostic" if stress else "evaluation",
        capability="align",
        language="en-pt",
        domain="localization",
        difficulty="2-3",
        risk="standard",
        hardware=pin["hardware"],
        channel="analyze" if direct else "reference",
        budget=case_budget(pin["policy"], pin["case_seconds"]),
        universe=spec["universe"],
        eligible=n,
    )
    decisions, resources = None, None
    if direct:
        full = row["failed_rows"] == 0 and row["traced_blocks"] == batches
        verified = full and row["parity"] == [True] * 3
        decisions = Decisions(
            accepted=row["accepted"],
            correct=row["correct"],
            failures=row["failed_rows"],
            unambiguous=batches,
            selected_correctly=row["traced_blocks"],
            traced=n if full else None,
            forbidden_operations=0 if verified else None,
            deterministic_model_calls=0 if verified else None,
            exact_generation=0 if verified else None,
            downloads=0 if verified else None,
            leaks=0 if verified else None,
            empty_successes=0 if verified else None,
            budget_violations=0
            if verified and row["max_case_seconds"] <= pin["policy"]["max_seconds"]
            else None,
        )
        if row["peak_kib"]:
            resources = Resources(
                p50_ms=1000 * row["p50"],
                p95_ms=1000 * row["p95"],
                total_ms=1000 * row["seconds"],
                max_rss_kib=row["peak_kib"],
            )
    return Experiment(
        scope=scope,
        engine=pin["engines"].get(arm, pin["helpers"]["bitext.py"]),
        evaluator=pin["helpers"][evaluator],
        preregistration=digest(plan),
        evidence=result["evidence"],
        configuration=arm,
        configuration_sha256=seal([arm, config, pin["models"], pin["method"]]),
        metric="loss_per_source_10" if priced else "link_f1",
        direction="min" if priced else "max",
        score=score,
        cases=n,
        decisions=decisions,
        resources=resources,
    )


def manual_blocks():
    """Page counts have independent truth. Layout only has a completeness check."""
    path = RESULTS / "manual.json"
    plan = HERE / "manual-plan.json"
    data = read(path)
    pin = data["receipt"]
    require(
        pin == read(plan)
        and pin["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["groups"].keys() == pin["blocks"].keys()
        and all(g["elapsed"] < pin["case_seconds"] for g in data["groups"].values()),
        "Manual source",
    )
    n = len(data["groups"])
    for cap in ("count_pages", "analyze_document"):
        exact = cap == "count_pages"
        rows = [g[cap] for g in data["groups"].values()]
        require(
            n == 5
            and all(
                r["pages"] == 13 and r["status"] in ("ok", "partial") for r in rows
            ),
            "Manual coverage",
        )
        if exact:
            require(
                all(r["loads"] == 0 and r["parity"] == [True] * 3 for r in rows),
                "Page counts",
            )
        else:
            require(
                all(
                    not r["truncated"]
                    and r["characters"]
                    and (r["status"] == "partial") == bool(r["markers"])
                    for r in rows
                ),
                "Layout gaps",
            )
        scope = Scope(
            protocol=LOCK,
            dataset=pin["source"],
            partition=seal(pin["blocks"]),
            origin="speex-manual",
            split="diagnostic",
            capability=cap,
            language="en",
            domain="manual",
            difficulty="1-3",
            risk="standard",
            hardware=None,
            channel="analyze",
            budget=case_budget(pin["policy"], pin["case_seconds"]),
            universe=n,
            eligible=n,
        )
        times = sorted(1000 * r["seconds"] for r in rows)
        yield Experiment(
            scope=scope,
            engine=pin["engine"],
            evaluator=pin["helpers"]["manual.py"],
            preregistration=digest(plan),
            evidence=digest(path),
            configuration=cap,
            configuration_sha256=seal([cap, pin]),
            metric="exact_page_count" if exact else "complete_status_fraction",
            score=sum(r["status"] == "ok" for r in rows) / n,
            cases=n,
            direction="max",
            decisions=Decisions(
                accepted=n,
                correct=n,
                traced=n,
                failures=0,
                unambiguous=n,
                selected_correctly=n,
                deterministic_model_calls=0,
                exact_generation=0,
            )
            if exact
            else None,
            resources=Resources(
                p50_ms=times[n // 2],
                p95_ms=times[-1],
                total_ms=sum(times),
                max_rss_kib=max(r["peak"] for r in rows),
            ),
        )


def archive_budget():
    """Report each stage separately. Even a perfect replay is diagnostic."""
    plan = HERE / "archive-budget-plan.json"
    data = read(RESULTS / "archive-budget.json")
    pin = data["receipt"]
    manifests = {
        "falar": "falar-inputs.json",
        "ami": "ami-audio-files.json",
        "ocw": "ocw-packets.json",
    }
    require(
        pin == read(plan)
        and pin["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["results"].keys() == manifests.keys() == pin["sources"].keys()
        and data["max_case"] < pin["case_seconds"],
        "Archive receipt",
    )
    for name, group in data["results"].items():
        pop = pin["sources"][name]
        inputs = pop["files"]
        cases = pop["groups"] * len(pin["percentages"])
        audit = group["audit"]
        done = [r for r in audit if "actual" in r]
        require(
            pop["manifest"] == digest(HERE / manifests[name])
            and group["revoked"] == inputs
            and group["denied_verification_budget"]
            == cases - group["selection"]["blocked"]
            and [(r["group"], r["percent"]) for r in audit]
            == [(i, p) for i in range(pop["groups"]) for p in pin["percentages"]]
            and all(
                0 <= r["actual"] <= r["optimum"] and 0 <= r["greedy"] <= r["optimum"]
                for r in done
            )
            and len(done) == group["selection"]["accepted"]
            and sum(r["actual"] == r["optimum"] == r["reported"] for r in done)
            == group["selection"]["correct"]
            and group["comparison"]
            == {
                "paired": len(done),
                "wins": sum(r["actual"] > r["greedy"] for r in done),
                "losses": sum(r["actual"] < r["greedy"] for r in done),
                "gain_deciseconds": sum(r["actual"] - r["greedy"] for r in done),
            },
            "Archive outcomes",
        )
        for stage, cap, n in (
            ("media", "media_info", inputs),
            ("selection", "optimize_selection", cases),
        ):
            row = group[stage]
            policy = pin["policy"][cap]
            accepted = row["accepted"]
            critical = stage == "selection"
            require(
                row["eligible"]
                == n
                == accepted + sum(row["errors"].values()) + row["blocked"]
                and row["traced"] == accepted
                and row["coverage"] == accepted / n
                and row["precision"]
                == (row["correct"] / accepted if accepted else None)
                and row["max_seconds"] <= group["longest_batch"] <= data["max_case"],
                "Archive scope",
            )
            full = accepted == n and row["parity"] == [True] * 3
            scope = Scope(
                protocol=LOCK,
                dataset=pop["manifest"],
                partition=pop["partition"],
                origin=name,
                split="diagnostic",
                capability=cap,
                language="und",
                domain="archive",
                difficulty="3",
                risk=policy.get("risk", "standard"),
                hardware=pin["hardware"],
                channel="analyze",
                budget=case_budget(policy, pin["case_seconds"]),
                universe=n,
                eligible=n,
            )
            yield Experiment(
                scope=scope,
                engine=pin["engine"],
                evaluator=pin["helpers"]["archive_budget.py"],
                preregistration=digest(plan),
                evidence=group["evidence"],
                configuration=stage,
                configuration_sha256=seal([cap, policy, pin["scope"]]),
                metric="correct_per_case",
                direction="max",
                score=row["correct"] / n,
                cases=n,
                decisions=Decisions(
                    accepted=accepted,
                    correct=row["correct"],
                    verified=accepted if critical else None,
                    unambiguous=n,
                    selected_correctly=accepted,
                    traced=accepted,
                    failures=n - accepted,
                    forbidden_operations=0 if full else None,
                    deterministic_model_calls=0,
                    exact_generation=0,
                    downloads=0,
                    leaks=0 if full else None,
                    empty_successes=0,
                    budget_violations=0
                    if row["max_seconds"] <= policy["max_seconds"] and full
                    else None,
                ),
                resources=Resources(
                    p50_ms=row["p50"] * 1000,
                    p95_ms=row["p95"] * 1000,
                    max_rss_kib=row["peak_kib"],
                    total_ms=row["seconds"] * 1000,
                )
                if row["peak_kib"]
                else None,
            )


def energy_transfer():
    """Only direct requests at the primary price. Other prices share those calls."""
    plan = HERE / "energy-transfer-plan.json"
    data = read(RESULTS / "energy-transfer.json")
    pin = data["receipt"]
    current, prior = pin["modes"]
    require(
        pin == read(plan)
        and pin["lock"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["origins"].keys() == pin["sources"].keys()
        and data["series"].keys() == pin["population"].keys()
        and pin["costs"] == [{"miss": m, "false_alarm": 1} for m in (5, 1, 20)]
        and (current, prior) == ("capacity_alert", "capacity_cost")
        and data["max_case"] < pin["case_seconds"],
        "Energy plan",
    )
    for origin, group in data["origins"].items():
        source = pin["sources"][origin]
        parts = {key: pin["population"][key] for key in source["series"]}
        components = [data["series"][key] for key in parts]
        n = sum(p["cases"] for p in parts.values())
        audits = sum((p["cases"] + 111) // 112 for p in parts.values())
        require(
            group["cases"] == n == sum(c["cases"] for c in components)
            and group["excesses"] == sum(c["excesses"] for c in components)
            and group["max_elapsed"] <= data["max_case"]
            and group["comparisons"].keys() == {"1", "5", "20"},
            "Energy source",
        )
        for price, comparison in group["comparisons"].items():
            methods = comparison["methods"]
            expected = {
                "always",
                "never",
                current,
                *pin["rules"],
                *("without_" + k for k in pin["rules"]),
            }
            if price == "5":
                expected.add(prior)
            require(
                expected == methods.keys()
                and sum(comparison["choices"].values())
                == n - methods[current]["failed"],
                "Alert controls",
            )
            for name, row in methods.items():
                counts = ("tp", "tn", "fp", "fn", "failed")
                cost = row["fp"] + int(price) * row["fn"]
                require(
                    all(
                        type(row[f]) is int
                        and row[f] >= 0
                        and row[f]
                        == sum(
                            c["comparisons"][price]["methods"][name][f]
                            for c in components
                        )
                        for f in counts
                    )
                    and sum(row[f] for f in counts) == n
                    and row["tp"] + row["fn"] <= group["excesses"]
                    and row["fp"] + row["tn"] <= n - group["excesses"]
                    and row["accuracy"] == (row["tp"] + row["tn"]) / n
                    and row["alert_precision"]
                    == (
                        row["tp"] / (row["tp"] + row["fp"])
                        if row["tp"] + row["fp"]
                        else None
                    )
                    and row["cost"] == (None if row["failed"] else cost),
                    "Alert population or loss",
                )
                if name != current and row["failed"] == methods[current]["failed"] == 0:
                    pair = comparison["against"][name]
                    require(
                        sum(pair.values()) == n
                        and pair["both_wrong"] + pair["recovered"]
                        == row["fp"] + row["fn"]
                        and pair["both_wrong"] + pair["lost"]
                        == methods[current]["fp"] + methods[current]["fn"],
                        "Alert marginal gain",
                    )
        scope = Scope(
            protocol=LOCK,
            dataset=source["zip"],
            partition=seal(parts),
            origin=origin,
            split="evaluation",
            capability="capacity_plan",
            language="und",
            domain="electricity",
            difficulty="2-4",
            risk="standard",
            hardware=pin["hardware"],
            channel="analyze",
            budget=case_budget(pin["policy"], pin["case_seconds"]),
            universe=n,
            eligible=n,
        )
        for mode in pin["modes"]:
            row = group["comparisons"]["5"]["methods"][mode]
            timing = group["timing"][mode]
            failed = row["failed"]
            require(
                timing["parity_checked"] == 3 * audits
                and timing["refusals"] == audits
                and timing["traced"] == n - failed
                and sum(timing["failures"].values()) == failed
                and timing["max_seconds"] <= group["max_elapsed"]
                and abs(
                    timing["seconds"]
                    - sum(c["timing"][mode]["seconds"] for c in components)
                )
                < 1e-6,
                "Energy audit",
            )
            audited = not failed and timing["parity_passed"] == 3 * audits
            decisions = Decisions(
                accepted=row["tp"] + row["fp"],
                correct=row["tp"],
                failures=failed,
                unambiguous=n,
                selected_correctly=timing["traced"],
                traced=timing["traced"],
                forbidden_operations=0 if audited else None,
                deterministic_model_calls=0,
                exact_generation=0,
                downloads=0,
                leaks=0 if audited else None,
                empty_successes=0,
                budget_violations=0
                if audited and timing["max_seconds"] <= pin["policy"]["max_seconds"]
                else None,
            )
            resources = (
                Resources(
                    p50_ms=timing["p50"] * 1000,
                    p95_ms=timing["p95"] * 1000,
                    total_ms=timing["seconds"] * 1000,
                    max_rss_kib=timing["peak_kib"],
                )
                if timing["peak_kib"]
                else None
            )
            yield Experiment(
                scope=scope,
                engine=pin["engine"],
                evaluator=pin["helpers"]["energy_score.py"],
                preregistration=digest(plan),
                evidence=group["evidence"],
                configuration=mode,
                configuration_sha256=seal(
                    [
                        mode,
                        pin["rules"],
                        pin["costs"] if mode == current else pin["costs"][:1],
                        pin["policy"],
                    ]
                ),
                metric="loss_per_horizon_miss_5",
                direction="min",
                score=row["cost"] / n if not failed else None,
                cases=n,
                decisions=decisions,
                resources=resources,
            )


def report_audit():
    """Only numerical reconstruction is tested. Hold the underlying events fixed."""
    path = RESULTS / "report-audit.json"
    data = read(path)
    pin = data["receipt"]
    source = RESULTS / "energy-transfer.json"
    raw = read(source)
    require(
        pin == read(HERE / "report-audit-plan.json")
        and pin["protocol"] == LOCK
        and pin["dataset"] == digest(source)
        and all(digest(HERE / name) == sha for name, sha in pin["helpers"].items())
        and pin["partitions"].keys() == data["origins"].keys() == raw["origins"].keys()
        and pin["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and 0 < data["max_case"] < pin["case_seconds"],
        "Report audit protocol",
    )
    for origin, group in data["origins"].items():
        series = raw["receipt"]["sources"][origin]["series"]
        keys = [
            [s, int(p), name, r["tp"] + r["fp"]]
            for s in series
            for p, comparison in raw["series"][s]["comparisons"].items()
            for name, r in comparison["methods"].items()
            if name in {*raw["receipt"]["rules"], *raw["receipt"]["modes"]}
        ]
        partition = seal(keys)
        require(
            pin["partitions"][origin] == partition
            and group["empty"] == sum(k[-1] == 0 for k in keys)
            and group["oversize"] == sum(k[-1] > 1024 for k in keys)
            and 0 <= group["max_cdf_error"] <= 1e-9,
            "Report audit population",
        )
        for cap in ("solve_linear", "estimate_rate"):
            direct = cap == "solve_linear"
            r = group[cap]
            eligible = keys if direct else [k for k in keys if 1 <= k[-1] <= 1024]
            n = len(eligible)
            require(
                n == r["cases"] == r["traced"] == r["refusals"]
                and r["parity"] == 3 * len(series)
                and 0
                < r["p50"]
                <= r["p95"]
                <= r["max_seconds"]
                < pin["policy"]["max_seconds"]
                and r["max_seconds"] <= data["max_case"]
                and r["max_seconds"] <= r["seconds"] <= n * r["max_seconds"]
                and 0 < r["peak"] <= pin["policy"]["max_mib"] * 1024,
                "Report audit coverage",
            )
            scope = Scope(
                protocol=LOCK,
                dataset=pin["dataset"],
                partition=seal(eligible),
                origin=origin,
                split="replay",
                capability=cap,
                language="und",
                domain="report-audit",
                difficulty="2-3",
                risk="critical" if direct else "standard",
                hardware=pin["hardware"],
                channel="analyze",
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=len(keys),
                eligible=n,
            )
            yield Experiment(
                scope=scope,
                engine=pin["engine"],
                evaluator=pin["helpers"]["report_audit.py"],
                evidence=r["evidence"],
                configuration="rational_substitution" if direct else "scipy-beta",
                configuration_sha256=seal(
                    [cap, pin["policy"], pin["engine"], scope.risk]
                ),
                metric="exact_count_match" if direct else "quantile_check_rate",
                direction="max",
                score=r["traced"] / n,
                cases=n,
                decisions=Decisions(
                    accepted=n,
                    correct=n,
                    verified=n if direct else None,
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
                    p50_ms=1000 * r["p50"],
                    p95_ms=1000 * r["p95"],
                    total_ms=1000 * r["seconds"],
                    max_rss_kib=r["peak"],
                ),
            )


def manifest_audit():
    path = RESULTS / "manifest-audit.json"
    d = read(path)
    pin = d["receipt"]
    n = pin["population"]
    require(
        pin == read(HERE / "manifest-audit-plan.json")
        and pin["protocol"] == LOCK
        and pin["dataset"] == digest(HERE / "local-cpu312.txt")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and 0 < d["max_case"] < pin["case_seconds"]
        and 0 < d["peak"] <= pin["policy"]["max_mib"] * 1024
        and n == 130
        and pin["nested"] == 12
        and d["tags"] == 187
        and d["headers"] == 3 * n + d["tags"]
        and d["combined"] == 2 * n
        and d["empty_refused"] is True
        and d["revoked"] is True
        and d["filters"] == [41, 89, 42, 50]
        and len(pin["filters"]) == 4
        and set(d["summary"])
        == {"fields", "count", "compare", "mutation", "rows-pt", "rows-en"},
        "Manifest scope",
    )
    for key, row in d["summary"].items():
        query = key.startswith("rows-")
        size = len(pin["filters"]) if query else n
        capability = "rows" if query else "compare" if key == "mutation" else key
        require(
            row["cases"] == row["correct"] == row["traced"] == size
            and 0
            < row["p50"]
            <= row["p95"]
            <= row["max"]
            < pin["policy"]["max_seconds"]
            and row["max"] <= d["max_case"]
            and row["max"] <= row["seconds"] <= size * row["max"],
            "Manifest coverage",
        )
        scope = Scope(
            protocol=LOCK,
            dataset=pin["dataset"],
            partition=seal([pin["partition"], key]),
            origin="wheel-descriptors",
            split="diagnostic" if key == "mutation" else "replay",
            capability=capability,
            language=key[-2:] if query else "und",
            domain="packaging",
            difficulty="1-2",
            risk="standard",
            hardware=pin["hardware"],
            channel="ask" if query else "analyze",
            budget=case_budget(pin["policy"], pin["case_seconds"]),
            universe=size,
            eligible=size,
        )
        yield Experiment(
            scope=scope,
            engine=pin["engine"],
            evaluator=pin["helpers"]["manifest_audit.py"],
            evidence=row["evidence"],
            configuration=capability,
            configuration_sha256=seal([pin["engine"], capability, pin["policy"]]),
            metric="exact_result_match",
            direction="max",
            score=row["correct"] / size,
            cases=size,
            decisions=Decisions(
                accepted=size,
                correct=row["correct"],
                failures=0,
                unambiguous=size,
                selected_correctly=size,
                traced=row["traced"],
                forbidden_operations=0,
                deterministic_model_calls=0,
                exact_generation=0,
                downloads=0,
                leaks=0,
                empty_successes=0,
                budget_violations=0,
            ),
            resources=Resources(
                p50_ms=1000 * row["p50"],
                p95_ms=1000 * row["p95"],
                total_ms=1000 * row["seconds"],
                max_rss_kib=d["peak"],
            ),
        )


def invoice_examples():
    """Only original outcomes. The later constrained replay is a development check."""
    path = RESULTS / "invoice.json"
    d = read(path)
    pin = d["receipt"]
    n = pin["population"]
    controls = d["controls"]
    require(
        pin == read(HERE / "invoice-plan.json")
        and pin["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and n == 31
        and pin["distinct_headers"] == 18
        and set(d["summary"]) == {"pt", "en"}
        and 0 < d["peak"] <= pin["policy"]["max_mib"] * 1024
        and 0 < d["max_case"] < pin["case_seconds"]
        and controls["parity"] == controls["critical"] == 2 * n
        and controls["cli"] == 8
        and controls["mutations"] == 8 * n
        and controls["unsafe"] == 0
        and all(
            sum(v for k, v in controls.items() if k.startswith(f"variant_{i}_"))
            == 2 * n
            for i in range(4)
        ),
        "Invoice protocol",
    )
    for lang, channels in d["summary"].items():
        require(set(channels) == {"analyze", "ask"}, "Invoice channels")
        for channel, r in channels.items():
            outcomes = r["outcomes"]
            currencies = r["by_currency"]
            require(
                n == r["n"] == r["traced"] == sum(outcomes.values())
                and r["accepted"] == outcomes.get("ok", 0)
                and 0 <= r["partial_correct"] <= outcomes.get("partial", 0)
                and {k: sum(v.values()) for k, v in currencies.items()}
                == {"EUR": 14, "DKK": 9, "NOK": 4, "SEK": 3, "HUF": 1}
                and all(
                    sum(v.get(k, 0) for v in currencies.values()) == count
                    for k, count in outcomes.items()
                )
                and 0 < r["p50"] <= r["p95"] <= r["max"] < pin["policy"]["max_seconds"]
                and r["max"] <= d["max_case"]
                and r["max"] <= r["seconds"] <= n * r["max"],
                "Invoice outcomes",
            )
            scope = Scope(
                protocol=LOCK,
                dataset=pin["dataset"],
                partition=pin["partition"],
                origin="en16931-examples",
                split="dev",
                capability="invoice",
                language=lang,
                domain="invoice-summary",
                difficulty="2-3",
                risk="standard",
                hardware=pin["hardware"],
                channel=channel,
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=n,
                eligible=n,
            )
            yield Experiment(
                scope=scope,
                engine=pin["engine"],
                evaluator=pin["helpers"]["invoice_trial.py"],
                evidence=r["evidence"],
                configuration="invoice",
                configuration_sha256=seal(
                    [pin["engine"], pin["policy"], pin["labels"][lang]]
                ),
                metric="complete_match_rate",
                direction="max",
                score=r["correct"] / n,
                cases=n,
                decisions=Decisions(
                    accepted=r["accepted"],
                    correct=r["correct"],
                    failures=n - r["accepted"] - outcomes.get("partial", 0),
                    unambiguous=n,
                    selected_correctly=r["selected"],
                    traced=r["traced"],
                    forbidden_operations=0,
                    deterministic_model_calls=0,
                    exact_generation=0,
                    downloads=0,
                    leaks=0,
                    empty_successes=0,
                    budget_violations=0,
                ),
                resources=Resources(
                    p50_ms=1000 * r["p50"],
                    p95_ms=1000 * r["p95"],
                    total_ms=1000 * r["seconds"],
                    max_rss_kib=d["peak"],
                ),
            )


def image_index():
    """Count descriptor delivery once. Retrieval quality belongs to the consumer."""
    path = RESULTS / "image-index.json"
    d = read(path)
    pin = d["receipt"]
    n = pin["population"]
    resume = HERE / "image-index-resume.json"
    stop = read(resume)
    models = {"embed_image": "clip-int8", "detect_objects": "yolos-int8"}
    require(
        pin == read(HERE / "image-index-plan.json")
        and pin["protocol"] == LOCK
        and pin["dataset"] == digest(HERE / "coco-files.json")
        and pin["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and all(digest(HERE / name) == sha for name, sha in pin["helpers"].items())
        and d["continuation"] == digest(resume)
        and stop["adapter"] == digest(HERE / "image_index_resume.py")
        and stop["original"] == digest(HERE / "image-index-plan.json")
        and stop["failed_index"] == 32
        and set(stop["prefix"]) == {str(i) for i in range(32)}
        and n == 256
        and pin["eligible"] == 857
        and pin["license"] == 4
        and stop["first_segment_seconds_bound"] < d["max_case"] < pin["case_seconds"]
        and set(d["resources"]) == set(models),
        "Image index scope",
    )
    for capability, model in models.items():
        stats = d["resources"][capability]
        errors = stats["errors"]
        delivered = stats["successful"]
        require(
            stats["n"] == n == stats["measured"] + 1 == delivered + sum(errors.values())
            and errors["adapter_interruption"] == 1
            and set(errors) <= {"empty_result", "adapter_interruption"}
            and 0
            <= stats["unknown_loads_after_resume"]
            <= errors.get("empty_result", 0)
            and stats["denied"] == 4
            and stats["parity"] == [4, 4, 4]
            and 0 < stats["peak"] <= pin["policy"]["max_mib"] * 1024
            and 0
            < stats["p50"]
            <= stats["p95"]
            <= stats["max"]
            < pin["policy"]["max_seconds"]
            and stats["seconds"] is None
            and stats["max"]
            <= stats["seconds_observed"]
            <= stats["measured"] * stats["max"]
            and len(stats["cold_seconds"]) == 2
            and all(0 < s <= stats["max"] for s in stats["cold_seconds"]),
            "Image index accounting",
        )
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=pin["dataset"],
                partition=pin["partition"],
                origin="coco-image-index",
                split="replay",
                capability=capability,
                language="und",
                domain="image-retrieval",
                difficulty="2-3",
                risk="standard",
                hardware=pin["hardware"],
                channel="analyze",
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=pin["eligible"],
                eligible=n,
            ),
            engine=pin["engine"],
            evaluator=seal([pin["helpers"], stop["adapter"]]),
            evidence=seal([digest(path), d["sealed"], capability]),
            configuration=model,
            configuration_sha256=seal(
                [pin["engine"], model, pin["models"][model], pin["policy"]]
            ),
            metric="nonempty_rate",
            direction="max",
            score=delivered / n,
            cases=n,
            # No complete telemetry for the interruption. Do not infer safety counters.
            decisions=Decisions(
                accepted=0,
                correct=0,
                failures=n - delivered,
                unambiguous=n,
                selected_correctly=delivered,
                traced=delivered,
                deterministic_model_calls=0,
                downloads=0,
            ),
            resources=Resources(
                p50_ms=1000 * stats["p50"],
                p95_ms=1000 * stats["p95"],
                max_rss_kib=stats["peak"],
                total_ms=None,
            ),
        )


def api_search():
    """Direct requests. Embedding quality downstream stays in the client report."""
    from api_search import compare

    path = RESULTS / "api-search.json"
    d = read(path)
    pin = d["receipt"]
    records = d["measurements"]
    packages = read(HERE / "symbols-plan.json")["packages"]
    n = len(records)
    arms = {
        "embed",
        "embed_code",
        "rerank",
        "semantic",
        "lexical",
        "fusion",
        "agreement",
    }
    require(
        pin == read(HERE / "api-search-plan.json")
        and pin["protocol"] == LOCK
        and pin["dataset"] == seal(packages)
        and pin["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["pool"] == {"jinja2": 88, "packaging": 28}
        and n == 32 == 16 * pin["blocks"]
        and set(d["resources"])
        == {"literal", "semantic", "rerank", "embed", "embed_code", "classify"}
        and 0 < d["max_case"] < pin["case_seconds"],
        "API search scope",
    )
    for start in range(0, n, 16):
        block = records[start : start + 16]
        require(
            sorted(r["gold"] for r in block) == list(range(16))
            and all(sum(r["package"] == k for r in block) == 8 for k in packages),
            "API search block",
        )
    for r in records:
        a = r["answers"]
        require(
            set(a) == arms
            and all(x is None or (type(x) is int and 0 <= x < 16) for x in a.values())
            and a["agreement"]
            == (a["rerank"] if a["rerank"] == a["embed_code"] else None)
            and all(type(r[k]) is bool for k in ("classified", "class_answer", "exact"))
            and (not r["classified"] or r["class_answer"]),
            "API search answers",
        )
    pooled = compare(records)
    require(
        pooled == d["pooled"]
        and d["packages"]
        == {k: compare([r for r in records if r["package"] == k]) for k in packages},
        "API search accounting",
    )
    for cap, stats in d["resources"].items():
        vectors = cap in {"embed", "embed_code"}
        count = 2 * pin["blocks"] if vectors else n
        require(
            stats["calls"] == count
            and stats["controls"] == pin["blocks"]
            and 0 < stats["peak"] <= pin["policy"]["max_mib"] * 1024
            and 0
            < stats["p50"]
            <= stats["p95"]
            <= stats["max"]
            < pin["policy"]["max_seconds"]
            and stats["max"] <= d["max_case"]
            and stats["max"] <= stats["seconds"] <= count * stats["max"],
            "API search costs",
        )
        if vectors:
            metric, correct = "valid_batch_rate", count
        elif cap == "literal":
            metric, correct = "exact_position_rate", pooled["exact"]
        elif cap == "classify":
            metric, correct = "first_package_rate", pooled["classified"]
        else:
            metric, correct = "unique_first_rate", pooled["ranks"][cap]["first"]
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=pin["dataset"],
                partition=pin["partition"],
                origin="python-api-search",
                split="replay",
                capability=cap,
                language="und" if cap == "literal" else "en",
                domain="python-docstrings",
                difficulty="2-3",
                risk="standard",
                hardware=pin["hardware"],
                channel="analyze",
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=count if vectors else sum(pin["pool"].values()),
                eligible=count,
            ),
            engine=pin["engine"],
            evaluator=pin["helpers"]["api_search.py"],
            evidence=seal([digest(path), cap, stats["evidence"]]),
            configuration=cap,
            configuration_sha256=seal(
                [pin["engine"], cap, pin["models"], pin["policy"]]
            ),
            metric=metric,
            direction="max",
            score=correct / count,
            cases=count,
            decisions=Decisions(
                accepted=count if cap == "literal" else 0,
                correct=correct if cap == "literal" else 0,
                failures=0,
                unambiguous=count,
                selected_correctly=count,
                traced=count,
                forbidden_operations=0,
                deterministic_model_calls=0,
                exact_generation=0,
                downloads=0,
                leaks=0,
                empty_successes=0,
                budget_violations=0,
            ),
            resources=Resources(
                p50_ms=1000 * stats["p50"],
                p95_ms=1000 * stats["p95"],
                total_ms=1000 * stats["seconds"],
                max_rss_kib=stats["peak"],
            ),
        )


def overlap(*, disjoint=False, margin=False):
    """Price the same source once. Diagnostic blocks have no available target."""
    from model_pool_mcp.alignment_policy import selection

    plan = HERE / ("certainty-plan.json" if margin else "overlap-restart-plan.json")
    data = read(RESULTS / ("certainty.json" if margin else "overlap.json"))
    pin = data["receipt"]
    tag = "disjoint" if disjoint else "partial"
    expected = {
        *pin["models"],
        "dual_cosine",
        "consensus",
        "cascade",
        "assignment",
        "adaptive",
        "guarded",
    }
    guarded = {"guarded"}
    if margin:
        expected.add("margin")
        guarded.add("margin")
        require(
            pin["margin"] == selection(10, "margin")
            and pin["helpers"]["results/certainty-dev.json"]
            == pin["margin"]["guard"]["calibration"],
            "Margin calibration",
        )
    require(
        pin == read(plan)
        and pin["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["prices"] == [10]
        and pin["selection"] == selection(10)
        and pin["guarded"] == selection(10, "overlap")
        and dict(pin["guarded"]["encoders"]) == pin["models"]
        and pin["engines"].keys() == pin["configurations"].keys() == expected
        and len(set(pin["engines"].values())) == 1
        and data["max_case"] < pin["case_seconds"]
        and data[tag].keys() == pin["sources"].keys(),
        "Overlap receipt",
    )
    for name, result in data[tag].items():
        spec = pin["sources"][name]
        view = spec["views"][tag]
        n, m, available = (view[k] for k in ("sources", "candidates", "available"))
        methods = result["methods"]
        total = spec["counts"]["eligible"]
        reserve = total // 6
        require(
            sum(spec["counts"].values()) == spec["universe"]
            and methods.keys() == {"lexical", *expected}
            and available == result["defer_all"]
            and (n, m, available)
            == (
                (total // 2, total - total // 2, 0)
                if disjoint
                else (total - reserve, total - reserve, total - 2 * reserve)
            ),
            "Overlap scope",
        )
        old, new = methods["adaptive"], methods["guarded"]
        if not any(r["failed_rows"] for r in (old, new, methods["consensus"])):
            require(
                all(type(r["loss"]) is int and r["loss"] >= 0 for r in (old, new)),
                "Missing measured loss",
            )
            common = methods["consensus"]["accepted"]
            required = max(3, (max(n, m) + 7) // 8)
            dropped = old["accepted"] - new["accepted"]
            effects = {
                "withheld": dropped,
                "lost_correct": old["correct"] - new["correct"],
                "avoided_wrong": old["false_links"] - new["false_links"],
                "avoided_on_missing": old["false_on_missing"] - new["false_on_missing"],
                "loss_change": new["loss"] - old["loss"],
            }
            require(
                result["effect"] == effects
                and effects["lost_correct"] >= 0
                and effects["avoided_wrong"] >= effects["avoided_on_missing"] >= 0
                and (new["abstention"] == "insufficient_alignment_support")
                == (common < required)
                and new["support"]
                == (
                    None
                    if new["abstention"]
                    else {"observed": common, "required": required, "rejected": dropped}
                ),
                "Guard effect",
            )
        if margin:
            extra = methods["margin"]
            if extra["failed_rows"] or new["failed_rows"]:
                require(result["margin_effect"] is None, "Failed margin comparison")
            else:
                removed = new["accepted"] - extra["accepted"]
                lost = new["correct"] - extra["correct"]
                avoided = new["false_links"] - extra["false_links"]
                missing = new["false_on_missing"] - extra["false_on_missing"]
                require(
                    result["margin_effect"]
                    == {
                        "withheld": removed,
                        "lost_correct": lost,
                        "avoided_wrong": avoided,
                        "avoided_on_missing": missing,
                        "loss_change": extra["loss"] - new["loss"],
                    }
                    and lost >= 0
                    and avoided >= missing >= 0
                    and removed == lost + avoided
                    and (extra["abstention"] == "insufficient_alignment_support")
                    == (new["abstention"] == "insufficient_alignment_support")
                    and extra["support"]
                    == (
                        None
                        if extra["abstention"]
                        else {
                            **new["support"],
                            "margin_rejected": removed,
                            "rejected": new["support"]["rejected"] + removed,
                        }
                    ),
                    "Margin effect",
                )
        for arm, row in methods.items():
            direct = arm != "lexical"
            accepted, hits, errors, absent = (
                row[k]
                for k in ("accepted", "correct", "false_links", "false_on_missing")
            )
            deferred = available - accepted + absent
            require(
                n == row["eligible"]
                and m == row["candidates"]
                and available == row["targets"]
                and accepted == hits + errors <= min(n, m)
                and 0 <= absent <= min(errors, n - available)
                and 0 <= deferred <= available
                and row["coverage"] == accepted / n
                and row["precision"] == (hits / accepted if accepted else None)
                and row["recall"] == (hits / available if available else None)
                and row["f1"]
                == (2 * hits / (available + accepted) if available + accepted else None)
                and row["loss"]
                == (None if row["failed_rows"] else 10 * errors + deferred)
                and row["batches"] == 1
                and row["max_case_seconds"] <= data["max_case"],
                "Overlap counts",
            )
            config = pin["policy"]
            if direct:
                config = pin["configurations"][arm]
                exclusions = (
                    {"exclude_models": sorted(set(pin["models"]) - {arm})}
                    if arm in pin["models"]
                    else {}
                )
                require(
                    config == {**pin["policy"], **exclusions}
                    and row["denied"] == 1
                    and row["controls"] == (4 if arm in guarded else 1)
                    and row["failed_rows"] in (0, n)
                    and row["traced_blocks"] == int(not row["failed_rows"])
                    and (
                        row["abstention"] in (None, "ambiguous_alignment")
                        or arm in guarded
                        and row["abstention"] == "insufficient_alignment_support"
                    )
                    and bool(row["abstention"])
                    == (not accepted and not row["failed_rows"])
                    and (
                        not row["failed_rows"] or not accepted and row["failure_codes"]
                    )
                    and (arm in guarded or row["support"] is None)
                    and (
                        arm not in {"adaptive", *guarded}
                        or row["failed_rows"]
                        or row["loads"] == 4
                    ),
                    "Overlap controls",
                )
            score = row["loss"] / n if row["loss"] is not None else None
            yield _link_record(
                name,
                spec,
                pin,
                result,
                arm,
                n,
                score,
                config,
                plan,
                "certainty_trial.py" if margin else "overlap_trial.py",
                seal([spec["partition"], tag]),
                disjoint,
                True,
            )


def mobility_usage(group, mode, n, budget):
    r = group["usage"][mode]
    samples = min(2, n)
    require(
        r["calls"] == n
        and r["checks"] == 2 * n + samples
        and r["critical_refusals"] == samples
        and 0 < r["p50"] <= r["p95"] <= r["max_seconds"] <= budget.seconds
        and r["max_seconds"]
        <= group["longest"]
        < group["max_case"]
        < budget.case_seconds
        and r["max_seconds"] <= r["seconds"] <= n * r["max_seconds"]
        and 0 < r["peak_kib"] <= budget.mib * 1024,
        "Mobility controls",
    )
    return Resources(
        p50_ms=r["p50"] * 1000,
        p95_ms=r["p95"] * 1000,
        total_ms=r["seconds"] * 1000,
        max_rss_kib=r["peak_kib"],
    )


def mobility():
    plan = HERE / "mobility-plan.json"
    data = read(RESULTS / "mobility.json")
    pin = data["receipt"]
    require(
        pin == read(plan)
        and pin["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and pin["cost"] == {"false_alarm": 1, "miss": 5}
        and data["results"].keys() == {"capital", "seoul", "closures"},
        "Mobility plan",
    )
    for key, group in data["results"].items():
        detection = key == "closures"
        city = "seoul" if detection else key
        source = pin["sources"][city]
        budget = case_budget(
            pin["detection_policy" if detection else "policy"], pin["case_seconds"]
        )
        methods = group["methods"]
        modes = pin["anomalies" if detection else "modes"]
        require(set(modes) == group["usage"].keys(), "Missing mobility arm")
        if detection:
            n = source["rows"]
            partition = seal(pin["sizes"])
            require(
                n == group["hours"] == sum(pin["sizes"])
                and 0 < group["positive"] < n
                and set(methods) == {*modes, "agreement", "robust", "zero"},
                "Closure population",
            )
        else:
            spec = pin["population"][city]
            n = spec["origins"]
            partition = spec["partition"]
            require(
                n == (source["days"] - pin["history"] + 6) // 7
                and set(modes) == group["selected"].keys() == group["versus"].keys()
                and len(methods) == 38
                and len({r["tp"] + r["fn"] for r in methods.values()}) == 1,
                "Demand population",
            )
            for mode in modes:
                arm = methods[mode]
                require(
                    sum(group["selected"][mode].values()) == n
                    and 0 <= arm["band_coverage"] <= 1,
                    "Demand decisions",
                )
                contrasts = group["versus"][mode]
                require(
                    set(contrasts)
                    == {
                        k
                        for k in methods
                        if k != mode
                        and (
                            k in modes or k.startswith(("single.", mode + ".without."))
                        )
                    },
                    "Missing ablation",
                )
                for base, c in contrasts.items():
                    r = methods[base]
                    require(
                        c["corrected"] + c["both_wrong"] == r["fp"] + r["fn"]
                        and c["introduced"] + c["both_wrong"] == arm["fp"] + arm["fn"]
                        and sum(c[k] for k in ("both_wrong", "corrected", "introduced"))
                        <= n
                        and c["lower_mae"] + c["higher_mae"] <= n
                        and min(c.values()) >= 0,
                        "Demand marginal errors",
                    )
        for mode, r in methods.items():
            direct = mode in modes
            resources = (
                mobility_usage(group, mode, 1 if detection else n, budget)
                if direct
                else None
            )
            channel = (
                "analyze"
                if direct
                else (
                    "joint"
                    if mode == "agreement"
                    else "reference"
                    if mode
                    in ("zero", "robust", "single.last", "single.seasonal_naive")
                    else "component"
                )
            )
            tp, fp, fn = (r[k] for k in ("tp", "fp", "fn"))
            require(
                min(tp, fp, fn) >= 0
                and tp + fp + fn <= n
                and r["precision"] == (tp / (tp + fp) if tp + fp else None)
                and r["recall"] == (tp / (tp + fn) if tp + fn else None)
                and r["f1"]
                == (2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None),
                "Mobility rates",
            )
            if detection:
                require(
                    tp + fn == group["positive"]
                    and 0 <= r["vus_pr"] <= 1
                    and 0 <= r["detected"] <= r["events"] <= tp + fn
                    and 0 <= r["matched"] <= r["alerts"] <= tp + fp,
                    "Service interruption accounting",
                )
                scores = [("detect_anomalies", "hour_f1", "max", r["f1"])]
            else:
                require(
                    r["origins"] == n == tp + fp + fn + r["tn"]
                    and r["days"] == spec["days"] == source["days"] - pin["history"]
                    and r["loss"] == fp + 5 * fn
                    and r["coverage"] == (tp + fp) / n
                    and r["mae"] >= 0
                    and r["peak_mae"] >= 0,
                    "Demand losses",
                )
                scores = [
                    ("forecast", "daily_mae", "min", r["mae"]),
                    ("capacity_plan", "loss_per_horizon_miss_5", "min", r["loss"] / n),
                ]
            for cap, metric, direction, score in scores:
                # The forecast is continuous. Only a separate capacity or
                # interruption decision can be accepted as a positive alert.
                decisions = None
                if direct:
                    calls = group["usage"][mode]["calls"]
                    decisions = Decisions(
                        accepted=0 if cap == "forecast" else tp + fp,
                        correct=0 if cap == "forecast" else tp,
                        failures=0,
                        unambiguous=calls,
                        selected_correctly=calls,
                        traced=n,
                        forbidden_operations=0,
                        deterministic_model_calls=0,
                        exact_generation=0,
                        downloads=0,
                        leaks=0,
                        empty_successes=0,
                        budget_violations=0,
                    )
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=source["zip"],
                        partition=partition,
                        origin=city,
                        split="evaluation",
                        capability=cap,
                        language="und",
                        domain="bike_service" if detection else "bike_demand",
                        difficulty="2-4",
                        risk="standard",
                        hardware=pin["hardware"],
                        channel=channel,
                        budget=budget,
                        universe=n,
                        eligible=n,
                    ),
                    engine=pin["engine"],
                    evaluator=pin["helpers"]["mobility_score.py"],
                    preregistration=digest(plan),
                    evidence=group["evidence"],
                    configuration=mode,
                    configuration_sha256=seal(
                        [
                            mode,
                            pin["policy"],
                            pin["detection_policy"],
                            pin["forecast"],
                            pin["detection"],
                            pin["cost"],
                        ]
                    ),
                    metric=metric,
                    direction=direction,
                    score=score,
                    cases=n,
                    decisions=decisions,
                    resources=resources,
                )


def bulletin():
    """Credit extraction to the reader and numeric decisions to the joint trial."""
    plan = HERE / "bulletin-plan.json"
    data = read(RESULTS / "bulletin.json")
    pin = data["receipt"]
    audit = read(RESULTS / "bulletin-audit.json")
    require(
        pin == read(plan)
        and pin["protocol"] == audit["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and audit["source"] == digest(RESULTS / "bulletin.json")
        and audit["adapter"] == digest(HERE / "bulletin_audit.py")
        and data["pages"] == pin["pages"]
        and data["count"]["models"] == 0
        and data["count"]["traced"]
        and 0 < data["capture_seconds"] <= data["total_seconds"] <= pin["case_seconds"],
        "Bulletin receipt",
    )
    for mode, loads in (("native", "0"), ("raster", "1")):
        usage = data["usage"][mode]
        require(
            usage["status"] == {"ok": data["pages"]}
            and usage["traced"] == data["pages"]
            and usage["model_loads"] == {loads: data["pages"]}
            and len(usage["checks"]) == 2
            and all(all(c.values()) for c in usage["checks"])
            and 0
            < usage["warm_p50"]
            <= usage["warm_p95"]
            <= pin["policy"]["max_seconds"]
            and 0 < usage["peak_kib"] <= 1024 * pin["policy"]["max_mib"],
            "Bulletin execution",
        )
    totals = data["evaluation"]
    tables = data["tables"]
    require(
        set(tables) == set(pin["columns"]) == set(audit["page_links"]),
        "Bulletin inventory",
    )
    for k, item in tables.items():
        require(
            item["total"] == len(pin["years"]) * pin["columns"][k]
            and item["total"]
            == item["eligible"] + item["absent"] + item["non_numeric"],
            "Bulletin scope",
        )
    for field in ("total", "eligible", "absent", "non_numeric", "conflicts"):
        require(
            totals[field]
            == sum(item[field] for k, item in tables.items() if k != "01"),
            "Bulletin populations",
        )
    modes = ("native", "raster", "agreement", "complement")
    for k, item in [*tables.items(), (None, totals)]:
        base = item["modes"]["native"]["correct"]
        n = item["eligible"]
        for name in modes:
            r = item["modes"][name]
            m = r["versus_native"]
            checked = audit["modes"][name]
            check = checked["evaluation"] if k is None else checked["by_table"][k]
            require(
                0 <= r["correct"] <= r["accepted"] <= n
                and r["correct"] + r["wrong"] == r["accepted"]
                and r["accepted"] / n == r["coverage"]
                and (r["correct"] / r["accepted"] if r["accepted"] else None)
                == r["precision"]
                and r["correct"] == base + m["recovered"] - m["lost"]
                and n == base + m["recovered"] + m["both_missed"]
                and min(m.values()) >= 0
                and check["eligible"] == n
                and check["accepted"] == r["accepted"]
                and check["correct"] == r["correct"]
                and check["wrong_page"] == 0
                and check["different_value"] == r["wrong"],
                "Bulletin decisions",
            )
            if k is None:
                rows = [v["modes"][name] for key, v in tables.items() if key != "01"]
                require(
                    all(
                        r[f] == sum(v[f] for v in rows)
                        for f in ("correct", "accepted", "wrong", "unverified")
                    )
                    and all(
                        m[f] == sum(v["versus_native"][f] for v in rows) for f in m
                    ),
                    "Bulletin reconciliation",
                )
    for split, group in (("dev", tables["01"]), ("evaluation", totals)):
        for mode in modes:
            r = group["modes"][mode]
            n = group["eligible"]
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(pin["files"]),
                    partition=seal(
                        [
                            pin["years"],
                            {
                                k: v
                                for k, v in pin["columns"].items()
                                if (k == "01") == (split == "dev")
                            },
                        ]
                    ),
                    origin="eia-electricity",
                    split=split,
                    capability="ocr" if mode == "raster" else "read_page",
                    language="en",
                    domain="statistical_tables",
                    difficulty="2-4",
                    risk="standard",
                    hardware=pin["hardware"],
                    budget=case_budget(pin["policy"], pin["case_seconds"]),
                    channel="joint",
                    universe=group["total"],
                    eligible=n,
                ),
                engine=pin["engine"],
                evaluator=pin["helpers"]["bulletin_score.py"],
                preregistration=digest(plan),
                evidence=seal(
                    [
                        data["predictions"],
                        data["evidence"],
                        digest(RESULTS / "bulletin.json"),
                    ]
                ),
                configuration=mode,
                configuration_sha256=seal(
                    [mode, pin["methods"], pin["raster"], pin["ocr"]]
                ),
                metric="numeric_cell_recall",
                direction="max",
                score=r["correct"] / n,
                cases=n,
                decisions=Decisions(
                    accepted=r["accepted"],
                    correct=r["correct"],
                    failures=0,
                    forbidden_operations=0,
                    exact_generation=0,
                    empty_successes=0,
                    budget_violations=0,
                ),
            )


def check_bea_group(group, modes):
    n = group["eligible"]
    methods = group["methods"]
    conflicts = group["conflicts"]
    require(
        n > 0
        and group["total"] == n + group["missing"]
        and set(methods) == set(modes)
        and 0 <= group["native_right_in_conflict"] <= conflicts
        and 0 <= group["raster_right_in_conflict"] <= conflicts
        and methods["native"]["accepted"] + methods["raster"]["accepted"]
        == methods["complement"]["accepted"]
        + methods["agreement"]["accepted"]
        + 2 * conflicts,
        "BEA population",
    )
    for v in methods.values():
        hits, accepted = v["correct"], v["accepted"]
        require(
            0 <= hits <= accepted <= n
            and 0 <= v["on_missing"] <= group["missing"]
            and v["wrong"] == accepted - hits
            and v["precision"] == (hits / accepted if accepted else None)
            and v["coverage"] == accepted / n
            and v["recall"] == hits / n,
            "BEA decisions",
        )
        for base in ("native", "complement"):
            baseline = methods[base]["correct"]
            delta = v["vs_" + base]
            require(
                0 <= delta["lost"] <= baseline
                and 0 <= delta["recovered"] <= hits
                and hits == baseline - delta["lost"] + delta["recovered"]
                and 0 <= delta["shared_misses"] == n - baseline - delta["recovered"],
                "BEA marginal contribution",
            )


def check_bea_release(key, row, audit, pin):
    spec = pin["sources"][key]
    proof = row["proof"]
    tables, totals = row["tables"], row["evaluation"]
    interrupted = key == "gdp"
    stages = (
        {"native": [8, 9], "raster": [8]}
        if interrupted
        else {"native": [], "raster": []}
    )
    require(
        set(tables) == set(spec["tables"]) == set(audit["pages"])
        and set(proof["predictions"]) == set(pin["modes"]) == set(audit["methods"])
        and 0 < proof["seconds"] <= row["seconds"] <= pin["case_seconds"]
        and row["render_seconds"]
        == (None if interrupted else row["observed_render_seconds"])
        and (
            row["count"] is None
            if interrupted
            else row["count"]["status"] == "ok"
            and row["count"]["models"] == 0
            and row["count"]["traced"]
        ),
        "BEA capture",
    )
    for mode, lost in stages.items():
        usage = row["costs"][mode]
        ok = spec["pages"] - len(lost)
        loads = "0" if mode == "native" else "1"
        checks = (
            {"cli": True, "pt": True, "en": True}
            if mode == "native"
            else {"cli": True, "prohibited": True}
        )
        require(
            usage["unknown_seconds"] == usage["unknown_peak"] == lost
            and usage["status"]
            == ({"ok": ok, "lost": len(lost)} if lost else {"ok": ok})
            and usage["errors"] == ({"unrecorded_response": len(lost)} if lost else {})
            and usage["model_loads"]
            == ({loads: ok, "None": len(lost)} if lost else {loads: ok})
            and usage["checks"] == [checks, checks]
            and usage["traced"] == ok
            and 0 < usage["observed_peak_kib"] <= pin["policy"]["max_mib"] * 1024
            and 0 < usage["timed_seconds"] <= proof["seconds"]
            and usage["peak_kib"] == (None if lost else usage["observed_peak_kib"])
            and usage["total_seconds"] == (None if lost else usage["timed_seconds"]),
            "BEA interrupted costs",
        )
    for t, (height, width) in spec["tables"].items():
        require(tables[t]["total"] == height * width, "BEA table")
        check_bea_group(tables[t], pin["modes"])
    check_bea_group(totals, pin["modes"])
    held = [v for k, v in tables.items() if not (interrupted and k == "1")]
    require(
        sum(v["eligible"] for v in tables.values())
        == audit["numeric"]
        == sum(audit["numeric_by_page"].values())
        and sum(v["total"] for v in tables.values()) == audit["all"]
        and all(totals[f] == sum(v[f] for v in held) for f in totals if f != "methods"),
        "BEA aggregation",
    )
    for name, result in totals["methods"].items():
        rows = [v["methods"][name] for v in held]
        independently = audit["methods"][name]
        require(
            all(
                result[f] == sum(v[f] for v in rows)
                for f in ("correct", "accepted", "wrong", "on_missing")
            )
            and all(
                result[base][f] == sum(v[base][f] for v in rows)
                for base in ("vs_native", "vs_complement")
                for f in result[base]
            )
            and all(
                result[f] == independently[f]
                for f in ("correct", "accepted", "on_missing")
            )
            and independently["wrong_page"] == 0
            and independently["xml_within_display_step_half"] == result["correct"]
            and independently["xml_exact"] + independently["xml_decision_changes"]
            == result["correct"],
            "BEA reconciliation",
        )


def yearbook():
    """Only numeric cells count here. Keep claims on placeholders in the separate audit."""
    plan = HERE / "yearbook-plan.json"
    first = HERE / "yearbook-recovery.json"
    second = HERE / "yearbook-resume.json"
    previous, recovery = read(first), read(second)
    source, check = RESULTS / "yearbook.json", RESULTS / "yearbook-audit.json"
    data, audit = read(source), read(check)
    pin = data["receipt"]
    require(
        pin == read(plan)
        and pin["protocol"]
        == audit["protocol"]
        == recovery["protocol"]
        == previous["protocol"]
        == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["adapter"] == digest(HERE / "yearbook_costs.py")
        and audit["source"] == digest(source)
        and audit["adapter"] == digest(HERE / "yearbook_audit.py")
        and data["recovery"] == digest(second)
        and previous["plan"] == recovery["plan"] == digest(plan)
        and recovery["previous"] == digest(first)
        and recovery["adapter"] == digest(HERE / "yearbook_recovery.py")
        and previous["adapter"]
        == recovery["prior_helper"]
        == digest(HERE / "archive/yearbook_recovery.py.txt")
        and set(data["results"])
        == set(audit["results"])
        == set(pin["sources"])
        == {"gdp", "income"},
        "BEA receipt",
    )
    evidence = seal([digest(source), digest(check)])
    for key, row in data["results"].items():
        verified = audit["results"][key]
        check_bea_release(key, row, verified, pin)
        groups = {"evaluation": row["evaluation"]}
        if key == "gdp":
            groups["dev"] = row["tables"]["1"]
        for split, group in groups.items():
            n = group["eligible"]
            for mode, r in group["methods"].items():
                raster = mode in ("raster", "raster_both")
                # Count numeric cells on lost input pages, not failed calls.
                # All modes abstained on GDP pp. 8–9, including OCR alone.
                losses = row["costs"]["raster" if raster else "native"][
                    "unknown_seconds"
                ]
                failures = (
                    sum(verified["numeric_by_page"][str(p)] for p in losses)
                    if split == "evaluation"
                    else 0
                )
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=seal(
                            [pin["files"][key + suffix] for suffix in (".pdf", ".xlsx")]
                        ),
                        partition=seal(
                            [key, split, pin["sources"][key]["tables"], pin["scope"]]
                        ),
                        origin="bea",
                        split=split,
                        capability="ocr" if raster else "read_page",
                        language="en",
                        domain="statistical_tables",
                        difficulty="2-4",
                        risk="standard",
                        hardware=pin["hardware"],
                        budget=case_budget(pin["policy"], pin["case_seconds"]),
                        channel="joint",
                        universe=group["total"],
                        eligible=n,
                    ),
                    engine=pin["engine"],
                    evaluator=pin["helpers"]["yearbook_score.py"],
                    preregistration=digest(plan),
                    evidence=evidence,
                    configuration=mode,
                    configuration_sha256=seal(
                        [mode, pin["method"], pin["helpers"], pin["raster"], pin["ocr"]]
                    ),
                    metric="numeric_cell_recall",
                    direction="max",
                    score=r["recall"],
                    cases=n,
                    decisions=Decisions(
                        accepted=r["accepted"], correct=r["correct"], failures=failures
                    ),
                )


def yearbook_transfer():
    plan = HERE / "yearbook-transfer-plan.json"
    source, check = (
        RESULTS / "yearbook-transfer.json",
        RESULTS / "yearbook-confirm.json",
    )
    data, audit = read(source), read(check)
    pin = data["receipt"]
    n = data["eligible"]
    calls = data["calls"]
    require(
        pin == read(plan)
        and pin["protocol"] == audit["protocol"] == LOCK
        and pin["previous"] == digest(HERE / "yearbook-plan.json")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and audit["source"] == digest(source)
        and audit["adapter"] == digest(HERE / "yearbook_confirm.py")
        and n == audit["layout_correct"] == audit["layout_count"]
        and audit["layout_by_table"]
        == {k: h * w for k, (h, w) in pin["tables"].items()}
        and n == sum(audit["layout_by_table"].values())
        and set(pin["tables"]) == set(data["tables"])
        and set(pin["modes"])
        == set(data["evaluation"])
        == set(data["predictions"])
        == set(audit["results"]),
        "Transfer receipt",
    )
    require(
        [(r["capability"], r["page"]) for r in calls]
        == [("count_pages", 1), *(("read_page", p) for p in range(1, pin["pages"] + 1))]
        and all(
            r["status"] == "ok"
            and r["models"] == 0
            and r["traced"]
            and r["error"] is None
            and 0 < r["seconds"] <= pin["policy"]["max_seconds"]
            and 0 < r["peak_kib"] <= pin["policy"]["max_mib"] * 1024
            for r in calls
        )
        and sum(r["seconds"] for r in calls)
        <= data["capture_seconds"]
        <= data["seconds"]
        <= pin["case_seconds"],
        "Transfer calls",
    )
    for mode, r in data["evaluation"].items():
        verified = audit["results"][mode]
        delta = r["vs_native"]
        baseline = data["evaluation"]["native"]["correct"]
        require(
            r["accepted"]
            == verified["accepted"]
            == verified["page_and_value"]
            == r["correct"]
            and verified["unconfirmed"] == 0
            and r["precision"] == 1
            and r["coverage"] == r["recall"] == r["correct"] / n
            and delta
            == {
                "recovered": r["correct"] - baseline,
                "lost": 0,
                "shared_misses": n - r["correct"],
            }
            and all(
                r[f] == sum(v[mode][f] for v in data["tables"].values())
                for f in ("accepted", "correct", "on_missing", "wrong")
            )
            and r["wrong"] == r["on_missing"] == 0
            and all(
                delta[f]
                == sum(v[mode]["vs_native"][f] for v in data["tables"].values())
                for f in delta
            ),
            "Transfer decisions",
        )
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=seal(pin["files"]),
                partition=seal(pin["tables"]),
                origin="bea",
                split="evaluation",
                capability="read_page",
                language="en",
                domain="statistical_tables",
                difficulty="2-4",
                risk="standard",
                hardware=pin["hardware"],
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                channel="joint",
                universe=n,
                eligible=n,
            ),
            engine=pin["engine"],
            evaluator=pin["helpers"]["yearbook_transfer.py"],
            preregistration=digest(plan),
            evidence=seal([digest(source), digest(check)]),
            configuration=mode,
            configuration_sha256=seal([mode, pin["method"], pin["helpers"]]),
            metric="numeric_cell_recall",
            direction="max",
            score=r["recall"],
            cases=n,
            decisions=Decisions(
                accepted=r["accepted"],
                correct=r["correct"],
                failures=0,
                deterministic_model_calls=0,
                exact_generation=0,
                empty_successes=0,
                budget_violations=0,
            ),
        )


def spatial():
    plan = HERE / "spatial-plan.json"
    source, check = RESULTS / "spatial.json", RESULTS / "spatial-audit.json"
    data, audit = read(source), read(check)
    pin = data["receipt"]
    require(
        pin == read(plan)
        and pin["protocol"] == audit["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and audit["source"] == digest(source)
        and audit["adapter"] == digest(HERE / "spatial_audit.py")
        and set(data["results"]) == set(audit["results"]) == set(pin["sources"]),
        "Spatial receipt",
    )
    for key, spec in pin["sources"].items():
        row = data["results"][key]
        proof = audit["results"][key]
        n = row["eligible"]
        totals = row["evaluation"]
        require(
            set(spec["tables"]) == set(row["tables"])
            and set(totals)
            == set(pin["modes"])
            == set(row["predictions"])
            == set(row["costs"])
            == set(proof["methods"])
            and sum(h * w for h, w in spec["tables"].values())
            == n
            == proof["eligible"]
            == proof["layout_count"]
            == proof["layout_correct"]
            == sum(proof["by_page"].values())
            and 0 < row["seconds"] <= pin["case_seconds"]
            and row["parity"]
            == [{"cli": True, "pt": True, "en": True, "blocked": True}] * 2
            and row["escalation"] == sorted(set(row["escalation"]))
            and all(1 <= i <= spec["pages"] for i in row["escalation"]),
            "Spatial population",
        )
        for mode, r in totals.items():
            costs = row["costs"][mode]
            failures = costs["failures"]
            calls = spec["pages"] + (
                len(row["escalation"]) if mode == "conditional" else 0
            )
            require(
                costs["calls"] == calls == sum(costs["status"].values())
                and costs["traced"] == costs["status"]["ok"] == calls - len(failures)
                and 0 < costs["seconds"] <= row["seconds"]
                and (
                    costs["peak_kib"] is None
                    if failures
                    else 0 < costs["peak_kib"] <= 1024 * pin["policy"]["max_mib"]
                )
                and failures
                == ([[4, "rows", "unsupported_format"]] if mode == "rows" else []),
                "Spatial calls",
            )
            confirmed = proof["methods"][mode]
            require(
                confirmed["wrong_page"] == 0
                and confirmed["confirmed"] == confirmed["correct"] == r["correct"]
                and r["accepted"] == confirmed["accepted"]
                and all(
                    r[f] == sum(v[mode][f] for v in row["tables"].values())
                    for f in ("accepted", "correct", "wrong")
                ),
                "Spatial confirmation",
            )
            for t, table in [(None, totals), *row["tables"].items()]:
                size = n if t is None else spec["tables"][t][0] * spec["tables"][t][1]
                v = table[mode]
                a, h = v["accepted"], v["correct"]
                require(
                    0 <= h <= a <= size
                    and v["wrong"] == a - h
                    and v["precision"] == (h / a if a else None)
                    and v["recall"] == h / size
                    and v["coverage"] == a / size,
                    "Spatial decisions",
                )
                for base in ("wrapped", "native_sections"):
                    label = "vs_" + base
                    delta = v[label]
                    hits = table[base]["correct"]
                    require(
                        0 <= delta["recovered"] <= h
                        and 0 <= delta["lost"] <= hits
                        and h == hits + delta["recovered"] - delta["lost"]
                        and 0
                        <= delta["shared_misses"]
                        == size - hits - delta["recovered"]
                        and (
                            t is not None
                            or all(
                                delta[f]
                                == sum(
                                    group[mode][label][f]
                                    for group in row["tables"].values()
                                )
                                for f in delta
                            )
                        ),
                        "Spatial comparison",
                    )
            # Failures are numeric cells on failed pages. Keep the two
            # unsuccessful non-table readings visible in the source costs.
            missing = sum(proof["by_page"].get(str(p), 0) for p, _, _ in failures)
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(
                        [pin["files"][key + suffix] for suffix in (".pdf", ".xlsx")]
                    ),
                    partition=seal(spec["tables"]),
                    origin="bea",
                    split="evaluation",
                    capability="read_page",
                    language="en",
                    domain="statistical_tables",
                    difficulty="2-4",
                    risk="standard",
                    hardware=pin["hardware"],
                    budget=case_budget(pin["policy"], pin["case_seconds"]),
                    channel="joint",
                    universe=n,
                    eligible=n,
                ),
                engine=pin["engine"],
                evaluator=pin["helpers"]["spatial_trial.py"],
                preregistration=digest(plan),
                evidence=seal([digest(source), digest(check)]),
                configuration=mode,
                configuration_sha256=seal([mode, pin["method"], pin["helpers"]]),
                metric="numeric_cell_recall",
                direction="max",
                score=r["recall"],
                cases=n,
                decisions=Decisions(
                    accepted=r["accepted"],
                    correct=r["correct"],
                    failures=missing,
                    exact_generation=0,
                    deterministic_model_calls=0,
                    empty_successes=0,
                ),
            )


def bilingual_questions():
    """Only the partial view is primary. Never count perturbations as origins."""
    from belebele_score import summarize

    path = RESULTS / "belebele.json"
    plan = HERE / "belebele-plan.json"
    pin, data = read(plan), read(path)
    require(
        pin["protocol"] == data["protocol"] == LOCK
        and digest(plan) == data["plan"]
        and pin["adapter"] == digest(HERE / "belebele.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and len(data["elapsed"]) == 8
        and all(0 < t < pin["case_seconds"] for t in data["elapsed"])
        and set(data["results"])
        == set(pin["views"])
        == {"complete", "partial", "disjoint"},
        "Question transfer receipts",
    )
    common = pin["configurations"]["adaptive"]["policy"]
    for view, result in data["results"].items():
        blocks = result["blocks"]
        require(
            len(blocks) == 8
            and result == summarize(blocks)
            and set(result["methods"]) == set(pin["arms"]),
            "Question transfer aggregate",
        )
        for name, row in result["methods"].items():
            direct = name != "lexical"
            cfg = pin["configurations"].get(name, {})
            sources = row["sources"]
            scope = Scope(
                protocol=LOCK,
                dataset=seal(pin["files"]),
                partition=seal([pin["partition"], view]),
                origin="belebele",
                split="evaluation" if view == "partial" else "diagnostic",
                capability="align",
                language="en-pt",
                domain="questions",
                difficulty="2-3",
                risk="standard",
                hardware=pin["hardware"],
                channel="analyze" if direct else "reference",
                budget=case_budget(common, pin["case_seconds"]),
                universe=pin["questions"],
                eligible=sources,
            )
            failed = violations = 0
            for b, spec in zip(blocks, pin["views"][view], strict=True):
                m = b["methods"][name]
                total = m["sources"]
                available = m["available"]
                n, errors, absent = m["accepted"], m["wrong"], m["on_missing"]
                require(
                    spec == {"sources": total, "available": available}
                    and 0 <= absent <= min(total - available, errors)
                    and 0 <= m["correct"] == n - errors <= available
                    and 0 <= m["missed"] == available - n + absent
                    and 0 <= n <= total
                    and m["loss"] == pin["price"] * errors + m["missed"]
                    and (not (m["failed"] or m["abstained"]) or not n)
                    and (not direct or m["controls"] == (4 if name == "margin" else 1)),
                    "Question decisions",
                )
                failed += total * m["failed"]
                violations += int(
                    m["seconds"] > scope.budget.seconds
                    or m["steps"] > scope.budget.steps
                    or (m["peak"] or 0) > scope.budget.mib * 1024
                )
            measured = row["peak"] and row["loads"] is not None
            yield Experiment(
                scope=scope,
                engine=pin["engine"] if direct else pin["helpers"]["bitext.py"],
                evaluator=pin["helpers"]["belebele_score.py"],
                preregistration=digest(plan),
                evidence=digest(path),
                configuration=name,
                configuration_sha256=seal([name, cfg, pin["pins"], pin["price"]]),
                metric="loss_per_source_10",
                direction="min",
                score=row["loss"] / sources if not failed else None,
                cases=sources,
                decisions=Decisions(
                    accepted=row["accepted"],
                    correct=row["correct"],
                    failures=failed,
                    traced=sources - failed,
                    exact_generation=0,
                    empty_successes=0 if not failed else None,
                    budget_violations=violations if measured else None,
                )
                if direct
                else None,
                resources=Resources(
                    p50_ms=1000 * row["p50"],
                    p95_ms=1000 * row["p95"],
                    total_ms=1000 * row["seconds"],
                    max_rss_kib=row["peak"],
                )
                if direct and measured
                else None,
            )


def package_reviews():
    """Two related capacities and two different tasks. Never count them as replications."""
    from statistics import median

    from package_review_score import summarize

    plan = HERE / "package-review-plan.json"
    pin = read(plan)
    path = RESULTS / "q07-package-review.json"
    data = read(path)
    require(
        pin["protocol"] == LOCK
        and data["plan"] == digest(plan)
        and pin["adapter"] == digest(HERE / "package_review.py")
        and data["scorer"] == digest(HERE / "package_review_score.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and [(r["group"], r["percent"]) for r in data["rows"]]
        == [(i, p) for i in range(8) for p in (15, 50)],
        "Queue plan",
    )
    for percent in (15, 50):
        rows = [r for r in data["rows"] if r["percent"] == percent]
        n = len(rows)
        require(
            summarize(rows) == data["summary"][str(percent)]
            and sum(r["items"] for r in rows) == pin["count"]
            and all(
                0 < r["elapsed"] <= pin["case_seconds"]
                and 0 < r["capped"]["selected"] <= pin["slots"]
                and max(r["greedy"], r["truncate"])
                <= r["capped"]["files"]
                <= r["base"]["files"]
                and all(0 < r[k]["blocks"] <= r["capacity"] for k in ("base", "capped"))
                for r in rows
            ),
            "Queue summary",
        )
        for arm in ("capped", "base"):
            policy = pin["policy"]
            scope = Scope(
                protocol=LOCK,
                dataset=pin["inventory"],
                partition=seal([pin["tasks"], percent]),
                origin="offline_wheels",
                split="diagnostic",
                capability="optimize_selection",
                language="und",
                domain="review_" + arm,
                difficulty="2",
                risk="critical",
                hardware=None,
                channel="analyze",
                budget=case_budget(policy, pin["case_seconds"]),
                universe=n,
                eligible=n,
            )
            times = [r[arm]["seconds"] * 1000 for r in rows]
            yield Experiment(
                scope=scope,
                engine=pin["engine"],
                evaluator=data["scorer"],
                preregistration=digest(plan),
                evidence=digest(path),
                configuration="solver_dp_" + arm,
                configuration_sha256=seal(
                    [policy, arm, pin["slots"] if arm == "capped" else None]
                ),
                metric="verified_optimum",
                direction="max",
                score=1.0,
                cases=n,
                decisions=Decisions(
                    accepted=n,
                    correct=n,
                    verified=n,
                    traced=n,
                    failures=0,
                    deterministic_model_calls=0,
                    exact_generation=0,
                ),
                resources=Resources(
                    p50_ms=median(times),
                    p95_ms=max(times),
                    max_rss_kib=max(r[arm]["peak"] for r in rows),
                    total_ms=sum(times),
                ),
            )


def image_reviews():
    """Same queues in every arm. Only critical calls carry an in-service proof."""
    from statistics import median

    plan = HERE / "image-review-plan.json"
    path = RESULTS / "q07-image-review.json"
    pin, data = read(plan), read(path)
    rows = data["rows"]
    require(
        pin["protocol"] == LOCK
        and pin["inventory"] == digest(HERE / "coco-files.json")
        and data["plan"] == digest(plan)
        and pin["adapter"] == digest(HERE / "image_review.py")
        and pin["consumer"] == digest(HERE.parent / "examples/review_budget.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and [r["group"] for r in rows] == list(range(50))
        and len({r["queue"] for r in rows}) == 50
        and all(
            r["verified"] == 4
            and r["denied"] == 1
            and 0 < r["elapsed"] <= pin["case_seconds"]
            and 0 < r["selected"] <= pin["slots"]
            and 0 < r["used"] <= r["capacity"]
            and 0 <= r["greedy"] <= r["optimum"]
            and 0 < r["proof_seconds"] < r["elapsed"]
            and all(
                0 < r[k]["seconds"] <= pin["policy"]["max_seconds"]
                for k in ("stats", "standard", "critical")
            )
            for r in rows
        )
        and all(
            sum(r[k] for r in rows) == data["summary"][k]
            for k in ("verified", "denied", "greedy", "optimum")
        ),
        "Image review audit",
    )
    n = len(rows)
    for arm in ("stats", "standard", "critical"):
        critical = arm != "standard"
        times = sorted(r[arm]["seconds"] * 1000 for r in rows)
        peak = max(r[arm]["peak"] for r in rows)
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=pin["inventory"],
                partition=seal([r["queue"] for r in rows]),
                origin="coco2017",
                split="diagnostic",
                capability="stats" if arm == "stats" else "optimize_selection",
                language="und",
                domain="image_review",
                difficulty="3",
                risk="critical" if critical else "standard",
                hardware=None,
                channel="analyze",
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=n,
                eligible=n,
            ),
            engine=pin["engine"],
            evaluator=pin["adapter"],
            preregistration=digest(plan),
            evidence=digest(path),
            configuration="image_review_" + arm,
            configuration_sha256=seal(
                [pin["policy"], pin["consumer"], arm, pin["percent"], pin["slots"]]
            ),
            metric="correct_sum" if arm == "stats" else "correct_optimum",
            direction="max",
            score=1.0,
            cases=n,
            decisions=Decisions(
                accepted=n,
                correct=n,
                failures=0,
                verified=n if critical else None,
                traced=n if critical else None,
                deterministic_model_calls=0,
                exact_generation=0,
            ),
            # Native statistics has no worker. Zero is not a process RSS measurement.
            resources=Resources(
                p50_ms=median(times),
                p95_ms=times[(95 * n + 99) // 100 - 1],
                max_rss_kib=peak,
                total_ms=sum(times),
            )
            if peak
            else None,
        )


def continuous_audit(row, n, leads):
    band = row["band"]
    require(
        band["n"] == leads * n
        and len(row["by_lead"]) == leads
        and all(
            v["n"] == n and 0 <= v["covered"] <= n and 0 <= v["width"] <= v["score"]
            for v in row["by_lead"]
        )
        and sum(v["covered"] for v in row["by_lead"]) == band["covered"]
        and 0 <= row["simultaneous"] <= min(v["covered"] for v in row["by_lead"]),
        "Forecast band accounting",
    )
    return Decisions(
        accepted=0,
        correct=0,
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
    )


def monthly_forecasts():
    """Only direct calls have latency, replayed alternatives are references."""
    path = RESULTS / "horizon.json"
    plan = HERE / "horizon-plan.json"
    data = read(path)
    pin = read(plan)
    costs = read(RESULTS / "horizon-cost.json")
    receipt = data["receipt"]
    require(
        pin["lock"] == LOCK
        and receipt == {**pin, "plan": digest(plan), "hashes": receipt["hashes"]}
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and costs["adapter"] == digest(HERE / "horizon_cost.py")
        and costs["report"] == digest(path)
        and data["results"].keys()
        == pin["sources"].keys()
        == receipt["hashes"].keys()
        == costs["resources"].keys()
        == {"tour", "industry"},
        "Monthly series plan",
    )
    modes = pin["requests"]["modes"]
    for name, result in data["results"].items():
        n = result["quarters"]
        require(
            n == 56
            and 0 < result["slowest_case"] <= 300
            and set(modes) == costs["resources"][name].keys()
            and set(result["methods"])
            == {
                *modes,
                "last",
                "seasonal_naive",
                "simple",
                "without_phase",
                "without_rolling",
            },
            "Monthly series population",
        )
        for mode, row in result["methods"].items():
            direct = mode in modes
            resources = decisions = None
            if direct:
                resources = Resources(
                    **costs["resources"][name][mode],
                    total_ms=row["seconds"] * 1000,
                    max_rss_kib=row["peak_kib"],
                )
                decisions = continuous_audit(row, n, 3)
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=pin["sources"][name]["sha256"],
                    partition=seal([pin["population"], name]),
                    origin="pt_" + name,
                    split="evaluation",
                    capability="forecast",
                    language="und",
                    domain="monthly_series",
                    difficulty="2-4",
                    risk="standard",
                    hardware=pin["machine"],
                    channel="analyze" if direct else "reference",
                    budget=case_budget(pin["requests"]["policy"], 300)
                    if direct
                    else None,
                    universe=n,
                    eligible=n,
                ),
                engine=pin["engine"],
                evaluator=pin["helpers"]["horizon_score.py"],
                preregistration=digest(plan),
                evidence=receipt["hashes"][name],
                configuration=mode,
                configuration_sha256=seal([mode, pin["requests"], pin["decision"]]),
                metric="monthly_mae",
                direction="min",
                score=row["mae"],
                cases=n,
                decisions=decisions,
                resources=resources,
            )


def seasonal_pairs(study="duo"):
    """Keep the original campaigns and correlated climate regions distinct."""
    from math import isclose

    from duo_score import NAMES, PAIR

    require(study in ("duo", "climate"), "Seasonal study")
    climate = study == "climate"
    plan = HERE / f"{study}-plan.json"
    pin = read(plan)
    data = read(RESULTS / f"{study}.json")
    receipt = data["receipt"]
    controls = set()
    if climate:
        from statistics import fmean

        controls = {"initial_single", "initial_pair", "calendar_median"}
        expected = {
            f"{key}-{region}"
            for key in ("rain", "temperature")
            for region in range(101, 110)
        }
        require(
            not data["promotion"]
            and pin["regions"] == list(range(101, 110))
            and pin["sources"].keys()
            == data["aggregate"].keys()
            == {"rain", "temperature"},
            "Climate scope",
        )
    else:
        expected = {
            f"{key}-{code}"
            for key, inventory in pin["inventory"].items()
            for code, row in inventory.items()
            if row["included"]
        }
        require(
            len(expected) == 10
            and pin["sources"].keys() == {"labour", "milk", "consumption"},
            "Portuguese scope",
        )
    require(
        pin["lock"] == LOCK
        and receipt["plan"] == digest(plan)
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and expected == data["results"].keys() == receipt["hashes"].keys(),
        "Seasonal plan",
    )
    for name, r in data["results"].items():
        source, code = name.split("-", 1)
        spec = pin["sources"][source]
        primary = not climate and code == spec["primary"]
        n = r["cases"]
        monthly = climate or spec["filters"]["freq"] == "M"
        modes = pin["modes"]
        require(
            n == 16
            and r["period"] == (12 if monthly else 4)
            and 0 < r["slowest_case"] + receipt["setup"] < pin["case_seconds"]
            and sum(r["pairs"].values()) == sum(r["singles"].values()) == n
            and set(r["methods"])
            == {*modes, *NAMES, *("without_" + k for k in NAMES), *controls},
            "Seasonal populations",
        )
        for mode, row in r["methods"].items():
            direct = mode in modes
            if climate:
                require(
                    len(r["semesters"]) == n
                    and row["mae"] == fmean(x[mode] for x in r["semesters"]),
                    "Regional MAE",
                )
            if mode != PAIR:
                c = row["saved_by_pair"]
                require(
                    c["n"] == n == c["improved"] + c["unchanged"] + c["worse"]
                    and c["units"] == 8
                    and isclose(
                        c["delta"], row["mae"] - r["methods"][PAIR]["mae"], abs_tol=1e-9
                    ),
                    "Paired loss",
                )
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=spec["sha256"],
                    partition=seal([name, pin["population"], pin["cases"]]),
                    origin="nclimdiv" if climate else "pt_" + source,
                    split="evaluation" if primary else "diagnostic",
                    capability="forecast",
                    language="und",
                    domain="seasonal_" + source,
                    difficulty="2-4",
                    risk="standard",
                    hardware=pin["machine"],
                    channel="analyze" if direct else "reference",
                    budget=case_budget(pin["policy"], pin["case_seconds"])
                    if direct
                    else None,
                    universe=n,
                    eligible=n,
                ),
                engine=pin["engine"],
                evaluator=pin["helpers"][study + "_score.py"],
                preregistration=digest(plan),
                evidence=receipt["hashes"][name],
                configuration=mode,
                configuration_sha256=seal([mode, pin["comparison"], pin["policy"]]),
                metric="monthly_mae" if monthly else "quarterly_mae",
                direction="min",
                score=row["mae"],
                cases=n,
                decisions=continuous_audit(row, n, r["period"] // 2)
                if direct
                else None,
                resources=Resources(**row["resources"]) if direct else None,
            )


def european_forecasts():
    """One unit per country, source and strategy. Report hindsight only as a control."""
    from math import isclose
    from statistics import fmean

    from duo_score import NAMES
    from eu26_trial import MODES, SPEC

    plan = HERE / "eu26-plan.json"
    pin = read(plan)
    data = read(RESULTS / "eu26.json")
    receipt = data["receipt"]
    expected = {
        f"{key}-{code}"
        for key, inventory in pin["inventory"].items()
        for code, row in inventory.items()
        if row["included"]
    }
    require(
        pin["lock"] == LOCK
        and receipt["plan"] == digest(plan)
        and pin["design"] == SPEC
        and pin["modes"] == MODES
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and expected == data["results"].keys() == receipt["hashes"].keys()
        and len(expected) == 65
        and pin["sources"].keys() == {"labour", "milk", "consumption"}
        and all(set(v) == set(SPEC["cohort"]) for v in pin["inventory"].values()),
        "European transfer plan",
    )
    for name, r in data["results"].items():
        source, code = name.split("-", 1)
        n = r["cases"]
        monthly = source != "consumption"
        references = {"hindsight_pair", "initial", "initial_single"}
        require(
            n == 16
            and r["period"] == (12 if monthly else 4)
            and 0 < r["slowest_case"] + receipt["setup"] < pin["case_seconds"]
            and sum(r["pairs"].values()) == sum(r["singles"].values()) == n
            and set(r["methods"])
            == {*MODES, *NAMES, *("without_" + k for k in NAMES), *references}
            and r["references"].keys() == references,
            "Transfer populations",
        )
        for mode, row in r["methods"].items():
            direct = mode in MODES
            require(
                len(row["annual"]) == 8
                and all(v >= 0 for v in row["annual"])
                and isclose(fmean(row["annual"]), row["mae"], abs_tol=1e-10),
                "Annual loss",
            )
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=pin["sources"][source],
                    partition=seal([name, SPEC["inclusion"], SPEC["schedule"]]),
                    origin="eu26_" + source,
                    split="diagnostic" if mode == "hindsight_pair" else "evaluation",
                    capability="forecast",
                    language="und",
                    domain="seasonal_" + source + "_" + code.lower(),
                    difficulty="2-4",
                    risk="standard",
                    hardware=pin["machine"],
                    channel="analyze" if direct else "reference",
                    budget=case_budget(pin["policy"], pin["case_seconds"])
                    if direct
                    else None,
                    universe=n,
                    eligible=n,
                ),
                engine=pin["engine"],
                evaluator=pin["helpers"]["eu26_score.py"],
                preregistration=digest(plan),
                evidence=receipt["hashes"][name],
                configuration=mode,
                configuration_sha256=seal(
                    [mode, SPEC["fixed"][source], SPEC["comparisons"], pin["policy"]]
                ),
                metric="monthly_mae" if monthly else "quarterly_mae",
                direction="min",
                score=row["mae"],
                cases=n,
                decisions=continuous_audit(row, n, r["period"] // 2)
                if direct
                else None,
                resources=Resources(**row["resources"]) if direct else None,
            )


def subject_alignment(study):
    """Distinguish raw align calls, joint links and deterministic references.

    Decisions here score proposed links. No member of the separate, capped
    review queue is included as a successful human or automatic decision.
    """
    from statistics import median

    import history_score as s

    plan = HERE / f"{study}-plan.json"
    path = RESULTS / f"{study}.json"
    pin, data = read(plan), read(path)
    sizes = [n for row in pin["counts"]["subjects"].values() for n in row["sizes"]]
    require(
        pin["lock"] == LOCK
        and data["receipt"]["plan"] == digest(plan)
        and pin["reference"] == digest(RESULTS / "alternate.json")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and len(data["receipt"]["blocks"]) == len(data["elapsed"]) == len(sizes)
        and max(data["elapsed"]) + data["receipt"]["setup"] < pin["case_seconds"]
        and pin["dataset"] == read(HERE / f"{study}-design.json")
        and data["gates"] == s.gates(data["results"], len(sizes))
        and data["blocks"].keys() == data["results"].keys() == {"partial", "disjoint"},
        "History receipts",
    )
    source_hash = digest(path)
    for view, blocks in data["blocks"].items():
        result = data["results"][view]
        require(
            s.summarize(blocks) == result
            and result["review"]["accepted"] == 0
            and [row["methods"][s.SOLO]["sources"] for row in blocks] == sizes,
            "History aggregation",
        )
        for name, row in result["methods"].items():
            modeled = "seconds" in row
            direct = name.endswith(("/questions", "/fields"))
            policy = pin["arms"][s.BASE]["policy"]
            if not direct:
                policy = {
                    **policy,
                    "max_steps": pin["steps"],
                    "max_seconds": pin["case_seconds"],
                }
            n = row["sources"]
            require(
                n == sum(sizes)
                and row["available"]
                == (sum((m + 1) // 2 for m in sizes) if view == "partial" else 0)
                and row["accepted"] == row["correct"] + row["wrong"]
                and row["loss"] == row["missed"] + 10 * row["wrong"],
                "Link totals",
            )
            resources = None
            if modeled:
                # The public per-call costs retain execution order. Identify the
                # calls by task and validate their sum against the measured policy.
                peaks = []
                times = []
                for i, block in enumerate(blocks):
                    j = int((i % 2 == 0) != (view == "partial"))
                    offset = (2 * i + j) % len(pin["tasks"])
                    tasks = pin["tasks"][offset:] + pin["tasks"][:offset]
                    measurements = {
                        (mode, encoder): cost
                        for (mode, encoder, _), cost in zip(
                            tasks, block["calls"], strict=True
                        )
                    }
                    item = block["methods"][name]
                    if direct:
                        encoder, kind = name.split("/")
                        calls = [
                            measurements[
                                "question" if kind == "questions" else kind, encoder
                            ]
                        ]
                        require(
                            all(
                                calls[0][key] == item[key]
                                for key in ("seconds", "steps", "loads")
                            ),
                            "Call order",
                        )
                    else:
                        # Conservative bound from all calls in this block and view.
                        calls = block["calls"]
                    peaks.append(max(v["peak"] for v in calls))
                    times.append(item["seconds"] * 1000)
                    require(
                        0 < item["steps"] <= policy["max_steps"]
                        and 0 < item["seconds"] <= policy["max_seconds"],
                        "Steps",
                    )
                resources = Resources(
                    p50_ms=median(times),
                    p95_ms=max(times),
                    total_ms=row["seconds"] * 1000,
                    max_rss_kib=max(peaks),
                )
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(pin["dataset"]["files"]),
                    partition=seal([pin["partition"], view]),
                    origin="global_mmlu",
                    split="evaluation" if view == "partial" else "diagnostic",
                    capability="align",
                    language="en-pt",
                    domain=study + "." + view,
                    difficulty="2-4",
                    risk="standard",
                    hardware=pin["hardware"],
                    channel="analyze"
                    if direct
                    else "joint"
                    if modeled
                    else "reference",
                    budget=case_budget(policy, pin["case_seconds"])
                    if modeled
                    else None,
                    universe=n,
                    eligible=n,
                ),
                engine=pin["engine"] if modeled else pin["helpers"]["history_score.py"],
                evaluator=pin["helpers"]["history_score.py"],
                preregistration=digest(plan),
                evidence=source_hash,
                configuration=name.replace("/", "."),
                configuration_sha256=seal(
                    [name, pin["pins"], pin["arms"], pin["rule"]]
                ),
                metric="loss_per_source_10",
                direction="min",
                score=row["loss"] / n,
                cases=n,
                decisions=Decisions(
                    accepted=row["accepted"],
                    correct=row["correct"],
                    failures=0,
                    exact_generation=0 if direct else None,
                    budget_violations=0 if modeled else None,
                ),
                resources=resources,
            )


def catalogue_transfer():
    """Only direct matches enter the decision counts. The queue stays unscored here."""
    from statistics import median

    import commerce_score as s

    plan = HERE / "commerce-plan.json"
    path = RESULTS / "commerce.json"
    pin, data = read(plan), read(path)
    design = pin["dataset"]
    layout = [
        (subject, n)
        for subject in design["subjects"]
        for n in pin["counts"]["subjects"][subject]["sizes"]
    ]
    require(
        pin["lock"] == data["lock"] == LOCK
        and design == read(HERE / "commerce-design.json")
        and digest(plan) == data["receipt"]["plan"]
        and len(data["receipt"]["blocks"])
        == len(layout)
        == len(data["elapsed"])
        == pin["blocks"]
        and 0 < min(data["elapsed"]) <= max(data["elapsed"]) < pin["timeout"]
        and all(
            digest(HERE / (name + ".py")) == sha for name, sha in pin["helpers"].items()
        )
        and data["blocks"].keys() == data["results"].keys() == {"partial", "disjoint"}
        and data["gates"] == s.gates(data["results"], data["blocks"])
        and not data["promotion"]
        and data["automatic_suggestions"] == 0,
        "Catalogue receipt",
    )
    for view, blocks in data["blocks"].items():
        result = data["results"][view]
        require(
            result == s.summarize(blocks)
            and [
                (block["subject"], block["methods"]["initial"]["sources"])
                for block in blocks
            ]
            == layout,
            "Catalogue totals",
        )
        for arm, request in pin["requests"].items():
            policy = request["policy"]
            method = "initial" if arm == "review" else arm
            stats = result["methods"][method]
            usage = result["charges"][arm]
            n = stats["sources"]
            times = []
            for block, (_, size) in zip(blocks, layout, strict=True):
                decision = block["methods"][method]
                row = block["charges"][arm]
                require(
                    decision["sources"] == size
                    and decision["correct"] + decision["wrong"] == decision["accepted"]
                    and decision["loss"] == decision["wrong"] * 10 + decision["missed"]
                    and 0 < row["peak"] <= policy["max_mib"] * 1024
                    and 0 < row["seconds"] <= policy["max_seconds"]
                    and 0 < row["loads"] < row["steps"] <= policy["max_steps"],
                    "Catalogue costs",
                )
                times.append(1000 * row["seconds"])
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(design["files"]),
                    partition=seal([pin["partition"], view]),
                    origin="global_mmlu",
                    split="evaluation" if view == "partial" else "diagnostic",
                    capability="align",
                    language="en-pt",
                    domain="commerce." + view,
                    difficulty="2-4",
                    risk="standard",
                    hardware=pin["hardware"],
                    channel="analyze",
                    budget=case_budget(policy, pin["timeout"]),
                    universe=n,
                    eligible=n,
                ),
                engine=pin["engine"],
                evaluator=pin["helpers"]["commerce_score"],
                preregistration=digest(plan),
                evidence=digest(path),
                configuration="record_review.initial"
                if arm == "review"
                else arm + ".fields",
                configuration_sha256=seal([arm, pin["pin"], request]),
                metric="loss_per_source_10",
                direction="min",
                score=stats["loss"] / n,
                cases=n,
                decisions=Decisions(
                    accepted=stats["accepted"],
                    correct=stats["correct"],
                    failures=0,
                    budget_violations=0,
                    exact_generation=0,
                ),
                resources=Resources(
                    p50_ms=median(times),
                    p95_ms=max(times),
                    total_ms=usage["seconds"] * 1000,
                    max_rss_kib=usage["peak"],
                ),
            )


def unit_alignment(study="units"):
    """Keep the original and modified views distinct. One row per source and strategy."""
    from statistics import median

    import units_score as scoring

    require(study in ("units", "scale"), "Measurement study")
    path = RESULTS / f"{study}.json"
    plan = HERE / f"{study}-plan.json"
    data, pin = read(path), read(plan)
    sources = pin["sources"]
    layout = pin["layout"]
    require(
        data["lock"] == pin["lock"] == LOCK
        and data["receipt"]["plan"] == digest(plan)
        and sources["design"] == digest(HERE / f"{study}-design.json")
        and all(
            digest(HERE / (name + ".py")) == v for name, v in pin["helpers"].items()
        )
        and len(data["receipt"]["blocks"])
        == len(data["elapsed"])
        == len(layout) + int(study == "units")
        and min(data["elapsed"]) > 0
        and max(data["elapsed"]) < pin["timeout"]
        and set(data["blocks"]) == set(data["results"]) == {r[0] for r in layout}
        and not data["promotion"],
        "Units receipt",
    )
    datasets = {"global_mmlu": seal(sources["global_mmlu"])}
    if study == "units":
        require(data["gates"] == scoring.gates(data["results"]), "Units gates")
        datasets["eac"] = sources["eac"]
        datasets.update({k: d["sha256"] for k, d in sources["bitext"].items()})
    else:
        import scale_score

        require(
            pin["prior"] == digest(HERE / "units-plan.json")
            and data["gates"] == scale_score.gates(data["totals"])
            and set(data["queue"]) == set(data["totals"]) == {"clean", "changed"},
            "Scale gates",
        )
        for view, queue in data["queue"].items():
            blocks = data["blocks"]["global_mmlu"][view]
            require(len(queue) == len(blocks), "Scale coverage")
            for name in scoring.t.NAMES:
                total = data["totals"][view][name]
                require(
                    all(
                        value == sum(row[name][key] for row in queue)
                        for key, value in total.items()
                    )
                    and all(
                        0
                        <= row[name]["review_true"]
                        <= row[name]["lost_true"]
                        == block["effects"][name]["lost"]
                        and 0
                        <= row[name]["review_false"]
                        <= block["effects"][name]["prevented"]
                        and 0
                        <= row[name]["changed_accepted"]
                        <= block["methods"][name + ".guard"]["wrong"]
                        for row, block in zip(queue, blocks, strict=True)
                    ),
                    "Scale review",
                )
    evaluator = pin["helpers"][study + "_score"]
    for name, views in data["blocks"].items():
        for view, blocks in views.items():
            sizes = [
                (n, m if view == "changed" else 0)
                for src, _, n, m in layout
                if src == name and (view == "clean" or m)
            ]
            result = data["results"][name][view]
            require(
                view in ("clean", "changed")
                and len(blocks) == len(sizes)
                and result == scoring.summarize(blocks)
                and set(result["methods"])
                == {*scoring.t.ARMS, "defer", "exact", "lexical"},
                "Units aggregate",
            )
            for arm, raw in result["methods"].items():
                direct = arm in scoring.t.ARMS
                resources = budget = None
                diagnostics = {}
                n = raw["sources"]
                for block, (count, edited) in zip(blocks, sizes, strict=True):
                    row = block["methods"][arm]
                    require(
                        row["sources"] == count
                        and row["available"] == count - edited
                        and row["accepted"] == row["correct"] + row["wrong"]
                        and row["loss"] == 10 * row["wrong"] + row["missed"],
                        "Units population",
                    )
                if direct:
                    policy = pin["arms"][arm]["policy"]
                    budget = case_budget(policy, pin["timeout"])
                    calls = [block["costs"][arm] for block in blocks]
                    require(
                        all(
                            0 < x["peak"] <= 1024 * policy["max_mib"]
                            and 0 < x["seconds"] <= policy["max_seconds"]
                            and 0 < x["loads"] < x["steps"] <= policy["max_steps"]
                            and x["denials"] == 2
                            for x in calls
                        ),
                        "Units cost",
                    )
                    # Preserve prior receipts. In this transfer, bitext.check validates
                    # the complete input pair and dependency trace on each success.
                    # Abstentions have different checks. No credit for unseen evidence.
                    if study == "scale" and all(
                        b["methods"][arm]["accepted"] for b in blocks
                    ):
                        require(
                            pin["interface"]
                            == {
                                "interfaces": ["lo"],
                                "ipv4_routes": 0,
                                "external_ipv6_routes": 0,
                            },
                            "Isolation",
                        )
                        diagnostics = {
                            "unambiguous": len(calls),
                            "selected_correctly": len(calls),
                            "traced": n,
                            "empty_successes": 0,
                            "downloads": 0,
                        }
                    times = [1000 * x["seconds"] for x in calls]
                    resources = Resources(
                        p50_ms=median(times),
                        p95_ms=max(times),
                        total_ms=result["costs"][arm]["seconds"] * 1000,
                        max_rss_kib=result["costs"][arm]["peak"],
                    )
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=datasets[name],
                        partition=seal([pin["partition"], name, view]),
                        origin=name,
                        split="diagnostic" if view == "changed" else "evaluation",
                        capability="align",
                        language="en-pt",
                        domain=study + "." + view,
                        difficulty="2-4",
                        risk="standard",
                        hardware=pin["hardware"],
                        channel="analyze" if direct else "reference",
                        budget=budget,
                        universe=n,
                        eligible=n,
                    ),
                    engine=pin["engine"] if direct else evaluator,
                    evaluator=evaluator,
                    preregistration=digest(plan),
                    evidence=digest(path),
                    configuration=arm,
                    configuration_sha256=seal([arm, pin["pins"], pin["arms"].get(arm)]),
                    metric="loss_per_source_10",
                    direction="min",
                    score=raw["loss"] / n,
                    cases=n,
                    decisions=Decisions(
                        accepted=raw["accepted"],
                        correct=raw["correct"],
                        failures=0,
                        exact_generation=0 if direct else None,
                        budget_violations=0 if direct else None,
                        **diagnostics,
                    ),
                    resources=resources,
                )


def tourism():
    """Compare methods by series-level sMAPE without pooling the two frequencies."""
    from math import isclose

    from tourism_trial import MODES, PAIR, PLAN, SINGLE, SOURCES

    plan = read(PLAN)
    data = read(RESULTS / "tourism.json")
    receipt = data["receipt"]
    require(
        plan["lock"] == LOCK
        and receipt["plan"] == digest(PLAN)
        and plan["sources"] == SOURCES
        and data["results"].keys() == receipt["hashes"].keys() == SOURCES.keys()
        and plan["modes"] == list(MODES)
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and data["promotion"] is False,
        "Tourism design",
    )
    for freq, spec in SOURCES.items():
        result = data["results"][freq]
        partition = plan["inventory"][freq]
        keys = [k for group in partition.values() for k in group]
        n = result["cases"]
        methods = result["methods"]
        counts = result["selections"]
        active = result["active_vs_single"]
        require(
            set(keys) == {f"T{i + 1}" for i in range(spec["count"])}
            and len(keys) == spec["count"]
            and n == len(partition["included"]) == sum(counts.values())
            and 0 < result["slowest_case"] < plan["case_seconds"]
            and methods.keys() == set(MODES)
            and active["n"] == sum(v for k, v in counts.items() if "+" in k)
            and active["improved"]
            == methods[SINGLE]["saved_by_pair"]["smape"]["improved"]
            and active["worse"] == methods[SINGLE]["saved_by_pair"]["smape"]["worse"],
            "Tourism population",
        )
        for mode, row in methods.items():
            require(0 <= row["smape"] <= 200 and row["mae"] >= 0, "Loss")
            if mode != PAIR:
                for metric in ("mae", "smape", "ms"):
                    d = row["saved_by_pair"][metric]
                    a, b = (
                        r["resources"]["total_ms"] / n if metric == "ms" else r[metric]
                        for r in (row, methods[PAIR])
                    )
                    require(
                        d["units"]
                        == n
                        == d["n"]
                        == d["improved"] + d["worse"] + d["unchanged"]
                        and isclose(d["delta"], a - b, abs_tol=1e-8),
                        "Paired comparison",
                    )
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=spec["sha256"],
                    partition=seal([partition, plan["population"]]),
                    origin="monash_tourism",
                    split="evaluation",
                    capability="forecast",
                    language="und",
                    domain="seasonal_tourism",
                    difficulty="2-4",
                    risk="standard",
                    hardware=plan["machine"],
                    channel="analyze",
                    budget=case_budget(plan["policy"], plan["case_seconds"]),
                    universe=spec["count"],
                    eligible=n,
                ),
                engine=plan["engine"],
                evaluator=plan["helpers"]["tourism_score.py"],
                preregistration=digest(PLAN),
                evidence=receipt["hashes"][freq],
                configuration=mode,
                configuration_sha256=seal([mode, plan["comparison"], plan["policy"]]),
                metric=freq + "_smape",
                direction="min",
                score=row["smape"],
                cases=n,
                decisions=continuous_audit(row, n, spec["period"] // 2),
                resources=Resources(**row["resources"]),
            )


def density_alignment():
    """Only direct solo calls count. Reuse of source records across views is explicit."""
    from statistics import median

    import density_score as score
    from density_trial import PLAN, VIEWS, d

    path = RESULTS / "density.json"
    pin, data = read(PLAN), read(path)
    audit = read(RESULTS / "density-audit.json")
    require(
        pin["lock"] == LOCK
        and data["receipt"]["plan"] == digest(PLAN)
        and len(data["receipt"]["blocks"]) == len(pin["eligible"]) == 8
        and pin["design"] == read(HERE / "density-design.json")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and data["results"].keys()
        == data["blocks"].keys()
        == audit["charges"].keys()
        == audit["marginal"].keys()
        == VIEWS.keys()
        and data["primary"] == score.PRIMARY
        and data["gates"] == score.gates(data["results"])
        and not data["promotion"]
        and not audit["promotion"]
        and audit["report"] == digest(path)
        and audit["script"] == digest(HERE / "density_audit.py"),
        "Density inputs",
    )
    for view, count in VIEWS.items():
        blocks = data["blocks"][view]
        methods = data["results"][view]["methods"]
        summary = audit["marginal"][view]
        primary, solo = methods[score.PRIMARY], methods[d.ARMS[0]]
        require(
            [x["subject"] for x in blocks] == pin["design"]["subjects"]
            and primary["two_calls"] == summary["calls"]
            and primary["correct"] - solo["correct"]
            == summary["added"] - summary["lost"]
            and primary["wrong"] - solo["wrong"]
            == summary["added_false"] - summary["removed_false"]
            and all(
                methods[name][k] == sum(row["methods"][name][k] for row in blocks)
                for name in methods
                for k in (
                    "loss",
                    "wrong",
                    "missed",
                    "accepted",
                    "correct",
                    "sources",
                    "available",
                )
            ),
            "Marginal totals",
        )
        for arm in d.ARMS:
            request = pin["policy"][arm]
            stats = methods[arm]
            usage = audit["charges"][view][arm]
            for row, block in zip(usage, blocks, strict=True):
                decision = block["methods"][arm]
                require(
                    decision["sources"] == 32
                    and decision["available"] == count
                    and decision["accepted"] == decision["wrong"] + decision["correct"]
                    and decision["loss"] == decision["wrong"] * 10 + decision["missed"]
                    and row["steps"] == decision["steps"] == 17
                    and row["loads"] == decision["loads"] == 2
                    and 0 < row["peak"] <= 3500 * 1024
                    and 0 < row["seconds"] == decision["seconds"] <= 120,
                    "Density costs",
                )
            n = stats["sources"]
            times = [row["seconds"] * 1000 for row in usage]
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(pin["snapshot"]),
                    partition=seal([pin["partition"], view]),
                    origin="global_mmlu",
                    split="diagnostic",
                    capability="align",
                    language="en-pt",
                    domain="density." + view,
                    difficulty="2-4",
                    risk="standard",
                    hardware=pin["hardware"],
                    channel="analyze",
                    budget=case_budget(request["policy"], pin["case_seconds"]),
                    universe=n,
                    eligible=n,
                ),
                engine=pin["engine"],
                evaluator=pin["helpers"]["density_score.py"],
                preregistration=digest(PLAN),
                evidence=digest(path),
                configuration=arm + ".fields",
                configuration_sha256=seal([arm, pin["pins"], request]),
                metric="loss_per_source_10",
                direction="min",
                score=stats["loss"] / n,
                cases=n,
                decisions=Decisions(
                    accepted=stats["accepted"],
                    correct=stats["correct"],
                    failures=0,
                    budget_violations=0,
                    exact_generation=0,
                ),
                resources=Resources(
                    p50_ms=median(times),
                    p95_ms=max(times),
                    total_ms=sum(times),
                    max_rss_kib=max(x["peak"] for x in usage),
                ),
            )


def image_ties():
    """Credit delivered descriptors once. Do not duplicate them as ranked answers."""
    import image_ties as study

    path = RESULTS / "image-ties.json"
    data = read(path)
    pin = data["receipt"]
    require(
        pin["dataset"] == digest(HERE / "coco-files.json")
        and pin["partition"] == seal(study.population())
        and pin["partition"] != read(HERE / "image-index-plan.json")["partition"]
        and pin["eligible"] == 857,
        "COCO transfer",
    )
    yield from _image_descriptors(
        path, data, study.PLAN, "coco-image-index", "replay", 857
    )


def open_images():
    """Keep rankings in the consumer report. The MCP supplies the two descriptors."""
    import open_image_trial as trial

    path = RESULTS / "open-image.json"
    data = read(path)
    pin = data["receipt"]
    info = read(trial.source.FILES)
    n = pin["population"]
    require(
        pin["dataset"] == digest(trial.source.FILES)
        and pin["partition"] == seal(trial.population())
        and pin["eligible"] == info["eligible"] == 15702
        and info["protocol"] == LOCK
        and info["validation"]
        == info["eligible"] + sum(info["excluded"].values())
        == 41620
        and pin["license"] == info["license"] == trial.source.LICENSE
        and len(set(info["images"].values())) == len(info["subset"]) == n
        and set(info["images"]) == set(info["subset"])
        and all(
            digest(HERE.parent / "examples" / k) == v
            for k, v in pin["consumers"].items()
        )
        and 0 <= data["unlabelled"] <= n
        and 0 < data["categories"] <= data["positives"],
        "Open Images transfer",
    )
    if data["resources"]["embed_image"]["successful"] == n:
        short = data["short"]
        require(set(short["replay"]) == {"1", "3", "10", "16"}, "Cutoffs")
        for row in short["replay"].values():
            require(
                row["matched"] == n
                and row["detections"] == n * 17
                and 0 <= row["embeddings"] <= n * 17
                and row["saved"] + row["embeddings"] + row["detections"]
                == row["exhaustive"]
                == n * 34,
                "Selective ranking",
            )
        require(
            short["all"]["by_query"]["all"]["embeddings"]
            == short["replay"]["1"]["embeddings"],
            "Selective cost",
        )
        for name in ("all", "without_person"):
            totals = short[name]["by_query"]["all"]
            require(totals["n"] == totals["ties_answered"] == n, "Short query count")
            for method, change in short[name]["change"].items():
                require(
                    totals[method] + change["gain"] - change["loss"] == totals["ties"],
                    "Short gains",
                )
    else:
        require(not data["short"], "Incomplete vector set")
    yield from _image_descriptors(
        path, data, trial.PLAN, "open-images", "evaluation", info["validation"]
    )


def _image_descriptors(path, data, plan, origin, split, universe):
    import image_ties as study

    pin = data["receipt"]
    n = pin["population"]
    require(
        pin == read(plan)
        and pin["protocol"] == LOCK
        and pin["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and n == 256
        and not data["promotion"]
        and 0 < data["max_request_with_setup"] <= pin["case_seconds"]
        and data["scores"].keys() == {"all", "without_person"}
        and data["resources"].keys() == study.trial.MODELS.keys(),
        "Visual transfer",
    )
    for result in data["scores"].values():
        methods = result["methods"]
        primary = methods[study.PRIMARY]
        require(
            result["queries"] == n and set(methods) == set(study.METHODS), "Rankings"
        )
        for k, r in methods.items():
            require(
                0 <= r["overlap_hits"] <= r["answered"] <= n
                and 0 <= r["ndcg10"] <= 1
                and r["overlap_hits"]
                == methods["clip"]["overlap_hits"] + r["gained"] - r["lost"],
                "Top result",
            )
            if k != study.PRIMARY:
                paired = r["primary_ndcg"]
                require(
                    paired["n"]
                    == paired["units"]
                    == n
                    == paired["improved"] + paired["worse"] + paired["unchanged"]
                    and abs(paired["delta"] - primary["ndcg10"] + r["ndcg10"]) < 1e-12
                    and primary["overlap_hits"]
                    == r["overlap_hits"]
                    + r["gained_by_primary"]
                    - r["lost_by_primary"],
                    "Paired ranking",
                )
    for cap, model in study.trial.MODELS.items():
        stats = data["resources"][cap]
        delivered = stats["successful"]
        require(
            stats["n"] == n == delivered + sum(stats["errors"].values())
            and stats["denied"] == 4
            and stats["parity"] == [4] * 3
            and 0 < stats["peak"] <= pin["policy"]["max_mib"] * 1024
            and 0
            < stats["p50"]
            <= stats["p95"]
            <= stats["max"]
            <= pin["policy"]["max_seconds"]
            and stats["max"] <= stats["seconds"] <= stats["max"] * n,
            "Measured cost",
        )
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=pin["dataset"],
                partition=pin["partition"],
                origin=origin,
                split=split,
                capability=cap,
                language="und",
                domain="image-retrieval",
                difficulty="2-3",
                risk="standard",
                hardware=pin["hardware"],
                channel="analyze",
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=universe,
                eligible=n,
            ),
            engine=pin["engine"],
            evaluator=seal(pin["helpers"]),
            preregistration=digest(plan),
            evidence=seal([digest(path), data["sealed"], cap]),
            configuration=model,
            configuration_sha256=seal(
                [pin["engine"], model, pin["models"][model], pin["policy"]]
            ),
            metric="nonempty_rate",
            direction="max",
            score=delivered / n,
            cases=n,
            decisions=Decisions(
                accepted=0,
                correct=0,
                failures=n - delivered,
                unambiguous=n,
                selected_correctly=delivered,
                traced=stats["traced"] if split == "evaluation" else delivered,
                leaks=0 if split == "evaluation" else None,
                deterministic_model_calls=0,
                downloads=0,
                exact_generation=0,
            ),
            resources=Resources(
                p50_ms=1000 * stats["p50"],
                p95_ms=1000 * stats["p95"],
                max_rss_kib=stats["peak"],
                total_ms=1000 * stats["seconds"],
            ),
        )


def open_boxes():
    """Credit raw boxes to the MCP and suppression to the consumer alone."""
    from coco_score import metrics

    path = RESULTS / "open-boxes.json"
    data = read(path)
    pin = data["receipt"]
    visual = read(RESULTS / "open-image.json")["receipt"]
    plan = HERE / "open-boxes-plan.json"
    n = data["cases"]
    stats = data["resources"]
    require(
        pin == read(plan)
        and pin["protocol"] == LOCK
        and pin["retrieval"] == digest(RESULTS / "open-image.json")
        and pin["dataset"] == visual["dataset"]
        and pin["isolation"] == visual["isolation"]
        and pin["consumer"] == digest(HERE.parent / "examples/box_review.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["model"] == visual["models"]["yolos-int8"]
        and n
        == visual["population"]
        == data["traced_successes"] + sum(data["errors"].values())
        and data["failed_gate"] == "Trace and parity"
        and data["diagnostic"] == digest(HERE / "open_box_diagnostic.py")
        and data["controls"] == 4
        and data["strict_matches"] == {"pt": 3, "en": 3, "cli": 4}
        and not data["promotion"]
        and len(set(pin["categories"])) == 64
        and 0
        < stats["p50"]
        <= stats["p95"]
        <= stats["max"]
        <= pin["policy"]["max_seconds"]
        and stats["max"] <= stats["seconds"] <= stats["max"] * n
        and 0 < stats["peak"] <= pin["policy"]["max_mib"] * 1024,
        "Open Images boxes",
    )
    for section in ("all", "without_groups"):
        view = data[section]
        counts = view["counts"]
        require(
            counts["images"] == n
            and 0 <= counts["targets"] <= data["boxes_all_categories"]
            and view["raw"]["micro"]["tp"] - view["filtered"]["micro"]["tp"]
            == counts["lost"] - counts["gained"],
            "Box targets",
        )
        for arm in ("raw", "filtered"):
            item = view[arm]
            total = item["micro"]
            require(
                total["tp"] + total["fn"] == counts["targets"]
                and total["tp"]
                + total["fp"]
                + counts["ignored"]
                + (counts["removed"] if arm == "filtered" else 0)
                == data["predictions"]
                and total == metrics(total),
                "Detection metrics",
            )
            for axis in ("by_size", "by_class"):
                for event in ("tp", "fp", "fn"):
                    require(
                        total[event] == sum(r[event] for r in item[axis].values()),
                        "Box strata",
                    )
    for arm, channel in [("raw", "analyze"), ("filtered", "joint")]:
        name = "yolos-int8" if arm == "raw" else "yolos-box-review"
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=pin["dataset"],
                partition=visual["partition"],
                origin="open-images",
                split="diagnostic",
                capability="detect_objects",
                language="und",
                domain="objects",
                difficulty="1-3",
                risk="standard",
                hardware=None,
                channel=channel,
                budget=case_budget(pin["policy"], pin["case_seconds"]),
                universe=41620,
                eligible=n,
            ),
            engine=pin["engine"],
            evaluator=seal(pin["helpers"]),
            preregistration=digest(plan),
            evidence=seal([digest(path), data["sealed"], arm]),
            configuration=name,
            configuration_sha256=seal(
                [
                    name,
                    pin["model"],
                    pin["policy"],
                    pin["consumer"] if arm == "filtered" else None,
                ]
            ),
            metric="micro_f1",
            direction="max",
            score=data["all"][arm]["micro"]["f1"],
            cases=n,
            resources=Resources(
                p50_ms=1000 * stats["p50"],
                p95_ms=1000 * stats["p95"],
                total_ms=1000 * stats["seconds"],
                max_rss_kib=stats["peak"],
            )
            if arm == "raw"
            else None,
        )


def no_match_replay():
    """Routing counts require both a selected provider and proof it executed."""
    path = RESULTS / "no-match.json"
    data = read(path)
    pin = data["receipt"]
    plan = HERE / "no-match-plan.json"
    previous = read(RESULTS / "open-image.json")["receipt"]
    before = read(RESULTS / "open-boxes.json")
    audit = read(RESULTS / "no-match-audit.json")
    stats = data["cost"]
    cap = "detect_objects"
    model = "yolos-int8"
    policy = pin["policy"][cap]
    n = pin["cases"]
    ok = data["statuses"]["ok"]
    require(
        pin == read(plan)
        and pin["protocol"] == LOCK
        and pin["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and all(digest(RESULTS / k) == v for k, v in pin["baseline"].items())
        and pin["models"][model] == previous["models"][model]
        and pin["partition"] == previous["partition"]
        and pin["hardware"] == previous["hardware"]
        and pin["engine"] != previous["engine"]
        and policy == before["receipt"]["policy"]
        and not data["promotion"]
        and audit["study"] == digest(path)
        and audit["script"] == digest(HERE / "no_match_audit.py"),
        "No-match replay receipt",
    )
    require(
        n
        == data["planned"]
        == data["executed"]
        == data["traced"]
        == audit["matched"]
        == before["cases"]
        == sum(data["statuses"].values())
        and data["boxes"] == audit["boxes"] == before["predictions"]
        and ok == before["traced_successes"]
        and data["statuses"]["abstain"]
        == data["controls"]["abstain"]
        == audit["empty"]
        == before["errors"]["empty_result"]
        == n - ok
        and data["controls"] == audit["control"]
        and data["controls"]["ok"] == 3
        and 0 < stats["p50"] <= stats["p95"] <= stats["max"] <= policy["max_seconds"]
        and stats["max"] <= stats["seconds"] <= stats["max"] * n
        and 0 < stats["peak"] <= policy["max_mib"] * 1024,
        "No-match replay counts",
    )
    yield Experiment(
        scope=Scope(
            protocol=LOCK,
            dataset=previous["dataset"],
            partition=pin["partition"],
            origin="open-images",
            split="replay",
            capability=cap,
            language="und",
            domain="image-retrieval",
            difficulty="2-3",
            risk="standard",
            hardware=pin["hardware"],
            channel="analyze",
            budget=case_budget(policy, pin["case_seconds"]),
            universe=41620,
            eligible=n,
        ),
        engine=pin["engine"],
        evaluator=seal(pin["helpers"]),
        preregistration=digest(plan),
        evidence=seal([digest(path), data["sealed"], audit]),
        configuration=model,
        configuration_sha256=seal([pin["engine"], model, pin["models"][model], policy]),
        metric="nonempty_rate",
        direction="max",
        score=ok / n,
        cases=n,
        decisions=Decisions(
            accepted=0,
            correct=0,
            failures=n - ok,
            unambiguous=n,
            selected_correctly=data["executed"],
            traced=data["traced"],
            deterministic_model_calls=0,
            downloads=0,
            exact_generation=0,
            empty_successes=0,
            budget_violations=0,
            leaks=0,
        ),
        resources=Resources(
            p50_ms=1000 * stats["p50"],
            p95_ms=1000 * stats["p95"],
            total_ms=1000 * stats["seconds"],
            max_rss_kib=stats["peak"],
        ),
    )


def duplicate_questions():
    """Only the composition includes first-stage retrieval and official judgments."""
    plan = HERE / "cqa-plan.json"
    pin = read(plan)
    path = RESULTS / "cqa.json"
    data = read(path)
    correction = read(HERE / "cqa-correction.json")
    require(
        correction["plan"] == digest(plan)
        and correction["original"] == pin["helpers"]["benchmarks/cqa_score.py"]
        and correction["evaluator"] == digest(HERE / "cqa_savings.py")
        and not correction["promotion"],
        "Loss correction",
    )
    n = pin["n"]
    methods = data["methods"]
    costs = data["costs"]
    groups = data["groups"]
    require(
        pin["protocol"] == LOCK
        and pin["delivery"] == digest(RESULTS / "delivery-ocrtrace.json")
        and pin["development"] == digest(RESULTS / "sciq.json")
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items())
        and data["plan"] == digest(plan)
        and not data["promotion"]
        and data["queries"] == data["parity"] == n == 1570
        and data["positives"] >= n
        and 2 <= data["units"] <= n
        and 0 < data["case_max"] + data["preparation"] <= pin["case_seconds"]
        and set(methods)
        == {*pin["arms"], *pin["models"], "full", "semantic_pair", "index", "withhold"}
        and set(costs)
        == (set(pin["arms"]) - {"local"}) | {"analyze", "pt", "en", "cli"}
        and sum(data["decisions"].values()) == n
        and data["decisions"].get("bm25", 0) + data["decisions"].get("exact", 0)
        == n - methods["local"]["withheld"],
        "Duplicate search receipt",
    )
    require(
        data["checks"]
        == {
            "precision": (methods["local"]["precision"] or 0) >= 0.98,
            "loss": data["savings"]["adaptive"]["interval"][0] > 0,
            "loads": costs["analyze"]["loads"] <= costs["adaptive"]["loads"],
        },
        "Duplicate decision checks",
    )
    for mode, c in costs.items():
        require(
            0 < c["p50"] <= c["p95"] <= c["max"] <= pin["policy"]["max_seconds"]
            and 0 <= c["peak_kib"] <= pin["policy"]["max_mib"] * 1024
            and c["seconds"] >= c["max"]
            and 0 <= c["loads"] <= 2 * n,
            "Search resources",
        )
        if mode in ("pt", "en", "cli"):
            require(c["loads"] == costs["analyze"]["loads"], "Transport charges")
    nonliteral = groups.get("semantic", {}).get("n", 0)
    require(
        costs["native"]["loads"] == 0
        and costs["primary"]["loads"] == costs["secondary"]["loads"] == nonliteral
        and nonliteral <= costs["adaptive"]["loads"] <= 2 * nonliteral
        and costs["analyze"]["loads"] <= nonliteral,
        "Duplicate loads",
    )
    for name, pair in data["savings"].items():
        require(
            pair["units"] == data["units"]
            and pair["n"] == n
            and pair["improved"] + pair["worse"] + pair["unchanged"] == n
            and pair["delta"]
            == (methods[name]["cost"]["10"] - methods["local"]["cost"]["10"]) / n,
            "Duplicate pair",
        )
    for name, row in methods.items():
        accepted = row["correct"] + row["wrong"]
        require(
            row["withheld"] == n - accepted
            and row["coverage"] == accepted / n
            and row["precision"] == (row["correct"] / accepted if accepted else None)
            and row["cost"]
            == {str(w): w * row["wrong"] + row["withheld"] for w in (1, 10, 50)}
            and (
                "absent" not in groups
                or groups["absent"]["methods"][name]["correct"] == 0
            ),
            "Duplicate outcomes",
        )
        for family in (
            ("absent", "present"),
            ("literal", "semantic"),
            ("offered", "refused"),
        ):
            strata = [groups[k] for k in family if k in groups]
            require(
                sum(r["n"] for r in strata) == n
                and all(
                    sum(r["methods"][name][k] for r in strata) == row[k]
                    for k in ("correct", "wrong", "withheld")
                ),
                "Duplicate strata",
            )
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=seal(pin["files"]),
                partition=pin["partition"],
                origin="cqadupstack-english",
                split="diagnostic",
                capability="rerank",
                language="en",
                domain="duplicates",
                difficulty="2",
                risk="standard",
                hardware=pin["hardware"],
                channel="joint",
                universe=n,
                eligible=n,
                budget=case_budget(pin["policy"], pin["case_seconds"]),
            ),
            engine=pin["engine"],
            evaluator=correction["evaluator"],
            evidence=digest(path),
            preregistration=digest(plan),
            configuration=name,
            configuration_sha256=seal([pin, name]),
            metric="loss_per_source_10",
            score=row["cost"]["10"] / n,
            direction="min",
            cases=n,
            decisions=Decisions(accepted=accepted, correct=row["correct"], failures=0),
        )


def title_indexes():
    """Diagnostic hit rate at eight includes retrieval performed by the consumer."""
    plan = HERE / "title-rank-plan.json"
    pin = read(plan)
    build = HERE / "title-vectors-plan.json"
    facts = read(build)
    path = RESULTS / "title-index.json"
    data = read(path)
    stats = data["stats"]
    n = data["queries"]
    methods = set(pin["arms"])
    team = pin["primary"]
    singles = {"bm25", *facts["models"]}
    require(
        pin["build"] == digest(build)
        and facts["protocol"] == LOCK
        and facts["delivery"] == digest(RESULTS / "delivery-marginal.json")
        and all(digest(HERE / k) == v for k, v in facts["helpers"].items())
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items())
        and data["plan"] == digest(plan)
        and not data["promotion"]
        and facts["sizes"] == {"query": 699, "passage": 22998}
        and n == 699
        and data["positives"] >= n
        and 2 <= data["units"] <= n
        and len(methods) == 7
        and set(pin["arms"][team]) == singles
        and 0 < stats["build_seconds"] <= 3600
        and 0 < data["rank_seconds"] <= pin["max_seconds"] == 1200
        and stats["first"]["loads"] == facts["jobs"] == 7
        and stats["steady"]["loads"] == 2957
        and set(stats["by_model"]) == set(facts["models"]),
        "Semantic index receipt",
    )
    for model, revision in facts["models"].items():
        costs = stats["by_model"][model]
        require("@" + revision + ":" in costs["representation"], "Representation")
        for role, count in (("passage", 1438), ("query", 44)):
            row = costs[role]
            require(
                row["loads"] == count
                and row["all_calls"] == count + 6
                and 0
                < row["p50"]
                <= row["p95"]
                <= row["max"]
                <= facts["policy"]["max_seconds"]
                and row["max"] <= row["seconds"] <= row["all_seconds"]
                and 0 < row["peak_kib"] <= 1024 * facts["policy"]["max_mib"],
                "Index budget",
            )
    cuts = data["cuts"]
    previous = dict.fromkeys(methods, 0)
    for k in ("1", "8", "16"):
        block = cuts[k]
        hits = block["hits"]
        union = block["any_single"]
        require(
            set(hits) == methods
            and all(type(v) is int and previous[m] <= v <= n for m, v in hits.items())
            and max(hits[m] for m in singles)
            <= union
            <= min(n, sum(hits[m] for m in singles))
            and set(block["exclusive"]) == singles
            and all(0 <= block["exclusive"][m] <= hits[m] for m in singles)
            and 0 <= block["team_only"] <= min(n - union, hits[team])
            and 0 <= block["lost_by_team"] <= union
            and hits[team] == union - block["lost_by_team"] + block["team_only"]
            and (k != "16" or block["team_only"] == 0),
            "Index hit accounting",
        )
        previous = hits
    hits = cuts["8"]["hits"]
    pairs = cuts["8"]["versus"]
    require(
        set(pairs) == methods - {team}
        and data["replication_signal"]
        == all(pairs[m]["interval"][0] > 0 for m in singles),
        "Index comparison",
    )
    for name, pair in pairs.items():
        require(
            pair["units"] == data["units"]
            and pair["n"] == n
            and pair["improved"] + pair["worse"] + pair["unchanged"] == n
            and 0 <= pair["improved"] <= min(hits[team], n - hits[name])
            and 0 <= pair["worse"] <= min(hits[name], n - hits[team])
            and pair["improved"] - pair["worse"] == hits[team] - hits[name]
            and pair["delta"] == (hits[team] - hits[name]) / n,
            "Index pairs",
        )
    for name in sorted(methods):
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=seal(facts["files"]),
                partition=facts["partition"],
                origin="cqadupstack-android",
                split="diagnostic",
                capability="embed",
                language="en",
                domain="duplicates",
                difficulty="2",
                risk="standard",
                hardware=facts["hardware"],
                channel="joint" if name != "bm25" else "reference",
                universe=n,
                eligible=n,
                budget=case_budget(facts["policy"], 4800),
            ),
            engine=facts["engine"],
            evaluator=pin["helpers"]["benchmarks/title_rank.py"],
            evidence=digest(path),
            preregistration=digest(plan),
            configuration=name,
            configuration_sha256=seal([pin, name]),
            metric="hit_at_8",
            score=hits[name] / n,
            direction="max",
            cases=n,
        )


def example_search():
    """Report top-eight availability and consumer decisions as separate measurements."""
    build = HERE / "banking-vectors-plan.json"
    facts = read(build)
    plan = HERE / "banking-plan.json"
    pin = read(plan)
    path = RESULTS / "banking.json"
    data = read(path)
    stats = data["stats"]
    require(
        pin["build"] == digest(build)
        and facts["protocol"] == LOCK
        and facts["delivery"] == digest(RESULTS / "delivery-reserved.json")
        and facts["prior"] == digest(RESULTS / "title-losses.json")
        and all(digest(HERE / k) == v for k, v in facts["helpers"].items())
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items())
        and data["plan"] == digest(plan)
        and not data["promotion"]
        and facts["sizes"] == {"query": 3080, "passage": 10003}
        and facts["overlap"] == 7
        and 0 < stats["build_seconds"] <= 3600
        and data["rank_seconds"] > 0
        and data["seconds"] > 0
        and data["rank_seconds"] + data["seconds"] <= pin["max_seconds"] == 1200
        and stats["first"]["loads"] == facts["jobs"] == 7
        and stats["steady"]["loads"] == 1631
        and set(stats["by_model"]) == set(facts["models"])
        and data["replication_signal"]
        == (
            data["full"]["replication_signal"]
            and data["disjoint"]["replication_signal"]
        ),
        "Support retrieval receipt",
    )
    for model, revision in facts["models"].items():
        costs = stats["by_model"][model]
        require("@" + revision + ":" in costs["representation"], "Representation")
        for role, count in (("passage", 626), ("query", 193)):
            row = costs[role]
            require(
                row["loads"] == count
                and row["all_calls"] == count + 6
                and 0
                < row["p50"]
                <= row["p95"]
                <= row["max"]
                <= facts["policy"]["max_seconds"]
                and row["max"] <= row["seconds"] <= row["all_seconds"]
                and 0 < row["peak_kib"] <= 1024 * facts["policy"]["max_mib"],
                "Support index budget",
            )

    evidence = digest(path)
    registration = digest(plan)
    for view in ("full", "disjoint"):
        block = data[view]
        n = block["n"]
        hits = block["hits"]
        methods = block["decisions"]
        require(
            n == (3080 if view == "full" else 3073)
            and block["intents"] == len(block["cases_by_intent"]) == 77
            and sum(block["cases_by_intent"]) == n
            and all(0 < x <= 40 for x in block["cases_by_intent"])
            and set(hits) == {*pin["arms"], "reserved"}
            and set(methods) == set(pin["deciders"])
            and sum(block["lists_consulted"].values())
            == sum(block["cascade_reasons"].values())
            == n
            and set(block["lists_consulted"]) <= {"1", "2", "3"}
            and set(block["cascade_reasons"])
            <= {"unanimous", "insufficient", "conflict"}
            and block["cascade_reasons"].get("unanimous", 0)
            == n - methods["cascade"]["withheld"]
            and methods["withhold"]["withheld"] == n,
            "Support split",
        )
        for name, cuts in hits.items():
            require(
                set(cuts) == ({"8"} if name == "reserved" else {"1", "8", "16"})
                and 0 <= cuts.get("1", 0) <= cuts["8"] <= cuts.get("16", n) <= n
                and all(
                    0 <= data["full"]["hits"][name][k] - v <= 3080 - n
                    for k, v in cuts.items()
                ),
                "Support hit rate",
            )
        controls = {
            *(m + ".unanimous" for m in pin["ordered"]),
            "reserved.unanimous",
            "consensus",
            "withhold",
        }
        require(
            set(block["cascade_savings"]) == controls
            and set(block["reserved_vs"]) == set(pin["arms"])
            and block["replication_signal"]
            == all(
                block["reserved_vs"][m]["interval"][0] > 0
                for m in [*pin["ordered"], pin["team"]]
            ),
            "Support controls",
        )
        for field in ("reserved_vs", "cascade_savings"):
            for name, pair in block[field].items():
                require(
                    pair["n"] == n
                    and pair["units"] == 77
                    and pair["improved"] + pair["worse"] + pair["unchanged"] == n
                    and min(pair["improved"], pair["worse"], pair["unchanged"]) >= 0,
                    "Support pair",
                )
                if field == "reserved_vs":
                    change = hits["reserved"]["8"] - hits[name]["8"]
                    require(change == pair["improved"] - pair["worse"], "Support wins")
                else:
                    change = (
                        methods[name]["cost"]["10"] - methods["cascade"]["cost"]["10"]
                    )
                require(pair["delta"] == change / n, "Paired sign")
        for name in sorted([*hits, *methods]):
            decision = None
            if name in methods:
                row = methods[name]
                good, bad, skip = (row[k] for k in ("correct", "wrong", "withheld"))
                accepted = good + bad
                require(
                    min(good, bad, skip) >= 0
                    and accepted + skip == n
                    and row["coverage"] == accepted / n
                    and row["precision"] == (good / accepted if accepted else None)
                    and row["cost"] == {str(w): w * bad + skip for w in (1, 10, 50)}
                    and all(
                        0 <= data["full"]["decisions"][name][k] - row[k] <= 3080 - n
                        for k in ("correct", "wrong", "withheld")
                    ),
                    "Support proposals",
                )
                if "." in name:
                    require(
                        good <= hits[name.split(".")[0]]["8"],
                        "Unretrieved correct vote",
                    )
                decision = Decisions(accepted=accepted, correct=good, failures=0)
            reference = name in ("bm25", "bm25.majority", "bm25.unanimous", "withhold")
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(facts["files"]),
                    partition=seal([facts["partition"], view]),
                    origin="banking77",
                    split="diagnostic",
                    capability="embed",
                    language="en",
                    domain="support-intent",
                    difficulty="2",
                    risk="standard",
                    hardware=facts["hardware"],
                    channel="reference" if reference else "joint",
                    universe=3080,
                    eligible=n,
                    budget=case_budget(facts["policy"], 4800),
                ),
                engine=facts["engine"],
                evaluator=pin["helpers"]["benchmarks/banking_score.py"],
                evidence=evidence,
                preregistration=registration,
                configuration=name,
                configuration_sha256=seal([pin, name]),
                metric="loss_per_source_10" if decision else "hit_at_8",
                score=(methods[name]["cost"]["10"] if decision else hits[name]["8"])
                / n,
                direction="min" if decision else "max",
                cases=n,
                decisions=decision,
            )


def missing_support():
    """Keep legitimate refusals outside the loss for omitted in-scope proposals."""
    plan = HERE / "banking-missing-plan.json"
    pin = read(plan)
    parent = HERE / "banking-plan.json"
    original = read(parent)
    facts = read(HERE / "banking-vectors-plan.json")
    path = RESULTS / "banking-missing.json"
    report = read(path)
    source = read(RESULTS / "banking.json")
    require(
        pin["original"] == digest(parent)
        and pin["adapter"] == digest(HERE / "banking_missing.py")
        and pin["removed"]
        == sorted(range(77), key=lambda i: seal(["banking77-missing", i]))[:15]
        and source["plan"] == digest(parent)
        and source["decisions"] == report["full"]
        and not pin.get("promotion")
        and not report["promotion"]
        and report["plan"] == digest(plan)
        and 0 < report["seconds"] <= pin["max_seconds"] == 1200
        and report["eligible"] == 2480
        and report["unsupported"] == 600
        and 0 < report["index_size"] < 10003
        and set(report["methods"]) == set(original["deciders"]),
        "Missing category receipt",
    )
    identity = digest(path)
    for name, row in report["methods"].items():
        known = row["supported"]
        yes, no, skip = (known[k] for k in ("correct", "wrong", "withheld"))
        false = row["unsupported_false"]
        rejected = row["unsupported_withheld"]
        total = yes + no + false
        require(
            min(yes, no, skip, false, rejected) >= 0
            and yes + no + skip == 2480
            and false + rejected == 600
            and known["precision"] == (yes / (yes + no) if yes + no else None)
            and known["coverage"] == (yes + no) / 2480
            and known["cost"] == {str(w): w * no + skip for w in (1, 10, 50)}
            and row["pooled_precision"] == (yes / total if total else None)
            and row["pooled_coverage"] == total / 3080
            and sum(row["supported_changes"].values()) == 2480
            and row["supported_changes"].get("withheld", 0) == skip
            and (name != "withhold" or not total),
            "Pooled precision",
        )
        reference = name in ("bm25.majority", "bm25.unanimous", "withhold")
        for metric, n, loss, decision in (
            (
                "loss_per_source_10",
                2480,
                known["cost"]["10"],
                Decisions(accepted=yes + no, correct=yes, failures=0),
            ),
            ("unsupported_false_rate", 600, false, None),
        ):
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(facts["files"]),
                    partition=seal([facts["partition"], report["partition"], metric]),
                    origin="banking77",
                    split="diagnostic",
                    capability="embed",
                    language="en",
                    domain="missing-support",
                    difficulty="3",
                    risk="standard",
                    hardware=facts["hardware"],
                    channel="reference" if reference else "joint",
                    universe=3080,
                    eligible=n,
                    budget=case_budget(facts["policy"], 4800),
                ),
                engine=facts["engine"],
                evaluator=pin["adapter"],
                evidence=identity,
                preregistration=digest(plan),
                configuration=name,
                configuration_sha256=seal([pin, name]),
                metric=metric,
                score=loss / n,
                direction="min",
                cases=n,
                decisions=decision,
            )


def _check_proposals(methods, n, m, source):
    for name, row in methods.items():
        local = row["supported"]
        yes, no, skip = (local[k] for k in ("correct", "wrong", "withheld"))
        false, reject = row["unsupported_false"], row["unsupported_withheld"]
        total = yes + no + false
        require(
            all(type(k) is int and k >= 0 for k in (yes, no, skip, false, reject))
            and yes + no + skip == n
            and false + reject == m
            and local["precision"] == (yes / (yes + no) if yes + no else None)
            and local["coverage"] == (yes + no) / n
            and local["cost"] == {str(w): w * no + skip for w in (1, 10, 50)}
            and row["cost"] == {str(w): w * (no + false) + skip for w in (1, 10, 50)}
            and row["pooled_precision"] == (yes / total if total else None)
            and row["pooled_coverage"] == total / (n + m)
            and (name != "withhold" or not total),
            f"{source} proposal counts",
        )


def _check_clinc_arm(block, pin, n, m):
    methods = block["methods"]
    parent = read(HERE / "banking-plan.json")
    require(
        block["eligible"] == n
        and block["unsupported"] == m
        and set(methods) == set(pin["deciders"])
        and set(block["hit_at_8"]) == {*parent["arms"], "reserved"}
        and all(0 <= v <= n for v in block["hit_at_8"].values())
        and set(block["savings"]) == set(pin["controls"]),
        "CLINC populations",
    )
    _check_proposals(methods, n, m, "CLINC")
    focal = methods[pin["primary"]]
    eligible = [
        k + ".unanimous"
        for k in parent["ordered"]
        if (methods[k + ".unanimous"]["pooled_precision"] or 0) >= 0.98
    ]
    for k, g in block["savings"].items():
        _check_proposal_gain(g, methods[k], focal, n + m)
    require(
        block["qualifying_singles"] == eligible
        and block["signal"]
        == (
            (focal["pooled_precision"] or 0) >= 0.98
            and focal["unsupported_false"] < methods["cascade"]["unsupported_false"]
            and bool(eligible)
            and all(block["savings"][k]["interval"][0] > 0 for k in eligible)
        ),
        "CLINC criterion",
    )


def _check_proposal_gain(g, before, after, n, units=151):
    require(
        g["n"] == n
        and g["units"] == units
        and g["improved"] + g["worse"] + g["unchanged"] == n
        and g["delta"] == (before["cost"]["10"] - after["cost"]["10"]) / n
        and g["interval"][0] <= g["interval"][1],
        "Paired proposal gain",
    )


def clinc_support():
    """Only count each arm once. Disjoint view is a sensitivity check."""
    plan = HERE / "clinc-plan.json"
    pin = read(plan)
    build = HERE / "clinc-vectors-plan.json"
    facts = read(build)
    path = RESULTS / "clinc.json"
    report = read(path)
    stats = report["stats"]
    views = report["views"]
    require(
        facts["protocol"] == LOCK
        and facts["outside"] == 42
        and pin["build"] == digest(build)
        and pin["previous"] == digest(HERE / "banking-plan.json")
        and facts["delivery"] == digest(RESULTS / "delivery-banking.json")
        and facts["prior"] == digest(RESULTS / "banking-missing.json")
        and all(
            digest(HERE / k) == v
            for k, v in {**facts["helpers"], **pin["helpers"]}.items()
        )
        and pin["arms"] == {"known": 15000, "plus": 15250}
        and report["plan"] == digest(plan)
        and not report["promotion"]
        and set(views) == {"full", "disjoint"}
        and report["replication_signal"]
        == all(v["arms"]["known"]["signal"] for v in views.values())
        and 0 < report["seconds"] <= pin["max_seconds"] == 1200
        and 0 < stats["build_seconds"] <= 3600
        and stats["first"]["loads"] == facts["jobs"] == 7
        and stats["steady"]["loads"] == 2589
        and set(stats["by_model"]) == set(facts["models"]),
        "CLINC receipt",
    )
    for costs in stats["by_model"].values():
        for role, count in (("passage", 954), ("query", 344)):
            cost = costs[role]
            require(
                cost["loads"] == count
                and cost["all_calls"] == count + 6
                and 0
                < cost["p50"]
                <= cost["p95"]
                <= cost["max"]
                <= facts["policy"]["max_seconds"]
                and cost["max"] <= cost["seconds"] <= cost["all_seconds"]
                and 0 < cost["peak_kib"] <= 1024 * facts["policy"]["max_mib"],
                "CLINC budget",
            )
    for view, block in views.items():
        arms = block["arms"]
        n, m = arms["known"]["eligible"], arms["known"]["unsupported"]
        require(
            set(arms) == set(pin["arms"])
            and n <= 4500
            and m <= 1000
            and n + m == (5500 if view == "full" else 5498)
            and set(block["savings_with_outside_examples"]) == set(pin["deciders"]),
            "CLINC queries",
        )
        for arm in arms.values():
            _check_clinc_arm(arm, pin, n, m)
        for k, g in block["savings_with_outside_examples"].items():
            _check_proposal_gain(
                g, arms["known"]["methods"][k], arms["plus"]["methods"][k], n + m
            )

    evidence = digest(path)
    registration = digest(plan)
    for arm, block in views["full"]["arms"].items():
        yield from _proposal_records(
            block,
            arm,
            pin,
            facts,
            evidence,
            registration,
            pin["helpers"]["clinc_score.py"],
            "clinc-oos",
            "en",
            facts["partition"],
        )


def _proposal_records(
    block,
    arm,
    pin,
    facts,
    evidence,
    registration,
    evaluator,
    origin,
    language,
    partition,
    *,
    case_seconds=4800,
):
    for name, row in block["methods"].items():
        reference = name in ("bm25.majority", "bm25.unanimous", "withhold")
        local = row["supported"]
        decisions = Decisions(
            accepted=block["eligible"] - local["withheld"],
            correct=local["correct"],
            failures=0,
        )
        for metric, n, loss, decision in (
            ("loss_per_source_10", block["eligible"], local["cost"]["10"], decisions),
            (
                "unsupported_false_rate",
                block["unsupported"],
                row["unsupported_false"],
                None,
            ),
        ):
            if not n:
                continue
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=seal(facts["files"]),
                    partition=seal([partition, metric]),
                    origin=origin,
                    split="diagnostic",
                    capability="embed",
                    language=language,
                    domain="open-set",
                    difficulty="3",
                    risk="standard",
                    hardware=facts["hardware"],
                    channel="reference" if reference else "joint",
                    universe=block["eligible"] + block["unsupported"],
                    eligible=n,
                    budget=case_budget(facts["policy"], case_seconds),
                ),
                engine=facts["engine"],
                evaluator=evaluator,
                evidence=evidence,
                preregistration=registration,
                configuration=arm + "." + name,
                configuration_sha256=seal([pin, arm, name]),
                metric=metric,
                score=loss / n,
                direction="min",
                cases=n,
                decisions=decision,
            )


def spoken_requests():
    """Five-fold review of supplied transcripts, separate from audio recognition."""
    plan = HERE / "minds-plan.json"
    build = HERE / "minds-vectors-plan.json"
    path = RESULTS / "minds.json"
    pin, facts, report = map(read, (plan, build, path))
    stats = report["stats"]
    views = report["views"]
    require(
        facts["protocol"] == LOCK
        and pin["build"] == digest(build)
        and pin["prior"] == digest(HERE / "banking-plan.json")
        and facts["prior"] == digest(RESULTS / "clinc.json")
        and facts["delivery"] == digest(RESULTS / "delivery-openset.json")
        and facts["withheld"]
        == sorted(range(14), key=lambda k: seal(["minds14-outside", k]))[:3]
        and all(
            digest(HERE / k) == v
            for k, v in {**facts["helpers"], **pin["helpers"]}.items()
        )
        and report["plan"] == digest(plan)
        and not report["promotion"]
        and report["repeat"] == all(v["open"]["signal"] for v in views.values())
        and set(views) == set(facts["locales"])
        and facts["locales"] == {"pt-PT": 604, "en-US": 563}
        and 0 < report["seconds"] <= 1200
        and 0 < stats["build_seconds"] <= 3600
        and stats["first"]["loads"] == facts["jobs"] == 7
        and stats["steady"]["loads"] == 285
        and set(stats["by_model"]) == set(facts["models"]),
        "MInDS receipt",
    )
    for costs in stats["by_model"].values():
        for role in ("query", "passage"):
            cost = costs[role]
            require(
                cost["loads"] == 73
                and cost["all_calls"] == 79
                and 0 < cost["p50"] <= cost["p95"] <= cost["max"] <= 60
                and 0 < cost["peak_kib"] <= 1024 * facts["policy"]["max_mib"],
                "MInDS budget",
            )
    evidence, registration = digest(path), digest(plan)
    for locale, size in facts["locales"].items():
        blocks = views[locale]
        require(
            set(blocks) == {"open", "closed"}
            and blocks["open"]["classes"] == blocks["closed"]["classes"]
            and [t for _, t in blocks["open"]["folds"]]
            == [t for _, t in blocks["closed"]["folds"]],
            "Shared split",
        )
        for arm, block in blocks.items():
            n, m = block["eligible"], block["unsupported"]
            classes = block["classes"]
            methods = block["methods"]
            require(
                n + m == sum(classes.values()) == size
                and set(classes) == {str(i) for i in range(14)}
                and m
                == (
                    0
                    if arm == "closed"
                    else sum(classes[str(k)] for k in facts["withheld"])
                )
                and len(block["folds"]) == 5
                and sum(s for s, _ in block["folds"]) == 4 * n
                and sum(t for _, t in block["folds"]) == size
                and all(0 < s <= size - t < size for s, t in block["folds"])
                and set(methods) == set(pin["deciders"])
                and set(block["savings"])
                == {
                    *pin["controls"],
                    "cascade",
                    "consensus",
                    "bm25-paraphrase-minilm.unanimous",
                },
                "MInDS folds",
            )
            _check_proposals(methods, n, m, "MInDS")
            focal = methods[pin["primary"]]
            for k, g in block["savings"].items():
                _check_proposal_gain(g, methods[k], focal, size, units=14)
            require(
                block["signal"]
                == (
                    (focal["pooled_precision"] or 0) >= 0.98
                    and focal["unsupported_false"]
                    < methods["cascade"]["unsupported_false"]
                    and all(
                        block["savings"][k]["interval"][0] > 0 for k in pin["controls"]
                    )
                ),
                "MInDS criterion",
            )
            yield from _proposal_records(
                block,
                arm,
                pin,
                facts,
                evidence,
                registration,
                pin["helpers"]["minds_trial.py"],
                "minds14",
                locale,
                [facts["partition"], facts["folds"], locale, arm],
            )


def _check_service_view(block, pin, size):
    n, m = block["eligible"], block["unsupported"]
    methods = block["methods"]
    require(
        n > 0
        and m >= 0
        and n + m == size
        and set(methods) == set(pin["deciders"])
        and set(block["savings"]) == set(pin["controls"])
        and set(block["hit_at_8"]) == {"dense", "lex", "pair"}
        and 0 <= block["rare_eligible"] <= n
        and set(block["rare_correct"]) == set(methods)
        and all(
            0 <= v <= min(block["rare_eligible"], methods[k]["supported"]["correct"])
            for k, v in block["rare_correct"].items()
        )
        and all(0 <= v <= n for v in block["hit_at_8"].values()),
        "Service counts",
    )
    _check_proposals(methods, n, m, "HINT3")
    focal = methods[pin["primary"]]
    for k, g in block["savings"].items():
        _check_proposal_gain(g, methods[k], focal, size, units=block["units"])
    signal = (
        (focal["pooled_precision"] or 0) >= 0.98
        and focal["pooled_coverage"] >= 0.30
        and all(g["interval"][0] > 0 for g in block["savings"].values())
    )
    require(block["signal"] == signal, "HINT3 criterion")


def service_requests():
    """Only original test sets count. The disjoint check is a sensitivity analysis."""
    plan = HERE / "hint-plan.json"
    build = HERE / "hint-vectors-plan.json"
    path = RESULTS / "hint.json"
    pin, facts, report = map(read, (plan, build, path))
    services = report["services"]
    stats = report["stats"]
    require(
        facts["protocol"] == LOCK
        and pin["build"] == digest(build)
        and report["plan"] == digest(plan)
        and not report["promotion"]
        and pin["primary"] == "pair.unanimous"
        and pin["controls"] == ["e5.unanimous", "bm25.unanimous"]
        and facts["prior"] == digest(RESULTS / "open-transfer.json")
        and facts["delivery"] == digest(RESULTS / "delivery-rankreply.json")
        and all(
            digest(HERE / k) == v
            for k, v in {**facts["helpers"], **pin["helpers"]}.items()
        )
        and set(stats) == set(pin["arms"]) == {"single", "team"}
        and set(services)
        == set(facts["sizes"])
        == {"curekart", "powerplay11", "sofmattress"}
        and report["transport"]["fusions"]
        == sum(n for _, n in facts["sizes"].values())
        == 2371
        and report["transport"]["controls"] == 18
        and report["repeat"]
        == all(
            v["full"]["signal"] and (v["disjoint"] is None or v["disjoint"]["signal"])
            for v in services.values()
        ),
        "HINT3 registration",
    )
    for record in stats.values():
        require(
            0 < record["build_seconds"] <= 1800
            and 0 < record["seconds"] <= 600
            and record["first"]["loads"] == facts["jobs"] == 5
            and record["steady"]["loads"] == 233
            and facts["batches"] == 238
            and set(record["by_model"]) == {facts["provider"]}
            and set(record["search_seconds"])
            == set(record["service_batch_seconds"])
            == set(services)
            and all(v > 0 for v in record["search_seconds"].values())
            and sum(record["search_seconds"].values()) <= record["seconds"],
            "HINT3 runtime",
        )
        for role, n in (("passage", 89), ("query", 149)):
            cost = record["by_model"][facts["provider"]][role]
            require(
                cost["loads"] == n
                and cost["all_calls"] == n + 18
                and 0 < cost["p50"] <= cost["p95"] <= cost["max"] <= 60
                and 0 < cost["peak_kib"] <= 1024 * facts["policy"]["max_mib"],
                "HINT3 usage",
            )
    for service, view in services.items():
        size = facts["sizes"][service][1]
        duplicate = view["overlap"]
        require(
            0 <= duplicate < size
            and (view["disjoint"] is None) == (duplicate == 0)
            and 0 <= view["rare_classes"] <= view["classes"],
            "Overlap",
        )
        if duplicate:
            _check_service_view(view["disjoint"], pin, size - duplicate)
        block = view["full"]
        _check_service_view(block, pin, size)
        yield from _proposal_records(
            block,
            service,
            pin,
            facts,
            digest(path),
            digest(plan),
            pin["helpers"]["hint_score.py"],
            "hint3",
            "en",
            [facts["partition"], service],
            case_seconds=2400,
        )


def centered_lines():
    """Only direct requests. Five paired layouts per source, one evaluation view."""
    from statistics import median

    path = RESULTS / "dense.json"
    plan = HERE / "dense-plan.json"
    data, pin = read(path), read(plan)
    receipt = data["receipt"]
    require(
        data["protocol"] == pin["protocol"] == LOCK
        and receipt["plan"] == data["machine"]["plan"] == digest(plan)
        and data["scorer"] == digest(HERE / "dense_score.py")
        and all(digest(HERE / k) == v for k, v in pin["programs"].items())
        and len(receipt["files"]) == 30
        and len(set(receipt["files"])) == 30
        and len(pin["sources"]) == 3
        and len(pin["arms"]) == 4
        and len(pin["views"]) == 5
        and set(data["results"]) == set(pin["sources"]) | {"pooled"},
        "Dense alignment study",
    )
    budget = case_budget(pin["policy"], None)
    refusals = 0
    for app, src in pin["sources"].items():
        views = data["results"][app]
        require(views.keys() == pin["views"].keys(), "Missing view")
        for view, item in views.items():
            require(
                sorted(item["costs"]) == sorted(pin["arms"])
                and set(item["methods"]) == set(pin["arms"]) | {"lexical"},
                "Missing method",
            )
            for arm, cost in item["costs"].items():
                name, mode = arm.rsplit("-", 1)
                m = item["methods"][arm]
                n = m["sources"]
                eligible = m["available"]
                a = m["accepted"]
                wrong = m["wrong"]
                missing = m["on_missing"]
                omitted = m["skipped"]
                require(
                    n == 160
                    and eligible == 2 * pin["views"][view]
                    and 0 <= a <= n
                    and 0 <= missing <= min(n - eligible, wrong)
                    and 0 <= m["correct"] == a - wrong <= eligible
                    and 0 <= omitted == eligible - a + missing
                    and m["loss"] == 10 * wrong + omitted
                    and m["precision"] == (m["correct"] / a if a else None)
                    and m["coverage"] == a / n,
                    "Pair accounting",
                )
                parity = (
                    3
                    if arm == "e5-small-centered" and view in ("complete", "disjoint")
                    else 0
                )
                withheld = sum("abstention" in r for r in cost)
                refusals += withheld
                require(
                    len(cost) == 2
                    and sum(r["parity"] for r in cost) == parity
                    and all(
                        0 < r["seconds"] <= budget.seconds
                        and 0 < r["peak"] <= budget.mib * 1024
                        and r["denials"] == 3
                        and r["loads"] == 2
                        and r["steps"] == 11 <= budget.steps
                        for r in cost
                    )
                    and (2 - withheld) * (48 if mode == "centered" else 1)
                    <= a
                    <= (2 - withheld) * 80,
                    "Batch accounting",
                )
                times = [r["seconds"] * 1000 for r in cost]
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=src["dataset"],
                        partition=seal([src["partition"], pin["partition"], view]),
                        origin=app,
                        split="evaluation" if view == "complete" else "diagnostic",
                        capability="align",
                        language="en-pt",
                        domain="lines." + view,
                        difficulty="2-4",
                        risk="standard",
                        hardware=data["machine"]["hardware"],
                        channel="analyze",
                        budget=budget,
                        universe=src["universe"],
                        eligible=n,
                    ),
                    engine=pin["engine"],
                    evaluator=data["scorer"],
                    preregistration=digest(plan),
                    evidence=digest(path),
                    configuration=arm,
                    configuration_sha256=seal(
                        [name, pin["models"][name], mode, "line", "pool"]
                    ),
                    metric="loss_per_source_10",
                    direction="min",
                    score=m["loss"] / n,
                    cases=n,
                    decisions=Decisions(
                        accepted=a,
                        correct=m["correct"],
                        failures=0,
                        traced=n,
                        exact_generation=0,
                        budget_violations=0,
                        empty_successes=0,
                    ),
                    resources=Resources(
                        p50_ms=median(times),
                        p95_ms=max(times),
                        total_ms=sum(times),
                        max_rss_kib=max(r["peak"] for r in cost),
                    ),
                )
    require(
        data["counts"]
        == {
            "analyze": 120,
            "preview": 120,
            "denials": 360,
            "parity": 18,
            "abstentions": refusals,
        },
        "Campaign totals",
    )
