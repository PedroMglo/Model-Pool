"""EN to pt-PT correspondence of utterances, with same-intent lures."""

import asyncio
import json
import sys
import tarfile
import time
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import massive as m
import pair_floor as p
from check import HERE, digest, require
from intent_examples import normalize
from pair_floor_fit import score as fit

b = p.b
EXCLUDE = {
    "audio",
    "alarm",
    "lists",
    "calendar",
    "email",
    "social",
    "transport",
    "takeaway",
    "news",
}
PLAN = HERE / "intent-pairs-plan.json"
ROOT = m.BASE / "pairs"
FIT = HERE / "results/pair-floor-fit.json"
ARMS = [*p.NAMES, p.MODE]
LIMIT = 720


def doublets(keys, terms):
    # Greedy within intent. Use only English to choose a challenging alternative.
    tokens = {i: set(terms[i].split()) for i in keys}
    remaining = set(keys)
    for i in sorted(keys, key=lambda x: b.seal(["prior", x])):
        if i not in remaining or len(remaining) < 2:
            continue
        remaining.remove(i)

        def rank(j, i=i):
            return (
                len(tokens[i] & tokens[j]) / len(tokens[i] | tokens[j]),
                b.seal(["near", j]),
            )

        j = max(remaining, key=rank)
        remaining.remove(j)
        yield (i, j)


def inventory():
    source = m.BASE / "original.tar.gz"
    require(digest(source) == m.SHA, "Archive")
    with tarfile.open(source) as handle:
        raw = {}
        for lang, locale in m.LOCALES.items():
            items = list(
                map(json.loads, handle.extractfile(f"1.0/data/{locale}.jsonl"))
            )
            raw[lang] = {r["id"]: r for r in items}
            require(
                len(raw[lang]) == len(items) == 16521
                and all(r["locale"] == locale for r in items),
                "Inventory",
            )
    require(raw["pt"].keys() == raw["en"].keys(), "Keys")
    terms = {
        k: {i: normalize(row["utt"]) for i, row in d.items()} for k, d in raw.items()
    }
    freq = {k: Counter(v.values()) for k, v in terms.items()}
    intents = defaultdict(list)
    cases = 0
    for i, r in raw["en"].items():
        if r["partition"] != "test" or r["scenario"] in EXCLUDE:
            continue
        cases += 1
        require(
            all(raw["pt"][i][k] == r[k] for k in ("partition", "intent", "scenario")),
            "Pairs",
        )
        if all(
            terms[k][i]
            and freq[k][terms[k][i]] == 1
            and raw[k][i]["utt"].strip().splitlines() == [raw[k][i]["utt"].strip()]
            for k in raw
        ):
            intents[r["intent"]].append(i)
    pairs = [x for keys in intents.values() for x in doublets(keys, terms["en"])]
    require(cases == 1590 and sum(map(len, intents.values())) == 1424, "Support")
    pairs.sort(key=lambda t: b.seal(["block", *t]))
    groups = []
    for i in range(b.BLOCKS):
        batch = pairs[i :: b.BLOCKS]
        order = sorted(batch, key=lambda t: b.seal(["drop", *t]))
        dropped = set(order[: len(order) // 2])
        left = sorted((x for x, _ in batch), key=lambda x: b.seal(["en", x]))
        require(2 <= len(left) <= 128, "Batch")
        groups.append(
            {
                v: (
                    left,
                    sorted(
                        (
                            y if v == "disjoint" or (x, y) in dropped else x
                            for x, y in batch
                        ),
                        key=lambda x: b.seal(["pt", x]),
                    ),
                )
                for v in p.VIEWS
            }
        )
    ids = [u for pair in pairs for u in pair]
    require(len(ids) == len(set(ids)), "Reuse")
    rows = {k: {i: r[i]["utt"].strip() for i in ids} for k, r in raw.items()}
    require(all(0 < len(x) <= 900 for v in rows.values() for x in v.values()), "Length")
    return groups, rows, dict(Counter(raw["en"][i]["scenario"] for i, _ in pairs))


def plan():
    pin = b.freeze()
    calibration = b.read(FIT)
    require(
        fit() == calibration and calibration["arms"]["both"]["minimum"] == [50, 93],
        "Calibration",
    )
    groups, rows, scenarios = inventory()
    return {
        **{
            k: pin[k]
            for k in (
                "protocol",
                "engine",
                "isolation",
                "hardware",
                "pins",
                "jobs",
                "helpers",
            )
        },
        "adapter": digest(Path(__file__)),
        "additional": {
            f: digest(HERE / f)
            for f in (
                "belebele.py",
                "pair_floor.py",
                "pair_floor_fit.py",
                "intent_examples.py",
                "massive.py",
                "results/pair-floor-fit.json",
            )
        },
        "source": b.read(m.PLAN)["dataset"],
        "license": "CC BY 4.0, Amazon MASSIVE 1.0 based on SLURP. Utterances stripped. No text redistribution.",
        "sha": m.SHA,
        "partition": b.seal(groups),
        "rows": b.seal(rows),
        "excluded": sorted(EXCLUDE),
        "scenarios": scenarios,
        "arms": {arm: b.config(arm) for arm in ARMS},
        "case_seconds": LIMIT,
        "floor": calibration["arms"]["both"]["minimum"],
        "views": {
            v: [[len(g[v][0]), len(set(g[v][0]) & set(g[v][1]))] for g in groups]
            for v in p.VIEWS
        },
        "scope": "Supplement. Recover exact utterance ID, en-US to pt-PT. Local adaptations and multiple equivalent phrasings may make identity unresolvable. New scenarios for this project. Unknown model exposure. No commands executed. Not an official intent score.",
        "design": "Exclude both prior sets of MASSIVE scenarios and all normalized duplicates in either language, counting across all splits. Group test by intent. Greedily pair by highest English token Jaccard, SHA256 tie break, skip odd singleton. Eight disjoint blocks. Independently ordered sides. Partial replaces half of destinations by the paired alternative, disjoint replaces all. Views dependent. Rotate methods, one analysis each, fixed individual and block budgets. Preview every model arm. No rescoring before seals.",
        "metric": "Primary partial loss = 10*wrong + missed, compare filtered consensus to raw consensus, individuals including MiniLM with the same floor, lexical and defer all. Paired 95% block bootstrap of savings. Require precision >=98%, decisions in every partial block, improvement against all alternatives, no disjoint links. Filters applied by evaluator to actual returned cosines. No promotion or tuning.",
    }


async def run(part):
    pin = b.read(PLAN)
    groups, rows, _ = inventory()
    with b.bitext.store(p.NAMES) as home:
        require(
            b.fingerprint() == pin["engine"] and b.network() == pin["isolation"],
            "Environment",
        )
        async with b.server() as (client, protocol):
            for i in range(part, b.BLOCKS, b.JOBS):
                start = time.monotonic()
                cases = {}
                for j, v in enumerate(p.VIEWS[:: (-1 if i % 2 else 1)]):
                    a, c = groups[i][v]
                    left = [rows["en"][k] for k in a]
                    right = [rows["pt"][k] for k in c]
                    n = (i + j) % len(ARMS)
                    cases[v] = {}
                    for arm in ARMS[n:] + ARMS[:n]:
                        r = await p.query(client, home, left, right, arm)
                        cases[v][arm] = r
                        print(
                            i,
                            v,
                            arm,
                            round(r["seconds"], 2),
                            file=sys.stderr,
                            flush=True,
                        )
                elapsed = time.monotonic() - start
                require(elapsed < LIMIT, "Block budget")
                with (ROOT / f"{i}.json").open("x") as f:
                    json.dump(
                        {"protocol": protocol, "cases": cases, "elapsed": elapsed},
                        f,
                        allow_nan=False,
                    )
        require(b.fingerprint() == pin["engine"], "Drift")


def job(part):
    asyncio.run(run(part))


def receipt():
    return {
        "plan": digest(PLAN),
        "files": {str(i): digest(ROOT / f"{i}.json") for i in range(b.BLOCKS)},
    }


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        pin = plan()
        with PLAN.open("x") as f:
            json.dump(pin, f, sort_keys=True, indent=2)
            f.write("\n")
    elif sys.argv[1] == "run":
        require(b.read(PLAN) == plan(), "Plan")
        ROOT.mkdir()
        with ProcessPoolExecutor(b.JOBS) as pool:
            list(pool.map(job, range(b.JOBS)))
        require(b.read(PLAN) == plan(), "Changed")
        with (ROOT / "seal").open("x") as f:
            json.dump(receipt(), f)
    else:
        raise ValueError("Action")
