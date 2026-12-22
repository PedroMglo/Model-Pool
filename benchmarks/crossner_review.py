"""R02. Score exact labeled spans only after sealing every test prediction."""

import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server
from crossner import (
    DATA,
    DOMAINS,
    INVENTORY,
    dictionary,
    examples,
    inventory,
    score,
    training,
)

from model_pool_mcp.catalog import root
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts

PINS = {
    "gliner-multi": "443d26d654e0324125a96bebd8e796c14ff2efe6",
    "gliner-backbone": "a0484667b22365f84929a935b5e50a51f71f159d",
}
POLICY = {"max_seconds": 180, "max_steps": 8, "max_mib": 5200, "max_threads": 2}
PROMPTS = ["Extrai entidades", "Extract entities"]
JOBS = 2
CASE_SECONDS = 1200
SIZE = 128


def receipt():
    spec = inventory()
    require(spec == json.loads(INVENTORY.read_text()), "Inventory mismatch")
    for model, revision in PINS.items():
        pin = verify_artifacts(model)
        require(pin["status"] == "ok" and pin["revision"] == revision, "Weights")
    return {
        "lock": LOCK,
        "inventory": digest(INVENTORY),
        "adapter": digest(Path(__file__)),
        "transport": digest(HERE / "check.py"),
        "engine": fingerprint(),
        "pins": PINS,
        "policy": POLICY,
        "prompts": PROMPTS,
        "jobs": JOBS,
        "case_seconds": CASE_SECONDS,
        "parity": "first AI request, ask PT/EN and CLI analyze",
        "batches": "up to eight consecutive groups of 16",
        "joint": "training dictionary first, then all model spans not intersecting dictionary spans",
        "threshold": 0.5,
        "metric": "exact label and character interval, micro F1 and domain macro F1",
    }


def cli(req):
    process = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps(req),
        check=False,
        text=True,
        capture_output=True,
        timeout=185,
    )
    return json.loads(process.stdout)


def checked(out):
    if out["status"] == "error" and out.get("error", {}).get("code") == "empty_result":
        return []
    require(
        out["status"] == "ok",
        str(out.get("error", {}).get("code", "unexpected status")),
    )
    ex = out["execution"]
    require(
        ex["models_loaded"] == 1
        and not ex["generative_calls"]
        and out["result_evidence"]["entities"],
        "trace",
    )
    return out["result"]["entities"]


def spans(hits):
    return sorted((e["text_index"], e["start"], e["end"], e["label"]) for e in hits)


async def predict(session, domain, start, texts, label_groups):
    labels, vocabulary = training(domain)
    t = time.monotonic()
    baseline = [dictionary(text, vocabulary) for text in texts]
    baseline_s = time.monotonic() - t
    model = [[] for _ in texts]
    timings = []
    parity = False
    for group in label_groups:
        inputs = {
            "entity_batches": [texts[i : i + 16] for i in range(0, len(texts), 16)],
            "labels": group,
        }
        req = {
            "capabilities": ["extract_entities"],
            "language": "en",
            "policy": POLICY,
            "inputs": inputs,
        }
        plan = await call(session, "preview", {"request": req})
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and plan["planning"]["graph"][0]["provider"]["id"] == "gliner-multi",
            "plan",
        )
        before = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        hits = checked(out)
        elapsed = time.monotonic() - before
        if hits:
            require(
                out["execution"]["steps_used"] == len(inputs["entity_batches"]), "steps"
            )
        timings.append(
            {
                "seconds": elapsed,
                "peak": out["execution"].get("peak_tree_rss_kib"),
                "empty": not hits,
                "batches": len(inputs["entity_batches"]),
            }
        )
        for i, a, b, label in spans(hits):
            model[i].append((a, b, labels[label]))
        if domain == "ai" and start == 0:
            for prompt in PROMPTS:
                other = await call(
                    session,
                    "ask",
                    {"instruction": prompt, "inputs": inputs, "policy": POLICY},
                )
                require(spans(checked(other)) == spans(hits), "ask parity")
            require(
                spans(checked(await asyncio.to_thread(cli, req))) == spans(hits),
                "CLI parity",
            )
            parity = True
    joint = [
        d + [item for item in m if all(item[1] <= a or item[0] >= b for a, b, _ in d)]
        for d, m in zip(baseline, model, strict=True)
    ]
    total = time.monotonic() - t
    require(total < CASE_SECONDS, "time")
    return {
        "domain": domain,
        "start": start,
        "dictionary": baseline,
        "model": model,
        "joint": joint,
        "times": timings,
        "seconds": total,
        "dictionary_s": baseline_s,
        "parity": parity,
    }


async def shard(todo, folder, pin):
    store = root()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home),
    ):
        (Path(home) / "models").symlink_to((store / "models").resolve())
        require(fingerprint() == pin, "Worker mismatch")
        async with server() as (session, _):
            caps = await call(session, "capabilities", {})
            require("batch" in caps["contracts"]["extract_entities"], "capability")
            for domain, offset, texts, labels in todo:
                data = await predict(session, domain, offset, texts, labels)
                path = folder / f"{domain}-{offset:04d}.json"
                with path.open("x") as stream:
                    json.dump(data, stream, sort_keys=True, allow_nan=False)


def worker(args):
    asyncio.run(shard(*args))


def report(chunks):
    truth = {
        d: [spans for _, spans in examples(d, "test", labels=True)] for d in DOMAINS
    }
    result = {}
    for variant in ("dictionary", "model", "joint"):
        pred = {
            d: [p for c in chunks if c["domain"] == d for p in c[variant]]
            for d in DOMAINS
        }
        result[variant] = score(pred, truth)
        result[variant]["without_hits"] = sum(
            not spans for rows in pred.values() for spans in rows
        )
    costs = [item for c in chunks for item in c["times"]]
    seconds = sorted(x["seconds"] for x in costs)
    return {
        "metrics": result,
        "sentences": sum(map(len, truth.values())),
        "calls": len(costs),
        "traces": sum(not r["empty"] for r in costs),
        "batches": sum(r["batches"] for r in costs),
        "seconds": {
            "p50": seconds[math.ceil(0.5 * len(seconds)) - 1],
            "p95": seconds[math.ceil(0.95 * len(seconds)) - 1],
            "total": sum(seconds),
            "case_max": max(c["seconds"] for c in chunks),
            "dictionary": sum(c["dictionary_s"] for c in chunks),
        },
        "peak_kib": max(t["peak"] or 0 for t in costs),
        "parity": sum(c["parity"] for c in chunks),
    }


def run():
    t = time.monotonic()
    pin = receipt()
    directory = Path(tempfile.mkdtemp(dir=DATA, prefix="trial-"))
    print(directory, file=sys.stderr, flush=True)
    (directory / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    tasks = []
    for domain, entry in json.loads(INVENTORY.read_text())["data"].items():
        texts = [text for text, _ in examples(domain, "test")]
        tasks.extend(
            (domain, i, texts[i : i + SIZE], entry["label_groups"])
            for i in range(0, len(texts), SIZE)
        )
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(
            pool.map(
                worker,
                [(tasks[i::JOBS], directory, pin["engine"]) for i in range(JOBS)],
            )
        )
    require(receipt() == pin, "Changed")
    files = [directory / f"{d}-{i:04d}.json" for d, i, _, _ in tasks]
    seal = {p.name: digest(p) for p in files}
    manifest = directory / "predictions.json"
    manifest.write_text(json.dumps(seal, sort_keys=True))
    require(all(digest(p) == seal[p.name] for p in files), "Seal")
    results = report([json.loads(p.read_text()) for p in files])
    return {
        "receipt": pin,
        "sealed": digest(manifest),
        "wall_seconds": time.monotonic() - t,
        **results,
    }


if __name__ == "__main__":
    with patch.dict(os.environ, MODEL_POOL_TIMEOUT_SECONDS="180"):
        print(json.dumps(run(), indent=2, allow_nan=False))
