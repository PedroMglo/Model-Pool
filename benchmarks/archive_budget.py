"""An offline consumer chooses complete recordings under a storage budget.

Read-only. Never copy or move the selected media. Use isolated file grants and
pass only integer resource demands and utilities to the critical decision.
"""

import asyncio
import json
import math
import os
import sys
import tempfile
import time
import wave
from collections import Counter
from itertools import combinations
from pathlib import Path
from unittest.mock import patch

from ami_mirror import recording
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from olm_review import cli
from selection_review import greedy
from selection_stdio import validate

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

BASE = HERE.parent / "artifacts/benchmarks/v1"
PLAN = HERE / "archive-budget-plan.json"
WORK = BASE / "archive-budget"
FILES = {
    "falar": "falar-inputs.json",
    "ami": "ami-audio-files.json",
    "ocw": "ocw-packets.json",
}
BLOCK = 65536
LIMIT = 12
FRACTIONS = [25, 50, 75]
META = "media_info"
PICK = "optimize_selection"
PROMPTS = {
    META: ["Metadados", "Metadata"],
    PICK: ["Otimiza a seleção", "Optimize selection"],
}
BUDGET = {"max_threads": 1, "max_seconds": 30, "max_mib": 2048}
POLICIES = {
    META: {**BUDGET, "max_steps": 1},
    PICK: {**BUDGET, "max_steps": 2, "risk": "critical"},
}


def sources():
    for source, file in FILES.items():
        doc = json.loads((HERE / file).read_text())
        require(doc["protocol"] == LOCK, "Manifest")
        if source == "ocw":
            for clip in doc["clips"]:
                yield source, BASE / "ocw/clips" / clip["file"], clip["sha256"]
        elif source == "ami":
            for name, clip in doc["files"].items():
                yield source, recording(name), clip["sha256"]
        else:
            for name, clip in doc["samples"].items():
                yield source, BASE / "M01/clips" / (name + ".wav"), clip["sha256"]


def groups():
    # Keep a whole origin in each stratum. Balance block sizes without labels.
    for source in FILES:
        files = sorted((sha, path) for k, path, sha in sources() if source == k)
        n = len(files)
        count = math.ceil(n / LIMIT)
        for i in range(count):
            yield source, i, files[n * i // count : n * (i + 1) // count]


def pin():
    verify()
    network()
    require(os.getenv("MODEL_POOL_CONSUMER") == "media-pack", "Consumer")
    inventory = {k: [] for k in FILES}
    for k, i, files in groups():
        require(i == len(inventory[k]) and 2 <= len(files) <= LIMIT, "Partition")
        rows = []
        for sha, path in files:
            require(digest(path) == sha, "File identity")
            rows.append([sha, path.stat().st_size])
        inventory[k].append(rows)
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "helpers": {
            name: digest(HERE / name)
            for name in (
                "archive_budget.py",
                "ami_mirror.py",
                "ami_download.py",
                "media_inventory.py",
                "check.py",
                "isolation_probe.py",
                "olm_review.py",
                "selection_review.py",
                "selection_stdio.py",
                "disconnected_trial.py",
            )
        },
        "sources": {
            k: {
                "manifest": digest(HERE / name),
                "partition": seal(inventory[k]),
                "files": sum(map(len, inventory[k])),
                "groups": len(inventory[k]),
            }
            for k, name in FILES.items()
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
            ]
        ),
        "block_bytes": BLOCK,
        "percentages": FRACTIONS,
        "max_items": LIMIT,
        "policy": POLICIES,
        "prompts": PROMPTS,
        "case_seconds": 1200,
        "scope": "Diagnostic crossover on previously used files. No transcript or reference duration in the request. Group by origin then file digest. Full items only. Charge 64 KiB blocks rounded up per file. Maximize playable deciseconds rounded to nearest, ties to even. Never create an archive.",
        "controls": "Measure metadata against PCM sample counts or archived ffprobe duration (shared FFmpeg lineage for OCW, not independent). Critical selection requires CP-SAT with a separate DP proof. Compare density greedy and enumerate every subset using reference durations after sealing. Deny missing verification, test revoked grants, preview every request, PT/EN ask and CLI on first case of each source and capability. Unavailable inputs block the whole group. Count all failures.",
    }


def units(seconds):
    require(math.isfinite(seconds) and 0 < seconds <= 100000, "Duration")
    return round(seconds * 10)


def exhaustive(weights, values, capacity):
    require(0 < len(weights) == len(values) <= LIMIT, "Enumeration scope")
    return max(
        sum(values[i] for i in chosen)
        for k in range(len(values) + 1)
        for chosen in combinations(range(len(values)), k)
        if sum(weights[i] for i in chosen) <= capacity
    )


def extract(out, cap, inputs):
    run = out["execution"]
    require(
        not run["models_loaded"]
        and not run["generative_calls"]
        and run["peak_tree_rss_kib"] <= BUDGET["max_mib"] * 1024,
        "Unexpected resources",
    )
    if out["status"] != "ok":
        require(not out.get("result"), "Partial decision")
        return {"error": out["error"]["code"]}
    if cap == PICK:
        value = validate(out, inputs)
        return {"value": value, "selected": out["result"]["selected"]}
    (proof,) = out["evidence"]
    r = out["result"]
    require(
        run["steps"] == [META]
        and run["steps_used"] == 1
        and proof["capability"] == META
        and proof["source"] == 0
        and proof["id"] in out["result_evidence"]["metadata"]
        and r["streams"],
        "Metadata audit",
    )
    secs = r["duration_seconds"]
    return {
        "value": units(secs),
        "seconds": secs,
        "streams": sorted([item["type"], item["codec"]] for item in r["streams"]),
    }


async def request(client, cap, inputs, private, audit, token=None):
    args = {"policy": POLICIES[cap], "inputs": inputs}
    if token:
        args["file_ref"] = token
    req = {"capabilities": [cap], **args}
    plan = await client.tool("preview", request=req)
    require(
        plan["status"] == "preview"
        and not plan["execution"]["steps"]
        and any(n["capability"] == cap for n in plan["planning"]["graph"]),
        "Preview",
    )
    if cap == PICK:
        require(plan["planning"]["risk"] == "critical", "Risk")
        denied = await client.tool(
            "analyze", request={**req, "policy": {**args["policy"], "max_steps": 1}}
        )
        require(
            denied["status"] == "abstain"
            and not denied.get("result")
            and not denied["execution"]["steps"],
            "Missing verification",
        )
    start = time.monotonic()
    out = await client.tool("analyze", request=req)
    elapsed = time.monotonic() - start
    row = extract(out, cap, inputs)
    if audit:
        variants = [
            await client.tool(
                "ask", instruction=prompt, **args, presentation="diagnostic"
            )
            for prompt in PROMPTS[cap]
        ]
        variants.append(await asyncio.to_thread(cli, req))
        require(all(k not in json.dumps(variants) for k in private), "CLI disclosure")
        parity = []
        for answer in variants:
            alt = extract(answer, cap, inputs)
            parity.append(
                "error" not in row
                and (row == alt if cap == META else row["value"] == alt.get("value"))
            )
        row["parity"] = parity
    row.update(elapsed=elapsed, peak=out["execution"]["peak_tree_rss_kib"])
    return row


async def run_group(client, private, files, audit):
    start = time.monotonic()
    metadata = []
    for i, (_, path) in enumerate(files):
        token = grant(path)["file_ref"]
        try:
            row = await request(client, META, {}, private, audit and not i, token)
        finally:
            revoke(token)
        denied = await client.tool(
            "analyze",
            request={
                "capabilities": [META],
                "file_ref": token,
                "inputs": {},
                "policy": POLICIES[META],
            },
        )
        require(
            denied.get("error", {}).get("code") == "invalid_reference"
            and not denied.get("result")
            and not denied["execution"]["steps"],
            "Revocation",
        )
        metadata.append(row)
    weights = [(p.stat().st_size + BLOCK - 1) // BLOCK for _, p in files]
    decisions = []
    if not any("error" in row for row in metadata):
        for j, pct in enumerate(FRACTIONS):
            inputs = {
                "weights": weights,
                "values": [r["value"] for r in metadata],
                "capacity": sum(weights) * pct // 100,
            }
            decisions.append(
                await request(client, PICK, inputs, private, audit and not j)
            )
    return {
        "metadata": metadata,
        "decisions": decisions,
        "elapsed": time.monotonic() - start,
    }


async def generate(home, probe):
    start = time.monotonic()
    network()
    private = [str(home), str(BASE), "archive_private_probe_708"]
    if probe:
        files = []
        for i in range(3):
            f = home / f"{i}.wav"
            with wave.open(str(f), "wb") as w:
                w.setparams((1, 2, 16000, 0, "NONE", ""))
                w.writeframes(bytes(32000 * (i + 1)))
            files.append((digest(f), f))
    else:
        identity = pin()
        require(identity == json.loads(PLAN.read_text()), "Drift")
        WORK.mkdir()
    (home / private[-1]).write_text(private[-1])
    launch = asyncio.create_subprocess_exec
    hashes = {}
    with (home / "err").open("xb") as log:

        async def logged(*args, **kwargs):
            return await launch(*args, stderr=log, **kwargs)

        with patch.object(asyncio, "create_subprocess_exec", logged):
            async with connect({}, private) as client:
                overhead = time.monotonic() - start
                if probe:
                    return await run_group(client, private, files, True)
                for k, i, batch in groups():
                    row = await run_group(client, private, batch, i == 0)
                    dest = WORK / f"{k}-{i}.json"
                    with dest.open("x") as stream:
                        json.dump(row, stream, allow_nan=False)
                    hashes[dest.name] = digest(dest)
                    print(dest.name, file=sys.stderr, flush=True)
    require(
        all(s not in (home / "err").read_text() for s in private), "Server disclosure"
    )
    require(pin() == identity, "Final drift")
    with (WORK / "seal").open("x") as stream:
        json.dump(
            {"overhead": overhead, "plan": digest(PLAN), "hashes": hashes},
            stream,
            sort_keys=True,
        )


def reference(path):
    if path.suffix == ".wav":
        with wave.open(str(path), "rb") as w:
            require(
                w.getsampwidth() == 2
                and w.getcomptype() == "NONE"
                and w.getframerate() == 16000,
                "PCM profile",
            )
            return w.getnframes() / w.getframerate(), [["audio", "pcm_s16le"]]
    manifest = json.loads((HERE / FILES["ocw"]).read_text())
    (entry,) = [clip for clip in manifest["clips"] if clip["file"] == path.name]
    return entry["duration"], [["audio", "aac"], ["video", "h264"]]


def metrics(rows, n, correct):
    times = sorted(r["elapsed"] for r in rows)
    checks = [v for r in rows for v in r.get("parity", [])]
    errors = Counter(r["error"] for r in rows if "error" in r)
    accepted = len(rows) - sum(errors.values())
    require(0 <= correct <= accepted <= n, "Audit counts")
    return {
        "eligible": n,
        "accepted": accepted,
        "correct": correct,
        "errors": dict(errors),
        "blocked": n - len(rows),
        "traced": accepted,
        "parity": checks,
        "coverage": accepted / n,
        "precision": correct / accepted if accepted else None,
        "seconds": sum(times),
        "p50": times[math.ceil(0.5 * len(times)) - 1] if times else None,
        "p95": times[math.ceil(0.95 * len(times)) - 1] if times else None,
        "max_seconds": max(times, default=0),
        "peak_kib": max((r["peak"] for r in rows), default=0),
    }


def evaluate(source, hashes):
    records, decisions, audit, files = [], [], [], {}
    exact = optimal = 0
    worst = longest = 0
    for k, i, batch in groups():
        if k != source:
            continue
        path = WORK / f"{k}-{i}.json"
        files[path.name] = digest(path)
        require(files[path.name] == hashes[path.name], "Changed predictions")
        row = json.loads(path.read_text())
        longest = max(longest, row["elapsed"])
        meta = row["metadata"]
        picks = row["decisions"]
        require(
            len(meta) == len(batch)
            and len(picks)
            == (0 if any("error" in r for r in meta) else len(FRACTIONS)),
            "Scope",
        )
        records.extend(meta)
        decisions.extend(picks)
        truth, weights = [], []
        for (_, p), answer in zip(batch, meta, strict=True):
            duration, streams = reference(p)
            truth.append(units(duration))
            weights.append(math.ceil(p.stat().st_size / BLOCK))
            if "error" not in answer:
                error = abs(answer["seconds"] - duration)
                worst = max(worst, error)
                exact += (
                    error <= 1e-6
                    and answer["streams"] == streams
                    and answer["value"] == truth[-1]
                )
        for j, pct in enumerate(FRACTIONS):
            cap = sum(weights) * pct // 100
            oracle = exhaustive(weights, truth, cap)
            result = {"group": i, "percent": pct, "capacity": cap, "optimum": oracle}
            if picks:
                estimates = [r["value"] for r in meta]
                order = sorted(
                    range(len(batch)),
                    key=lambda t: estimates[t] / weights[t],
                    reverse=True,
                )
                chosen = []
                space = cap
                for pos in order:
                    if weights[pos] <= space:
                        space -= weights[pos]
                        chosen.append(pos)
                require(
                    sum(estimates[t] for t in chosen)
                    == greedy(cap, estimates, weights),
                    "Control",
                )
                result["greedy"] = sum(truth[t] for t in chosen)
                decision = picks[j]
                if "error" not in decision:
                    actual = sum(truth[t] for t in decision["selected"])
                    require(
                        actual <= oracle
                        and sum(weights[t] for t in decision["selected"]) <= cap,
                        "Enumeration",
                    )
                    result.update(actual=actual, reported=decision["value"])
                    optimal += actual == oracle == decision["value"]
            audit.append(result)
    pairs = [r for r in audit if "actual" in r]
    return {
        "evidence": seal(files),
        "longest_batch": longest,
        "max_duration_error_seconds": worst,
        "media": metrics(records, len(records), exact),
        "selection": metrics(decisions, len(audit), optimal),
        "revoked": len(records),
        "denied_verification_budget": len(decisions),
        "comparison": {
            "paired": len(pairs),
            "wins": sum(r["actual"] > r["greedy"] for r in pairs),
            "losses": sum(r["actual"] < r["greedy"] for r in pairs),
            "gain_deciseconds": sum(r["actual"] - r["greedy"] for r in pairs),
        },
        "audit": audit,
    }


def score():
    start = time.monotonic()
    identity = pin()
    proof = json.loads((WORK / "seal").read_text())
    require(
        identity == json.loads(PLAN.read_text())
        and proof["plan"] == digest(PLAN)
        and set(proof["hashes"]) == {f"{k}-{i}.json" for k, i, _ in groups()},
        "Seal",
    )
    results = {k: evaluate(k, proof["hashes"]) for k in FILES}
    longest = (
        proof["overhead"]
        + max(row["longest_batch"] for row in results.values())
        + time.monotonic()
        - start
    )
    require(longest < identity["case_seconds"], "Deadline")
    return {
        "receipt": identity,
        "seal": digest(WORK / "seal"),
        "max_case": longest,
        "results": results,
    }


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as d,
        patch.dict(os.environ, XDG_RUNTIME_DIR=d, MODEL_POOL_HOME=d),
    ):
        action = sys.argv[1]
        if action in ("probe", "run"):
            result = asyncio.run(generate(Path(d), action == "probe"))
        elif action in ("plan", "score"):
            result = pin() if action == "plan" else score()
        else:
            raise ValueError("Action")
        if result is not None:
            print(json.dumps(result, indent=2, allow_nan=False))
