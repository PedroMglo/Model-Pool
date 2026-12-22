"""Test fixed-volume review a second time without repeated utterances."""

import asyncio
import fcntl
import json
import sys
import time

import topic_trial as t
from check import HERE, call, digest, require, server
from intent_examples import normalize
from topic_records import REPORT, SHA

from examples.topic_review import review
from model_pool_mcp.qualification import seal

PLAN = HERE / "topic-repeat-plan.json"
FOLDER = t.WORK / "repeat"
QUOTAS = {"daily-en": 6, "daily-pt": 18, "devices-en": 8, "devices-pt": 22}


def prepare():
    raw, first = t.inventory()
    require(
        digest(REPORT) == SHA and t.freeze(first) == json.loads(t.PLAN.read_bytes()),
        "Baseline",
    )
    prior = json.loads(REPORT.read_bytes())
    require(
        all(
            v == 2 * prior["panels"][k]["methods"]["team"]["accepted"]
            for k, v in QUOTAS.items()
        ),
        "Quota",
    )
    norm = {
        lang: {i: normalize(r["utt"]) for i, r in rows.items()}
        for lang, rows in raw.items()
    }
    seen = {
        lang: {values[i] for ids in first.values() for i in ids} | {""}
        for lang, values in norm.items()
    }
    groups = {}
    for group, options in t.GROUPS.items():
        ids = []
        for name, *_ in options:
            pool = [i for i, r in raw["en"].items() if r["scenario"] == name]
            chosen = []
            for key in sorted(pool, key=lambda key: seal(["repeat-topics", key])):
                if all(v[key] not in seen[lang] for lang, v in norm.items()):
                    require(raw["pt"][key]["scenario"] == name, "Wrong translation")
                    chosen.append(key)
                    for lang, values in norm.items():
                        seen[lang].add(values[key])
                    if len(chosen) == 16:
                        break
            require(len(chosen) == 16, "Insufficient distinct data")
            ids.extend(chosen)
        groups[group] = sorted(ids, key=lambda i: seal(["repeat-order", i]))
    return (
        raw,
        groups,
        {
            "first": SHA,
            "plan": digest(t.PLAN),
            "files": {
                f: digest(HERE / f)
                for f in ("topic_repeat.py", "intent_examples.py", "topic_records.py")
            },
            "groups": {k: seal(v) for k, v in groups.items()},
            "per_scenario": 16,
            "quotas": QUOTAS,
            "evaluation": "Development replication within MASSIVE. Exclude all normalized repeats in either language from the first study and inside replication. Freeze twice the original accepted volumes in each panel. Primary E5 cosine gap versus cosine and NLI support of E5 proposal at this quota. Also compare original team unchanged and E5 matched to actual team volume. Resolve ties by frozen order. No automatic decision or promotion.",
        },
    )


async def collect(raw, groups):
    async with server() as (session, version):
        require(version == "2025-11-25", "Protocol")
        for group, ids in groups.items():
            for n in range(0, len(ids), t.BLOCK):
                for lang in ("pt", "en"):
                    output = FOLDER / f"{group}-{lang}-{n}.json"
                    if output.exists():
                        require(
                            json.loads(output.read_bytes())["plan"] == digest(PLAN),
                            "Plan changed",
                        )
                        continue
                    costs = []

                    async def analyze(req, receipt=costs):
                        start = time.monotonic()
                        response = await call(session, "analyze", {"request": req})
                        ex = response["execution"]
                        cap = req["capabilities"][0]
                        prov = response["evidence"][-1]["provenance"]
                        require(
                            ex["steps"] == [cap]
                            and ex["models_loaded"] == 1
                            and ex["generative_calls"] == 0
                            and prov["model"] == t.MODEL[cap]
                            and prov["revision"] == t.m.PINS[t.MODEL[cap]],
                            "Provider",
                        )
                        receipt.append(
                            [
                                cap,
                                ex["steps_used"],
                                time.monotonic() - start,
                                ex["peak_tree_rss_kib"],
                            ]
                        )
                        return response

                    labels = [r[1 + (lang == "en")] for r in t.GROUPS[group][:4]]
                    keys = ids[n : n + t.BLOCK]
                    result = await review(
                        analyze,
                        [raw[lang][i]["utt"] for i in keys],
                        labels,
                        lang,
                        t.POLICY,
                    )
                    with output.open("x") as f:
                        print(
                            json.dumps(
                                {
                                    "plan": digest(PLAN),
                                    "block": seal([group, lang, keys]),
                                    "costs": costs,
                                    "team": result,
                                }
                            ),
                            file=f,
                        )
                    print(output.name, flush=True)


if __name__ == "__main__":
    with (t.WORK / "lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        raw, groups, plan = prepare()
        if sys.argv[1] == "pin":
            with PLAN.open("x") as f:
                print(json.dumps(plan, indent=2), file=f)
        elif sys.argv[1] == "run":
            require(json.loads(PLAN.read_bytes()) == plan, "Frozen plan")
            asyncio.run(collect(raw, groups))
