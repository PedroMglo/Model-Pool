"""Distinguish a consumer's acceptance decision from the MCP ranking it uses."""

from additional_records import case_budget
from check import LOCK, digest, require
from shortlist_score import CHARGES, PLAN, RAW, REPORT, read, score

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal


def records():
    pin = read(PLAN)
    results = score(read(RAW))
    require(results == read(REPORT), "UI lookup audit")
    for app, data in results["applications"].items():
        source = pin["sources"][app]
        for lang, direction in data["directions"].items():
            for method, r in direction["methods"].items():
                cost = r["cost"]
                n = direction["n"]
                models = [
                    (name, pin["models"][name])
                    for arm in CHARGES[method]
                    for name in pin["arms"][arm]
                ]
                yield Experiment(
                    scope=Scope(
                        protocol=LOCK,
                        dataset=source["dataset"],
                        partition=seal([pin["partition"], app, lang]),
                        origin=app,
                        split="dev" if app == "make" else "evaluation",
                        capability="rerank",
                        language="pt-PT" if lang == "pt" else "en",
                        domain="ui-translation-lookup",
                        difficulty="2",
                        risk="standard",
                        hardware=pin["hardware"],
                        budget=case_budget(pin["policy"], 60),
                        channel="joint" if cost else "reference",
                        universe=source["short_disjoint"],
                        eligible=n,
                    ),
                    engine=pin["engine"],
                    evaluator=results["adapter"],
                    evidence=digest(REPORT),
                    configuration=method,
                    configuration_sha256=seal(
                        [
                            pin["wheel"],
                            pin["policy"],
                            models,
                            method,
                            results["threshold"] if method == "margin" else None,
                        ]
                    ),
                    metric="loss_per_lookup_10",
                    direction="min",
                    score=r["loss"] / n,
                    cases=n,
                    decisions=Decisions(
                        accepted=r["accepted"],
                        correct=r["correct"],
                        failures=0,
                        traced=n if cost else None,
                        budget_violations=0 if cost else None,
                    ),
                    resources=Resources(**cost) if cost else None,
                    preregistration=digest(PLAN),
                )
