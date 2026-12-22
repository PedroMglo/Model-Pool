"""Post hoc evidence ablation on the fixed parallel-question blocks."""

import asyncio
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import belebele as b
from belebele_score import score as original
from check import HERE, digest, require

PLAN = HERE / "question-options-plan.json"
WORK = b.BASE / "options"
ORIGINAL = HERE / "results/belebele.json"
ARMS = ("e5-small", "paraphrase-minilm", "consensus", "margin")
VIEWS = ("partial", "disjoint")
MODES = ("options", "combined")


def choices(item):
    values = [" ".join(item[f"mc_answer{i}"].split()) for i in range(1, 5)]
    require(all(values), "Missing option")
    return " | ".join(sorted(values, key=lambda x: (x.casefold(), x)))


def inputs():
    groups, rows = b.inventory()
    options = {}
    for lang in b.FILES:
        options[lang] = {}
        for line in (b.BASE / (lang + ".raw")).read_text().splitlines():
            item = json.loads(line)
            key = b.seal([b.seal(item["link"]), item["question_number"]])
            options[lang][key] = choices(item)
        require(rows[lang].keys() == options[lang].keys(), "Options")
    combined = {
        k: {x: q + " " + options[k][x] for x, q in v.items()} for k, v in rows.items()
    }
    return groups, {"options": options, "combined": combined}


def freeze():
    require(original() == b.read(ORIGINAL), "Original")
    current = b.freeze()
    old = b.read(b.PLAN)
    keys = (
        "protocol",
        "isolation",
        "hardware",
        "adapter",
        "helpers",
        "source",
        "revision",
        "files",
        "partition",
        "pins",
        "configurations",
        "jobs",
        "case_seconds",
        "price",
    )
    require(all(old[k] == current[k] for k in keys), "Control drift")
    groups, data = inputs()
    require(b.seal(groups) == old["partition"], "Partition")
    return {
        **{k: current[k] for k in keys if k != "configurations"},
        "engine": current["engine"],
        "prior_engine": old["engine"],
        "study": digest(Path(__file__)),
        "control": digest(ORIGINAL),
        "data": b.seal(data),
        "methods": {k: b.config(k) for k in ARMS},
        "modes": list(MODES),
        "views": list(VIEWS),
        "license": "Belebele by Bandarkar et al., CC BY-SA 4.0. Evaluation only, no text redistribution.",
        "design": "Same partial and disjoint blocks. Lexically sort all four whitespace-normalized alternatives independently in each language, join with |. Test alone and appended to question. No passage, key or correct choice indicator. Rotate treatments and methods. Check ask PT, EN and CLI for partial margin block 0 in both modes.",
        "analysis": "Post hoc. Score after sealing. Compare each input and intersection of historic question and current option predictions by exact pair within method. Negative control rotates target option positions once within block at scoring only. Report errors, omissions, 10:1 loss, cost and paired 95% block bootstrap of savings against question. Intersection sums two calls with different builds, no equal-cost claim. No independent validation or qualification.",
    }


async def measure(part):
    pin = b.read(PLAN)
    groups, data = inputs()
    with b.bitext.store(b.bitext.ENCODERS) as home:
        require(
            b.fingerprint() == pin["engine"] and b.network() == pin["isolation"],
            "Environment",
        )
        async with b.server() as (client, protocol):
            order = [(v, m) for v in VIEWS for m in MODES]
            for i in range(part, b.BLOCKS, b.JOBS):
                start = time.monotonic()
                cases = {v: {} for v in VIEWS}
                offset = i % len(order)
                for j, (view, mode) in enumerate(order[offset:] + order[:offset]):
                    a, c = groups[i][view]
                    left = [data[mode]["eng"][k] for k in a]
                    right = [data[mode]["por"][k] for k in c]
                    records = cases[view][mode] = {}
                    refs = []
                    try:
                        for k, side in enumerate((left, right)):
                            path = home / f"{k}.txt"
                            path.write_text("\n".join(side))
                            refs.append(b.grant(path, ttl=b.LIMIT)["file_ref"])
                        n = (i + j) % len(ARMS)
                        for arm in ARMS[n:] + ARMS[:n]:
                            audit = i == 0 and view == "partial" and arm == "margin"
                            row = await b.measure(
                                client, refs, arm, left, right, audit, str(home)
                            )
                            records[arm] = row
                            print(
                                i,
                                view,
                                mode,
                                arm,
                                round(row["seconds"], 2),
                                file=sys.stderr,
                                flush=True,
                            )
                    finally:
                        for token in refs:
                            b.revoke(token)
                elapsed = time.monotonic() - start
                require(elapsed < b.LIMIT, "Timeout")
                with (WORK / f"{i}.json").open("x") as f:
                    json.dump(
                        {"protocol": protocol, "cases": cases, "seconds": elapsed},
                        f,
                        allow_nan=False,
                    )
        require(b.fingerprint() == pin["engine"], "Engine changed")


def job(part):
    asyncio.run(measure(part))


def receipt():
    return {
        "plan": digest(PLAN),
        "files": {str(i): digest(WORK / f"{i}.json") for i in range(b.BLOCKS)},
    }


def run():
    require(freeze() == b.read(PLAN), "Plan")
    WORK.mkdir()
    with ProcessPoolExecutor(b.JOBS) as pool:
        list(pool.map(job, range(b.JOBS)))
    require(freeze() == b.read(PLAN), "Drift")
    with (WORK / "seal").open("x") as f:
        json.dump(receipt(), f)


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        plan = freeze()
        with PLAN.open("x") as f:
            json.dump(plan, f, sort_keys=True, indent=2)
            f.write("\n")
    elif sys.argv[1] == "run":
        run()
    else:
        raise ValueError("Action")
