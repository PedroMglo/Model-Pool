"""Pre-registered private documentation recovery, with separate scoring."""

import asyncio
import json
import math
import os
import sys
import time
from collections import Counter
from importlib.metadata import version
from statistics import median

from api_pair import PROMPTS
from api_search import DIMS, MODELS, POLICY
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from math_titles import observe
from olm_review import cli
from orphan_inventory import CAP, PACKAGES, ROOT, inventory
from wheel_inventory import peak

from examples import orphan_links as consumer
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

PLAN = HERE / "orphan-plan.json"
REPORT = HERE / "results/orphan.json"
WHEEL = ROOT.parent / "rebuilt-planlang/model_pool_mcp-0.5.1-py3-none-any.whl"
SHA = "c2422c94d6181fe82ce6af5b1cb005695b85422e604cccda3c32c284a2da96df"
ARMS = ["sparse", "embed", "embed_code", "consensus"]
TRACKS = ["complete", "missing"]
DEADLINE = 300
CASE = 1200


def read(path):
    return json.loads(path.read_text())


def plan(manifest, key):
    verify()
    require(
        os.getenv("MODEL_POOL_CONSUMER") == "orphan-manual"
        and manifest == read(ROOT / "inventory.json")
        and all(v["used"] == CAP for v in manifest.values()),
        "Inventory",
    )
    models = {}
    for cap in DIMS:
        record = verify_artifacts(MODELS[cap])
        require(record["status"] == "ok", "Missing encoder")
        models[cap] = [MODELS[cap], record["revision"]]
    return {
        "protocol": LOCK,
        "dataset": manifest,
        "key_commitment": seal(key),
        "packages": list(PACKAGES),
        "policy": POLICY,
        "arm_seconds": DEADLINE,
        "case_seconds": CASE,
        "max_steps_per_arm": 12,
        "models": models,
        "arms": ARMS,
        "tracks": TRACKS,
        "engine": fingerprint(),
        "consumer": "orphan-manual",
        "wheel": SHA,
        "installed_files": check_install(WHEEL, SHA),
        "versions": {
            k: version(k) for k in ("numpy", "scipy", "onnxruntime", "tokenizers")
        },
        "python": sys.version.split()[0],
        "network": network(),
        "files": {
            k: digest(HERE / k)
            for k in (
                "orphan_trial.py",
                "orphan_inventory.py",
                "orphan_score.py",
                "api_pair.py",
                "api_search.py",
                "check.py",
                "context_migration.py",
                "disconnected_trial.py",
                "horizon_trial.py",
                "isolation_probe.py",
                "math_titles.py",
                "observation/sitecustomize.py",
                "olm_review.py",
                "symbol_inventory.py",
                "wheel_inventory.py",
                "../examples/orphan_links.py",
                "../examples/semantic_index.py",
            )
        },
        "scope": "Supplement only. Installed Python libraries, no imports of candidates. Public functions and immediate methods with first paragraph 30-200 chars up to 260 bytes, own name absent, docstring and decorators stripped, unparsed code 35-400 bytes. Exclude tests, vendored folders and duplicates. First 48 per library by pair hash. Independently ordered sides. Missing removes code positions 0,4,...,44 before any call. No source path, package, association or name supplied to the description encoder.",
        "design": "Each arm recomputes from scratch under 12 MCP steps, 300s, same request ceiling. 1200s per package and condition including preparation and controls. Rotate order by package and condition. Single encoders through analyze. Full pair via ask in PT and EN, balanced by batch. Include discovery, previews and an exclusion per encoder and condition. Verify first batch per encoder via CLI in each package on complete track. Compare score matrices between modes. The local client uses the installed assignment helper. Keep a unique reciprocal winner in a positive-gap one-to-one assignment on row z scores. Primary consensus accepts only identical proposals by Jina and E5. Sparse BM25 uses same rule. Diagnostic alternative averages both standardized matrices, adaptive sends to E5 for confirmation if Jina proposes fewer than 36 links. Adaptive and average are offline ablations only.",
        "measure": "Review-only links. +1 correct, -10 wrong, 0 deferred. Absolute number of correct links, errors, false links on missing code, conflicts, common errors and exclusive hits. Precision on proposed links and coverage over all 48. Gains per package against each single and lexical control, both tracks reported separately. Two-sided exact sign test on non-tied package utility differences, no pooled independence assumption or tuning. At least 98% precision, coverage at least 50% per origin and strict gain vs all controls on both conditions required for further evaluation. No promotion. Do not equate proposed links with human time saved.",
    }


def visible(track):
    return [i for i in range(CAP) if track == "complete" or i % 4]


async def encode(client, arm, cap, docs, codes, offset, models):
    samples = []

    async def send(key, inputs):
        i = len(samples)
        require(key == cap and i < 6, "Batch count")
        args = {"inputs": inputs, "policy": POLICY}
        if arm == "consensus":
            lang = ("pt", "en")[(i + offset) % 2]
            req = {
                **args,
                "instruction": PROMPTS[lang][cap],
                "presentation": "diagnostic",
            }
            pre = await client.tool("ask", preview=True, **req)
            require(
                pre["plan"]["steps"] == [cap] and pre["plan"]["language"] == lang,
                "Prompt plan",
            )
            action = "ask"
        else:
            lang = "structured"
            req = {"request": {**args, "capabilities": [cap]}}
            pre = await client.tool("preview", **req)
            require(pre["planning"]["steps"] == [cap], "Explicit plan")
            action = "analyze"
        require(
            pre["status"] == "preview"
            and not pre["execution"]["steps"]
            and not pre["execution"]["models_loaded"],
            "Preview",
        )
        start = time.monotonic()
        out = await client.tool(action, **req)
        seconds = time.monotonic() - start
        ex = out["execution"]
        require(
            out["status"] == "ok"
            and ex["steps"] == [cap]
            and ex["steps_used"] == ex["models_loaded"] == 1
            and not ex["generative_calls"]
            and seconds < POLICY["max_seconds"],
            "Execution",
        )
        result = out["result"]
        memory = max(peak(client), ex["peak_tree_rss_kib"])
        require(
            out["result_evidence"][cap] == [r["id"] for r in out["evidence"]]
            and out["evidence"]
            and models[cap][1] in result["representation_id"]
            and result["dimension"] == DIMS[cap]
            and 0 < memory <= POLICY["max_mib"] * 1024,
            "Trace, revision or RSS",
        )
        samples.append([seconds, memory, lang, seal([inputs, result])])
        return result

    matrix = await consumer.similarities(send, cap, docs, codes)
    require(len(samples) == 6, "Truncated run")
    ordered = sorted(r[0] for r in samples)
    return matrix, {
        "calls": len(samples),
        "first": samples[0][0],
        "seconds": sum(ordered),
        "p50": median(ordered),
        "p95": ordered[math.ceil(0.95 * len(ordered)) - 1],
        "peak_kib": max(r[1] for r in samples),
        "channels": dict(Counter(r[2] for r in samples)),
        "trace": seal(samples),
        "first_pair": samples[0][3],
        "matrix": seal(matrix.tolist()),
    }


async def control(client, cap, docs, check_cli, expected):
    inputs = {"texts": docs[:16], "embedding_role": "query"}
    req = {"capabilities": [cap], "inputs": inputs, "policy": POLICY}
    denied = await client.tool(
        "analyze",
        request={**req, "policy": {**POLICY, "exclude_models": [MODELS[cap]]}},
    )
    require(
        denied["status"] != "ok"
        and not denied.get("result")
        and not denied["execution"]["models_loaded"]
        and not denied["execution"]["generative_calls"],
        "Excluded encoder",
    )
    if check_cli:
        reply = await asyncio.to_thread(cli, req)
        require(
            reply["status"] == "ok"
            and seal([inputs, reply["result"]]) == expected
            and reply["execution"]["models_loaded"] == 1
            and not reply["execution"]["generative_calls"],
            "CLI mismatch",
        )


async def case(client, docs, codes, track, index, pin, started):
    codes = [codes[j] for j in visible(track)]
    shift = index % len(ARMS)
    runs = {}
    matrices = {}
    predictions = {}
    for arm in ARMS[shift:] + ARMS[:shift]:
        tick = time.monotonic()
        deadline = tick + DEADLINE
        encoders = {}
        if arm == "sparse":
            links = consumer.proposals(consumer.sparse(docs, codes), deadline)
        elif arm == "consensus":
            for cap in list(DIMS)[:: 1 if index % 2 else -1]:
                matrices[cap], encoders[cap] = await encode(
                    client, arm, cap, docs, codes, index, pin["models"]
                )
            reply = consumer.reconcile(
                matrices["embed"], matrices["embed_code"], deadline
            )
            links = reply["links"]
        else:
            matrix, encoders[arm] = await encode(
                client, arm, arm, docs, codes, index, pin["models"]
            )
            links = consumer.proposals(matrix, deadline)
        elapsed = time.monotonic() - tick
        require(elapsed < DEADLINE, "Arm timeout")
        runs[arm] = {"wall": elapsed, "encoders": encoders}
        predictions[arm] = links
    for cap in DIMS:
        previous = runs[cap]["encoders"][cap]
        require(
            previous["matrix"] == runs["consensus"]["encoders"][cap]["matrix"],
            "Interface drift",
        )
        await control(client, cap, docs, track == "complete", previous["first_pair"])
    predictions["average"] = consumer.proposals(
        sum(consumer.standard(m) for m in matrices.values()) / 2, started + CASE
    )
    predictions["adaptive"] = (
        predictions["embed_code"]
        if len(predictions["embed_code"]) >= 36
        else predictions["consensus"]
    )
    require(time.monotonic() - started < CASE, "Case timeout")
    return {
        "runs": runs,
        "elapsed": time.monotonic() - started,
        "links": {k: sorted(v.items()) for k, v in predictions.items()},
        "conflicts": sorted(reply["conflicts"]),
    }


async def predict():
    start = time.monotonic()
    manifest, tasks, key = inventory()
    pin = plan(manifest, key)
    require(pin == read(PLAN), "Plan mismatch")
    del key
    events = ROOT / "events"
    require(not events.exists(), "Existing run")
    hashes = {}
    with observe(events):
        async with connect(
            {}, [str(HERE.parent), "detached_help_private_marker"]
        ) as client:
            for i, name in enumerate(PACKAGES):
                for j, track in enumerate(TRACKS):
                    label = name + "-" + track
                    data = await case(client, *tasks[name], track, i + j, pin, start)
                    path = ROOT / (label + ".json")
                    save(path, data)
                    hashes[label] = digest(path)
                    print(label, flush=True)
                    start = time.monotonic()
    counts = Counter(events.read_text().splitlines())
    require(
        counts == {"started": 314, "worker": 300, "server": 1, "cli": 12}, "Observer"
    )
    require(pin == plan(manifest, inventory()[2]), "Drift")
    save(
        ROOT / "commit.json",
        {"plan": digest(PLAN), "files": hashes, "events": dict(counts)},
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        manifest, _, key = inventory()
        save(PLAN, plan(manifest, key))
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(predict())
