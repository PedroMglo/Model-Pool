"""Direct media diagnostics with separate instruction and source languages."""

import math
from statistics import median

from additional_records import case_budget, read
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PINS = {
    "av-pair": (
        "919a1cb481e76612a42f1df2ef6a5ad43cd422066e7016f958df79148c8b0fc4",
        "1871b9372bacbbdab20102c7b3a5d624eee9baa010524105ea0cec24f8de2276",
    ),
    "av-replay": (
        "f84d1dd8b58ba993bfb605f80b835e2fe61c1dc5b6b2e082b1f07e5e11560b17",
        "6ffb9611846c8031483120655087f40f69b1c09c050dfcac0a5e53d2111ebd17",
    ),
    "visual-pair": (
        "114e1658ac3667fb5827547d5f8e2021fd3649a87d3a373bb0d153e87c24c1ff",
        "4ea401b37a5db3f17c8e541e1fb13bacf582e8b3ec8394a74b5b3c51e6ae9db9",
    ),
}
CAPS = {
    "auto": "transcribe",
    "hint": "transcribe",
    "speech": "transcribe",
    "video": "analyze_video",
    "objects": "detect_objects",
    "visual": "embed_image",
}


def load(study):
    plan = HERE / (study + "-plan.json")
    report = HERE / "results" / (study + ".json")
    pin, data = read(plan), read(report)
    build = "headerfix" if study == "av-pair" else "avtext"
    installation = read(HERE / "results" / f"offline-{build}.json")["installation"]
    image = study == "visual-pair"
    n = 128 if image else 64
    require(
        (digest(plan), digest(report)) == PINS[study]
        and digest(plan) == data["lock"]["plan"]
        and pin["wheel"] == installation["candidate"]["wheel"]
        and pin["installed"] == 56
        and pin["protocol"] == LOCK
        and data["promotion"] is False
        and pin["network"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and all(
            digest(HERE / k) == h for k, h in {**pin["helpers"], **pin["files"]}.items()
        )
        and data["lock"]["events"] == {"started": n + 1, "worker": n, "server": 1}
        and len(data["lock"]["files"]) == n,
        "Sealed media study",
    )
    if image:
        require(digest(HERE / "open-image-files.json") == pin["dataset"], "Inventory")
    else:
        require(
            data["scorer"] == digest(HERE / "av_score.py")
            and data["reader"] == digest(HERE / "av_refs.py"),
            "Scorer",
        )
    if study == "av-replay":
        require(
            (pin["first_plan"], pin["baseline"]) == PINS["av-pair"]
            and pin["replay"] == digest(HERE / "av_replay.py"),
            "Replay baseline",
        )
    return pin, data


def outcome(arm, lang, rows, summary):
    if arm == "objects":
        boxes = summary["boxes"]
        raw = boxes["raw"]
        tp, fp, fn = raw["tp"], raw["fp"], raw["fn"]
        require(
            boxes["counts"]["images"] == len(rows)
            and tp + fn == boxes["counts"]["targets"]
            and raw["f1"] == 2 * tp / (2 * tp + fp + fn),
            "Box mass",
        )
        return "box_micro_f1", "max", raw["f1"]
    if arm == "visual":
        r = summary["retrieval"]
        require(r["n"] == len(rows) and 0 <= r["shared"] <= r["n"], "Retrieval mass")
        return "shared_class_at_one", "max", r["shared"] / r["n"]
    stats = summary[arm][lang]
    edits = sum(r["errors"]["edits"] for r in rows)
    words = sum(r["errors"]["words"] for r in rows)
    require(
        stats["requests"] == stats["complete"] == len(rows)
        and stats["language"] == sum(r["language"] for r in rows)
        and stats["visible"] == sum(r["visible_segments"] for r in rows)
        and stats["segments"] == sum(r["segments"] for r in rows)
        and stats["errors"]["edits"] == edits
        and stats["errors"]["words"] == words
        and stats["wer"] == edits / words,
        "Speech mass",
    )
    return "word_error_rate", "min", edits / words


def experiments(study, pin, data):
    image = study == "visual-pair"
    groups = data["groups"]
    require(
        set(groups)
        == set(pin["prompts"])
        == ({"visual", "objects"} if image else {"video", "speech", "auto", "hint"}),
        "Arms",
    )
    policy = pin["policy"]
    for arm, group in groups.items():
        lecture = arm in ("speech", "video")
        corpus = "lecture" if lecture else "falar"
        sample = pin["sample"] if image else pin["sample"][corpus]
        n = 32 if image else (4 if lecture else 12)
        require(len(sample) == n and set(group) == {"pt", "en"}, "Population")
        for lang, rows in group.items():
            require(len(rows) == n, "Case count")
            for i, r in enumerate(rows):
                key = ([] if image else [corpus]) + [i, arm, lang]
                refused = r["status"] in ("abstain", "error")
                require(
                    r["key"] == key
                    and "-".join(map(str, key)) + ".json" in data["lock"]["files"]
                    and r["trace"]
                    and r["selected"] is True
                    and 0 < r["wall"] <= r["case"] < pin["case_seconds"]
                    and r["wall"] < policy["max_seconds"]
                    and 0 < r["peak"] <= 1024 * policy["max_mib"]
                    and (
                        (refused and arm == "objects" and r["error"] == "empty_result")
                        or (
                            r["status"] == "ok"
                            and not r["error"]
                            and r["loads"] == (2 if arm == "video" else 1)
                        )
                    ),
                    "Incomplete trace or invalid execution",
                )
            name, direction, value = outcome(arm, lang, rows, data["summary"])
            times = sorted(r["wall"] for r in rows)
            yield Experiment(
                scope=Scope(
                    protocol=LOCK,
                    dataset=pin["dataset"]
                    if image
                    else pin["manifest" if lecture else "falar"],
                    partition=seal(sample),
                    origin="Open-Images"
                    if image
                    else ("MIT-OCW" if lecture else "FalAR"),
                    split="replay" if study == "av-replay" else "diagnostic",
                    capability=CAPS[arm],
                    language=lang,
                    domain="photographs"
                    if image
                    else ("lecture-en" if lecture else "parliament-pt"),
                    difficulty="3",
                    risk="standard",
                    hardware=pin["hardware"],
                    channel="ask",
                    budget=case_budget(policy, pin["case_seconds"]),
                    universe=n,
                    eligible=n,
                ),
                engine=pin["engine"],
                evaluator=pin["files"]["visual_score.py"] if image else data["scorer"],
                evidence=seal([PINS[study][1], arm, lang, rows]),
                preregistration=PINS[study][0],
                configuration=arm,
                configuration_sha256=seal(
                    [
                        pin["wheel"],
                        pin["models"],
                        policy,
                        pin["prompts"][arm][lang],
                        pin.get("query"),
                    ]
                ),
                metric=name,
                direction=direction,
                score=value,
                cases=n,
                decisions=Decisions(
                    accepted=0,
                    correct=0,
                    failures=sum(r["status"] == "error" for r in rows),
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
                    total_ms=sum(times) * 1000,
                    p50_ms=median(times) * 1000,
                    p95_ms=times[math.ceil(0.95 * n) - 1] * 1000,
                    max_rss_kib=max(r["peak"] for r in rows),
                ),
            )


def records():
    for study in PINS:
        yield from experiments(study, *load(study))
