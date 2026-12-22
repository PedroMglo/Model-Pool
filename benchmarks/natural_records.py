"""Audit bilingual entity extraction and line alignment without access to private texts."""

from itertools import product
from statistics import median

from additional_records import RESULTS, case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PINS = {
    "ner-pair": (
        "c1290925549edb9deab314e90833eb6feb2f612a4564d24cd770e561eca39de6",
        "e93bdf4741ddee91af7e637329141253101c67e40bdf36d6809cda59ed37b8f1",
    ),
    "line-pair": (
        "4d3a405082d37ab76fcbf84d6eee342186d258c24cdab472b247a9298318c533",
        "d4a21343ab987ad76b3b73029adede420f7476fb1c77fe01811c05ff0515a18a",
    ),
    "ner-replay": (
        "07f1ef114986cee4d1c622c815db23c857a5585b2851dead3a8bd0ef8f9fff81",
        "4352e19a1515403c96b3cc539a70e93a4b5d0ffd848ccd5fa9fd3dacb69b9070",
    ),
    "line-replay": (
        "c0252a9fa03562337dc54f0c9910ad39b9718231e5d68d6643abe3fdae539ae6",
        "04217e89e0d7553f80008129997eaac09cad832cee758c64bcf600a35645cd42",
    ),
}


def load(study):
    plan = HERE / (study + "-plan.json")
    report = RESULTS / (study + ".json")
    require((digest(plan), digest(report)) == PINS[study], "Plan or report changed")
    pin, data = read(plan), read(report)
    kind, stage = study.split("-")
    build = "jsonkeys" if stage == "pair" else "naturalview"
    lock = data["lock"]
    expected = {"ner-pair": (2, 19, 18), "ner-replay": (1, 18, 18)}
    servers, workers, files = expected.get(study, (3, 64, 24))
    require(
        lock["plan"] == digest(plan)
        and pin["protocol"] == LOCK
        and pin["wheel"]
        == read(RESULTS / ("offline-" + build + ".json"))["installation"]["candidate"][
            "wheel"
        ]
        and pin["installed"] == 56
        and pin["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and all(
            digest(HERE / k) == v
            for source in ("files", "helpers")
            for k, v in pin[source].items()
        )
        and lock["events"]
        == {"started": servers + workers, "worker": workers, "server": servers}
        and len(lock["files"]) == files
        and data["scorer"] == digest(HERE / "natural_score.py")
        and data["promotion"] is False,
        "Provenance",
    )
    if study == "ner-pair":
        path = HERE / "ner-resume-plan.json"
        recovery = read(path)
        require(
            lock["recovery"]
            == digest(path)
            == "7bd86d55da3f2386b75bd65c9d3baafd08f45986a76a8449b80f71fcf60c7d54"
            and recovery["script"] == digest(HERE / "ner_resume.py")
            and recovery["plan"] == lock["plan"]
            and len(recovery["files"]) == 8
            and recovery["files"].items() <= lock["files"].items(),
            "Interrupted run",
        )
    if stage == "replay":
        require(
            (pin["first_plan"], pin["baseline"]) == PINS[kind + "-pair"]
            and pin["adapter"] == digest(HERE / "natural_replay.py")
            and pin["transport"] == digest(HERE / "ner_resume.py")
            and pin["scorer"] == data["scorer"],
            "Replay",
        )
    return pin, data


def population(pin, entities):
    langs = ("en", "pt")
    if entities:
        return {
            (source, labels, lang)
            for source in (*pin["sample"], "empty")
            for labels in (langs if source == "multi" else ("en",))
            for lang in langs
        }
    return set(product(pin["sources"], pin["tracks"], pin["arms"], langs))


def entities_check(pin, key, runs, q):
    src, language, _ = key
    empty = src == "empty"
    n = len(pin["negative"]) if empty else pin["sample"][src]["n"]
    labels = (
        1
        if empty
        else len(
            pin["translated"] if language == "pt" else pin["sample"][src]["labels"]
        )
    )
    require(
        n == q["texts"]
        and [r["part"] for r in runs] == list(range(0, labels, 16))
        and all(
            r["loads"] == 1
            and r["batches"] == (n + 15) // 16
            and r["status"] == ("abstain" if empty else "ok")
            and (r["mentions"] == 0) == empty
            for r in runs
        )
        and q["predicted"] == sum(r["mentions"] for r in runs)
        and 0 <= q["no_hits"] <= n
        and 0 <= q["exact"] <= n,
        "Entity batches",
    )
    if empty:
        require(
            q["no_hits"] == q["exact"] == n
            and q["targets"] == q["correct"] == 0
            and q["f1"] is None,
            "Negative control",
        )
        return "synthetic-person", seal(pin["negative"]), "empty_refusal_rate", 1.0
    require(
        0 <= q["correct"] <= min(q["predicted"], q["targets"])
        and q["f1"] == 2 * q["correct"] / (q["predicted"] + q["targets"]),
        "Span metric",
    )
    return (
        ("multinerd-pt" if src == "multi" else "crossner"),
        pin["sample"][src]["origin"],
        "span_f1",
        q["f1"],
    )


def line_check(g):
    _, track, arm, _ = g["key"]
    loads = 4 if arm == "consensus" else 2
    require(g["loads"] == loads and g["steps"] == 2 * loads + 1, "Alignment steps")
    for mode in ("quality", "filtered", "lexical", "lexical_filtered"):
        q = g[mode]
        require(
            q["n"] == 32
            and q["targets"] == (32 if track == "original" else 24)
            and 0 <= q["correct"] <= min(q["accepted"], q["targets"]) <= 32
            and q["accepted"] <= 32
            and 0
            <= q["wrong_on_missing"]
            <= min(32 - q["targets"], q["accepted"] - q["correct"])
            and q["f1"] == 2 * q["correct"] / (q["accepted"] + q["targets"]),
            "Alignment metric",
        )


def experiments(study, pin, data):
    policy = pin["policy"]
    entities = study.startswith("ner-")
    pending = population(pin, entities)
    for g in data["groups"]:
        key = tuple(g["key"])
        require(key in pending, "Unexpected group")
        pending.remove(key)
        src, lang = key[0], key[-1]
        q = g["quality"]
        if entities:
            runs = g["runs"]
            origin, dataset, metric, score = entities_check(pin, key, runs, q)
            n = q["texts"]
            domain = "entity-" + src
            arm = "gliner-multi-" + key[1]
            engine = pin["engine"]
            # A text can contain multiple spans. None is a binary acceptance.
            accepted = correct = 0
        else:
            line_check(g)
            runs = [g]
            origin, dataset = src, seal(pin["sources"][src])
            n = q["n"]
            domain = "line-" + key[1]
            arm = key[2]
            engine = pin["engines"][arm]
            metric, score = "alignment_f1", q["f1"]
            accepted, correct = q["accepted"], q["correct"]
        for r in runs:
            parts = (src, r["part"], *key[1:]) if entities else key
            require(
                "-".join(map(str, parts)) + ".json" in data["lock"]["files"]
                and r["selected"]
                and r["trace"]
                and r["structured"]
                and 0 < r["wall"] <= r["case"] < pin["case_seconds"]
                and r["wall"] < policy["max_seconds"]
                and 0 < r["peak"] <= policy["max_mib"] * 1024,
                "Invalid execution",
            )
        times = [r["wall"] * 1000 for r in runs]
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=dataset,
                partition=seal([pin["sample"].get(src, pin.get("negative")), domain]),
                origin=origin,
                split="replay" if study.endswith("replay") else "diagnostic",
                capability="extract_entities" if entities else "align",
                language=lang,
                domain=domain,
                difficulty="2",
                risk="standard",
                hardware=pin["hardware"],
                channel="ask",
                budget=case_budget(policy, pin["case_seconds"]),
                universe=n,
                eligible=n,
            ),
            engine=engine,
            evaluator=data["scorer"],
            evidence=seal([PINS[study][1], g]),
            preregistration=PINS[study][0],
            configuration=arm,
            configuration_sha256=seal(
                [
                    pin["wheel"],
                    pin["models"],
                    arm,
                    policy,
                    pin["prompts"][lang],
                    pin.get("translated"),
                ]
            ),
            metric=metric,
            direction="max",
            score=score,
            cases=n,
            decisions=Decisions(
                accepted=accepted,
                correct=correct,
                failures=0,
                unambiguous=len(runs),
                selected_correctly=len(runs),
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
                total_ms=sum(times),
                p50_ms=median(times),
                p95_ms=max(times),
                max_rss_kib=max(r["peak"] for r in runs),
            ),
        )

    require(not pending, "Missing group")


def records():
    for study in PINS:
        yield from experiments(study, *load(study))
