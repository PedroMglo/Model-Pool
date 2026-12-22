"""Audit paired records through separate, unordered values on the same offline MCP."""

import asyncio
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import question_options as q
import question_options_score as old
from check import HERE, LOCK, digest, require

b = q.b
PLAN = HERE / "option-fields-plan.json"
ROOT = b.BASE / "option-fields"
METHODS = b.bitext.ENCODERS
PRIMARY = "paraphrase-minilm"
CONTROL = HERE / "results/question-options.json"
JOBS = 3
LIMIT = 900


def inventory():
    blocks, questions = b.inventory()
    fields = {}
    for lang in b.FILES:
        fields[lang] = {}
        for line in (b.BASE / (lang + ".raw")).read_text().splitlines():
            item = json.loads(line)
            key = b.seal([b.seal(item["link"]), item["question_number"]])
            options = [" ".join(item[f"mc_answer{i}"].split()) for i in range(1, 5)]
            require(
                all(0 < len(x) <= 900 and x.splitlines() == [x] for x in options),
                "Option",
            )
            # No shared translation order or correct-answer flag enters retrieval.
            fields[lang][key] = sorted(options, key=lambda x: (x.casefold(), x))
        require(fields[lang].keys() == questions[lang].keys(), "Alignment")
    return blocks, fields


def proposals(i, view):
    return b.read(b.WORK / f"{i}.json")["cases"][view]["consensus"]["links"]


def chunks(indices):
    n = len(indices)
    require(1 <= n <= 64, "Candidates")
    count = math.ceil(n / 32)
    for k in range(count):
        yield indices[k * n // count : (k + 1) * n // count]


def inputs(indices, keys, fields):
    # The right-hand records are sorted by their original input position,
    # independent of left-hand positions or proposed links.
    sides = []
    for pos, lang in enumerate(("eng", "por")):
        ids = sorted(x[pos] for x in indices)
        require(len(ids) == len(set(ids)), "Candidate collision")
        values = [x for i in ids for x in fields[lang][keys[pos][i]]]
        sides.append((ids, values))
    return sides


def freeze():
    require(old.score() == b.read(CONTROL), "Control integrity")
    pin = b.freeze()
    blocks, fields = inventory()
    return {
        "protocol": LOCK,
        "engine": pin["engine"],
        "hardware": pin["hardware"],
        "isolation": pin["isolation"],
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "option_fields.py",
                "question_options.py",
                "question_options_score.py",
                "belebele.py",
                "belebele_score.py",
                "bitext.py",
                "check.py",
                "olm_review.py",
                "results/belebele.json",
            )
        },
        "control": digest(CONTROL),
        "fields": b.seal(fields),
        "groups": b.seal(blocks),
        "proposals": b.seal(
            [proposals(i, v) for i in range(b.BLOCKS) for v in q.VIEWS]
        ),
        "arms": {k: b.config(k) for k in METHODS},
        "jobs": JOBS,
        "case_seconds": LIMIT,
        "design": "Same known partial and disjoint Belebele questions. Reuse sealed consensus proposals. Four separate values per side sorted within each record independently. Split into balanced batches of at most 32 proposed pairs, restore each side to its own input order. No passage, option indices, correct answer, or label to MCP. A reciprocal match counts only when its two values belong to the same proposed pair. Compare E5 and MiniLM in separate calls, rotate order. Exclusion control and preview per call, PT/EN ask and CLI parity on first partial batch per encoder. Seal before joining labels.",
        "primary": {"provider": PRIMARY, "minimum": 3, "ceiling_steps_per_view": 64},
        "metrics": "Compare partial loss at price ten to earlier question only, joined alternatives, intersection and defer-all. Require >=98% precision overall and in each block, decisions in every partial block, no disjoint links, no parity failures. Report thresholds 1 to 4, both individual models and common option links, as diagnostics. Include earlier question costs separately. Prior campaigns were known. No promotion.",
    }


def save(path, data):
    with path.open("x") as f:
        json.dump(data, f, indent=2, allow_nan=False)
        f.write("\n")


async def run(part):
    pin = b.read(PLAN)
    groups, fields = inventory()
    with b.bitext.store(METHODS) as home:
        require(
            b.fingerprint() == pin["engine"] and b.network() == pin["isolation"],
            "Engine",
        )
        async with b.server() as (client, protocol):
            for i in range(part, b.BLOCKS, JOBS):
                start = time.monotonic()
                cases = {}
                for view in q.VIEWS:
                    cases[view] = []
                    for j, chunk in enumerate(chunks(proposals(i, view))):
                        (_, left), (_, right) = inputs(chunk, groups[i][view], fields)
                        refs = []
                        rows = {}
                        try:
                            for side, values in enumerate((left, right)):
                                path = home / f"{side}.txt"
                                path.write_text("\n".join(values))
                                refs.append(b.grant(path, ttl=LIMIT)["file_ref"])
                            n = (i + j + int(view == "partial")) % 2
                            for arm in METHODS[n:] + METHODS[:n]:
                                row = await b.measure(
                                    client,
                                    refs,
                                    arm,
                                    left,
                                    right,
                                    i == j == 0 and view == "partial",
                                    str(home),
                                )
                                rows[arm] = row
                                print(
                                    i,
                                    view,
                                    j,
                                    arm,
                                    round(row["seconds"], 2),
                                    row.get("error"),
                                    file=sys.stderr,
                                    flush=True,
                                )
                        finally:
                            for ref in refs:
                                b.revoke(ref)
                        cases[view].append(rows)
                elapsed = time.monotonic() - start
                require(elapsed < LIMIT, "Deadline")
                save(
                    ROOT / str(i),
                    {"cases": cases, "elapsed": elapsed, "protocol": protocol},
                )
        require(b.fingerprint() == pin["engine"], "Drift")


def batch(part):
    asyncio.run(run(part))


def receipt():
    return {
        "plan": digest(PLAN),
        "blocks": [digest(ROOT / str(i)) for i in range(b.BLOCKS)],
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        save(PLAN, freeze())
    elif sys.argv[1:] == ["run"]:
        require(freeze() == b.read(PLAN), "Plan")
        ROOT.mkdir()
        with ProcessPoolExecutor(JOBS) as pool:
            list(pool.map(batch, range(JOBS)))
        require(freeze() == b.read(PLAN), "Drift")
        save(ROOT / "seal", receipt())
    else:
        raise ValueError("Action")
