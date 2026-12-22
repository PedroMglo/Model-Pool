"""Bilingual line matching with controlled numeric edits and isolated encoders."""

import asyncio
import json
import re
import sys
import time
from collections import Counter
from pathlib import Path

import bitext as prior
import ner_pair
from av_refs import read
from check import HERE, digest, require
from horizon_trial import save
from isolation_probe import connect
from math_titles import observe
from wheel_inventory import peak

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

WORK = ner_pair.WORK
WHEEL = ner_pair.WHEEL
SHA = ner_pair.SHA
PLAN = HERE / "line-pair-plan.json"
FLORES = WORK / "flores.json"
POLICY = {"max_seconds": 90, "max_steps": 9, "max_threads": 2, "max_mib": 3500}
LIMIT = 150
ARMS = [*prior.ENCODERS, "consensus"]
TRACKS = ["original", "changed"]
PROMPTS = {
    "pt": ["Alinha as passagens.", "Alinhar passagens."],
    "en": ["Align the passages.", "Match passages."],
}
MUTABLE = re.compile(r"(?<![\w/.,-])[1-9][0-9]{0,5}(?![\w/-]|[.,][0-9])")


def population(name):
    if name == "flores":
        obj = read(FLORES)
        source = prior.SOURCES[name]
        require(
            obj["source"]
            == source["sha256"]
            == digest(prior.BASE / Path(source["path"]).name)
            and obj["reader"] == digest(HERE / "natural_flores.py"),
            "FLORES",
        )
        cols = obj["columns"]
    else:
        cols = prior.read(name)
    require(
        all(
            len(c) == len(set(c)) == prior.SOURCES[name]["rows"]
            and all(x.strip() and x.splitlines() == [x] and len(x) <= 900 for x in c)
            for c in cols
        ),
        "Population",
    )
    pairs = list(zip(*cols, strict=True))
    eligible = []
    for i, (a, b) in enumerate(pairs):
        values = MUTABLE.findall(a)
        if (
            len(values) == 1
            and values == MUTABLE.findall(b)
            and all(len(re.findall(r"\d+", s)) == 1 for s in (a, b))
        ):
            eligible.append(i)
    change = set(sorted(eligible, key=lambda i: seal([name, i]))[:8])
    require(len(change) == 8, "Missing numeric anchors")
    rest = sorted(
        set(range(len(pairs))) - change, key=lambda i: seal(["general", name, i])
    )[:24]
    chosen = sorted(change | set(rest), key=lambda i: seal(["left", name, i]))
    order = sorted(chosen, key=lambda i: seal(["right", name, i]))
    left = [pairs[i][0] for i in chosen]
    right = [pairs[i][1] for i in order]
    changed = [
        MUTABLE.sub(lambda m: str(int(m[0]) + 1), pairs[i][1])
        if i in change
        else pairs[i][1]
        for i in order
    ]
    require(
        len(set(changed)) == 32
        and sum(a != b for a, b in zip(right, changed, strict=True)) == 8,
        "Mutation",
    )
    return (
        left,
        {"original": right, "changed": changed},
        [order.index(i) for i in chosen],
        sorted(chosen.index(i) for i in change),
    )


def experts(arm):
    return prior.ENCODERS if arm == "consensus" else [arm]


def pin():
    engines = {}
    for arm in ARMS:
        with prior.store(experts(arm)):
            for name in experts(arm):
                info = verify_artifacts(name)
                require(
                    info["status"] == "ok" and info["revision"] == prior.PINS[name],
                    "Weights",
                )
            engines[arm] = fingerprint()
    return {
        **ner_pair.environment(WHEEL, SHA),
        "engines": engines,
        "models": {k: prior.PINS[k] for k in prior.ENCODERS},
        "sources": prior.SOURCES,
        "arms": ARMS,
        "tracks": TRACKS,
        "prompts": PROMPTS,
        "sample": {name: seal(population(name)) for name in prior.SOURCES},
        "policy": POLICY,
        "case_seconds": LIMIT,
        "files": {
            f: digest(HERE / f)
            for f in (
                "line_pair.py",
                "natural_flores.py",
                "bitext.py",
                "retrieval_diagnostic.py",
                "../examples/integer_review.py",
            )
        },
        "design": "Diagnostic on known PT to EN Tatoeba and FLORES rows. By hash select eight pairs sharing one visible integer plus 24 general pairs per source. Permute both lists independently. Repeat with that integer incremented in each of the eight English targets. On that track only the 24 unaffected targets count as valid. Compare reciprocal E5, reciprocal MiniLM and consensus at identical limits plus Jaccard control. Measure micro F1, wrong accepted on absent targets, coverage on all lines and PT/EN ask parity. After seal apply a separate deterministic single integer veto to all arms. Count its avoided errors and lost correct matches. No promotion or general numeric equivalence claim.",
    }


def jobs(arm):
    i = ARMS.index(arm)
    for j, name in enumerate(prior.SOURCES):
        left, views, _, _ = population(name)
        for k, track in enumerate(TRACKS if (i + j) % 2 == 0 else TRACKS[::-1]):
            for lang in ("pt", "en") if (i + j + k) % 2 else ("en", "pt"):
                yield (
                    [name, track, arm, lang],
                    left,
                    views[track],
                    PROMPTS[lang][(j + TRACKS.index(track)) % 2],
                )


async def ask(client, home, key, left, right, prompt):
    refs = []
    tick = time.monotonic()
    try:
        for i, col in enumerate((left, right)):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(grant(path, ttl=LIMIT + 30)["file_ref"])
        inputs = {
            "alignment_mode": "consensus" if key[2] == "consensus" else "reciprocal",
            "alignment_unit": "line",
            "alignment_overflow": "pool",
        }
        args = {
            "file_refs": refs,
            "inputs": inputs,
            "policy": POLICY,
            "presentation": "diagnostic",
            "instruction": prompt,
        }
        pre = await client.tool("ask", preview=True, **args)
        start = time.monotonic()
        out = await client.tool("ask", **args)
        wall = time.monotonic() - start
        payload = json.dumps([pre, out])
        require(all(s not in payload for s in [str(home), *refs]), "Grant exposed")
    finally:
        for ref in refs:
            revoke(ref)
    ex = out["execution"]
    memory = max(peak(client), ex.get("peak_tree_rss_kib") or 0)
    require(
        not pre["execution"]["steps"]
        and not pre["execution"]["models_loaded"]
        and not pre["execution"]["generative_calls"]
        and not ex["generative_calls"]
        and ex["steps_used"] <= POLICY["max_steps"]
        and 0 < wall < POLICY["max_seconds"]
        and 0 < memory <= POLICY["max_mib"] * 1024,
        "Resource limits",
    )
    return {
        "key": key,
        "input": seal([left, right, prompt]),
        "wall": wall,
        "case": time.monotonic() - tick,
        "peak": memory,
        "preview": pre,
        "out": out,
    }


def label(key):
    return "-".join(key) + ".json"


async def run():
    spec = pin()
    events = WORK / "line.events"
    require(spec == read(PLAN) and not events.exists(), "Plan drift or existing run")
    files = {}
    with observe(events):
        for arm in ARMS:
            with prior.store(experts(arm)) as home:
                async with connect(
                    {}, [str(HERE.parent), "private_line_marker"]
                ) as client:
                    for key, left, right, prompt in jobs(arm):
                        async with asyncio.timeout(LIMIT):
                            row = await ask(client, home, key, left, right, prompt)
                        path = WORK / label(key)
                        save(path, row)
                        files[path.name] = digest(path)
                        print(path.name, flush=True)
    require(spec == pin(), "Drift")
    save(
        WORK / "line.commit.json",
        {
            "plan": digest(PLAN),
            "events": Counter(events.read_text().splitlines()),
            "files": files,
        },
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, pin())
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(run())
