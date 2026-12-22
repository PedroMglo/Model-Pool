"""Known cases only. Test label order and classify from disjoint example blocks."""

import asyncio
import json
import sys
import time
from collections import defaultdict

import api_search as api
from check import HERE, digest, require

PLAN = HERE / "api-categories-plan.json"
SOURCE = HERE / "results/api-search.json"


def receipt(sizes, blocks):
    report = json.loads(SOURCE.read_text())
    pin = api.plan(sizes, blocks)
    require(
        report["receipt"] == pin == json.loads(api.PLAN.read_text()), "Original study"
    )
    require(
        pin["blocks"] == 2 and all(r["class_answer"] for r in report["measurements"]),
        "Pairs required",
    )
    return {
        "original": digest(SOURCE),
        "adapter": digest(HERE / "api_categories.py"),
        "base": pin,
        "method": "Diagnostic on known English queries. Reverse the original pair of descriptions without changing their text and measure changes relative to the original order. Also present 16 other English descriptions, eight per library from the opposite block, as exemplars for each embedding model. Assign the library with the higher mean cosine to the eight descriptions. Never use code or the supplied function name. Record both agreement and shared errors. Queries appear once per method. No new qualification data.",
    }


def choose(scores, examples):
    return api.leader(
        [
            sum(s for s, row in zip(scores, examples, strict=True) if row[0] == name)
            / 8
            for name in api.LABELS
        ]
    )


def totals(rows):
    answers = {}
    for arm in rows[0]["answers"]:
        selected = [r for r in rows if r["answers"][arm] is not None]
        answers[arm] = {
            "correct": sum(r["answers"][arm] == r["gold"] for r in selected),
            "accepted": len(selected),
            "first_package": sum(r["answers"][arm] == 0 for r in selected),
        }
    return {
        "cases": len(rows),
        "methods": answers,
        "changed": sum(
            r["answers"]["original"] != r["answers"]["reversed"] for r in rows
        ),
    }


async def run(pin, blocks):
    prior = json.loads(SOURCE.read_text())["measurements"]
    labels = list(api.LABELS.values())
    stats = defaultdict(list)
    rows = []
    times = []
    start = time.monotonic()
    async with api.connect(
        {}, [str(HERE.parent), "private_api_categories_marker"]
    ) as client:
        for i, block in enumerate(blocks):
            tick = time.monotonic()
            ordered = sorted(block, key=lambda row: api.seal(row[2]))
            examples = blocks[1 - i]
            docs = [row[2] for row in ordered]
            corpus = [row[2] for row in examples]
            require(len(set(docs + corpus)) == 32, "Shared descriptions")
            scores = {
                cap: await api.encode(client, cap, docs, corpus, stats, pin["base"])
                for cap in api.DIMS
            }
            for j, (name, _, text, _) in enumerate(ordered):
                old = prior[16 * i + j]
                require(
                    old["package"] == name and block[old["gold"]] == ordered[j],
                    "Alignment",
                )
                gold = list(api.LABELS).index(name)
                pred = {"original": gold if old["classified"] else 1 - gold}
                result = await api.invoke(
                    client,
                    "classify",
                    {"text": text, "labels": labels[::-1]},
                    stats,
                    j == 0,
                )
                ranked = result["labels"]
                require(sorted(r["label"] for r in ranked) == sorted(labels), "Labels")
                pos = api.leader([r["score"] for r in ranked])
                pred["reversed"] = (
                    labels.index(ranked[pos]["label"]) if pos is not None else None
                )
                for cap, values in scores.items():
                    pred[cap] = choose(values[j], examples)
                pred["agreement"] = (
                    pred["embed"] if pred["embed"] == pred["embed_code"] else None
                )
                rows.append({"gold": gold, "answers": pred})
            times.append(time.monotonic() - tick)
    require(pin == receipt(*api.groups()), "Final drift")
    result = {
        "receipt": pin,
        "resources": {k: api.summary(v) for k, v in stats.items()},
        "pooled": totals(rows),
        "packages": {
            name: totals([r for r in rows if r["gold"] == i])
            for i, name in enumerate(api.LABELS)
        },
        "rows": rows,
    }
    result["max_case"] = time.monotonic() - start - sum(times) + max(times)
    require(result["max_case"] < api.LIMIT, "Deadline")
    return result


if __name__ == "__main__":
    sizes, blocks = api.groups()
    pin = receipt(sizes, blocks)
    if sys.argv[1] == "plan":
        print(json.dumps(pin, indent=2))
    else:
        require(sys.argv[1] == "run" and pin == json.loads(PLAN.read_text()), "Drift")
        print(json.dumps(asyncio.run(run(pin, blocks)), indent=2, allow_nan=False))
