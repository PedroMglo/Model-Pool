"""Transfer frozen entity review rules to the complete official development split."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import crossner as corpus
import crossner_review as original
import entity_gaps as gaps
from check import HERE, call, digest, require, server
from disconnected_trial import network
from horizon_trial import save

from examples.entity_review import supported_terms
from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

PLAN = HERE / "entity-validation-plan.json"
WORK = corpus.DATA / "validation"
CAP = "extract_entities"
MODEL = "gliner-multi"
POLICY = {**original.POLICY, "max_seconds": 240}


def plan():
    require(json.loads(gaps.PLAN.read_text()) == gaps.plan(), "Strategy drift")
    spec = json.loads(corpus.INVENTORY.read_text())
    return {
        "parent": original.receipt(),
        "rules": digest(gaps.PLAN),
        "source": spec["repository"],
        "license": spec["license"],
        "split": "dev",
        "data": {
            d: {
                "sha256": digest(corpus.DATA / f"{d}-dev.txt"),
                "sentences": sum(1 for _ in corpus.examples(d, "dev")),
            }
            for d in corpus.DOMAINS
        },
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "entity_validation.py",
                "disconnected_trial.py",
                "horizon_trial.py",
                "crossner_review.py",
            )
        },
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
                sys.version,
            ]
        ),
        "network": network(),
        "policy": POLICY,
        "case_seconds": 1200,
        "groups": "First 16 per domain also ask PT/EN and CLI per label group. Then 128 at a time. Two disconnected sessions. No retries.",
        "primary": "Compare fill against model on sentences absent from all training and test files. Report overlaps, duplicates, full split and by domain. Count nonempty exact answers, errors and timing. All strategies computed without dev labels before seal.",
        "scope": "English, same original corpus. Consumer fusion. Reused model predictions. No independent origin, no promotion.",
    }


def tasks(pin):
    for domain, spec in pin["data"].items():
        texts = [t for t, _ in corpus.examples(domain, "dev")]
        require(len(texts) == spec["sentences"], "Text count")
        for start in [0, *range(16, len(texts), 128)]:
            yield domain, start, texts[start : start + (128 if start else 16)]


def checked(out, count, private):
    require(all(s not in json.dumps(out) for s in private), "Private marker")
    ex = out["execution"]
    require(
        ex["steps_used"] == count
        and ex["models_loaded"] == 1
        and not ex["generative_calls"]
        and 0 < ex["peak_tree_rss_kib"] <= POLICY["max_mib"] * 1024,
        "Execution",
    )
    if out["status"] == "abstain":
        require(
            out["error"]["code"] == "empty_result"
            and not out.get("result")
            and out["failure_trace"]["code"] == "empty_result",
            "Refusal",
        )
        (provider,) = ex["no_matches"]
        hits = []
    else:
        require(
            out["status"] == "ok"
            and out["result_evidence"]["entities"]
            and out["result"]["entities"],
            "Missing entities",
        )
        provider = out["operations"][0]["provenance"]
        hits = out["result"]["entities"]
    require(
        provider["model"] == MODEL and provider["revision"] == original.PINS[MODEL],
        "Provider",
    )
    return original.spans(hits)


def cli(req):
    p = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps(req),
        capture_output=True,
        text=True,
        timeout=250,
        check=False,
    )
    out = json.loads(p.stdout)
    require(p.returncode == (0 if out["status"] == "ok" else 1), "CLI exit")
    return out


async def predict(session, task, private):
    domain, start, texts = task
    before = time.monotonic()
    labels, vocabulary = corpus.training(domain)
    terms = supported_terms(
        (t, corpus.dictionary(t, vocabulary), s)
        for t, s in corpus.examples(domain, "train", labels=True)
    )
    prep = time.monotonic() - before
    model = [set() for _ in texts]
    times = []
    for i in range(0, len(labels), 16):
        batches = [texts[j : j + 16] for j in range(0, len(texts), 16)]
        args = {
            "inputs": {"labels": list(labels)[i : i + 16], "entity_batches": batches},
            "policy": POLICY,
        }
        req = {**args, "language": "en", "capabilities": [CAP]}
        preview = await call(session, "preview", {"request": req})
        provider = preview["planning"]["graph"][0]["provider"]
        require(
            preview["status"] == "preview"
            and not preview["execution"]["steps"]
            and not preview["execution"]["models_loaded"]
            and provider["id"] == MODEL
            and provider["revision"] == original.PINS[MODEL],
            "Routing",
        )
        t = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        seconds = time.monotonic() - t
        hits = checked(out, len(batches), private)
        require(0 < seconds <= POLICY["max_seconds"], "Deadline")
        for index, a, b, label in hits:
            require(
                0 <= index < len(model) and label in args["inputs"]["labels"],
                "Label mapping",
            )
            model[index].add((a, b, labels[label]))
        if not start:
            controls = [
                await call(
                    session,
                    "ask",
                    {**args, "instruction": prompt, "presentation": "diagnostic"},
                )
                for prompt in original.PROMPTS
            ]
            controls.append(await asyncio.to_thread(cli, req))
            for other in controls:
                require(
                    checked(other, len(batches), private) == hits
                    and other["status"] == out["status"],
                    "Parity",
                )
        times.append(
            {
                "seconds": seconds,
                "peak": out["execution"]["peak_tree_rss_kib"],
                "batches": len(batches),
                "empty": not hits,
                "controls": 0 if start else 3,
            }
        )
    rows = []
    t = time.monotonic()
    for text, m in zip(texts, model, strict=True):
        d = set(corpus.dictionary(text, vocabulary))
        j = d | {s for s in m if all(s[1] <= a or s[0] >= b for a, b, _ in d)}
        choices, groups = gaps.decisions(text, m, d, terms)
        answers = dict(model=m, dictionary=d, joint=j, **choices)
        rows.append({"groups": groups, **{k: sorted(v) for k, v in answers.items()}})
    review = time.monotonic() - t
    elapsed = time.monotonic() - before
    require(elapsed <= 1200, "Case deadline")
    return {
        "domain": domain,
        "start": start,
        "rows": rows,
        "times": times,
        "prep": prep,
        "review": review,
        "seconds": elapsed,
    }


async def shard(todo, engine):
    store = root()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        (Path(home) / "models").symlink_to((store / "models").resolve())
        require(fingerprint() == engine, "Engine drift")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require("batch" in caps["contracts"][CAP], "Missing contract")
            for task in todo:
                d, i, _ = task
                data = await predict(session, task, [home, str(HERE.parent)])
                save(WORK / f"{d}-{i:04d}.json", data)
                print(d, i, round(data["seconds"], 2), file=sys.stderr, flush=True)


def worker(args):
    asyncio.run(shard(*args))


def run():
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Freeze changed")
    WORK.mkdir()
    todo = list(tasks(pin))
    start = time.monotonic()
    with ProcessPoolExecutor(max_workers=2) as pool:
        list(
            pool.map(worker, [(todo[i::2], pin["parent"]["engine"]) for i in range(2)])
        )
    wall = time.monotonic() - start
    require(pin == plan(), "Final drift")
    files = {p.name: digest(p) for p in WORK.glob("*.json")}
    require(len(files) == len(todo), "Incomplete")
    save(WORK / "seal", {"files": files, "plan": digest(PLAN), "wall": wall})
    print(digest(WORK / "seal"))


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
    else:
        require(sys.argv[1:] == ["run"], "pin | run")
        run()
