"""Transfer probe with previously untested pt_br TEDx recordings from local CORAA."""

import asyncio
import csv
import hashlib
import json
import re
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import coraa
import falar_score
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from falar_mcp import cli
from paired import interval
from shared_speech import CAPS, POLICY, PROMPTS, QUERY
from shared_speech_score import locations
from speech_handoff import BASE, SMALL, read
from speech_recovery_trial import INPUTS, extract

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

ROOT = coraa.ROOT / "brazil"
PLAN = HERE / "speech-brazil-plan.json"
ARMS = {
    "base": (BASE, "adaptive"),
    "fixed": (BASE, "fixed"),
    "small": (SMALL, "fixed"),
    "team": (BASE, "fixed"),
}
LIMIT = 900


def sample(labels=False):
    require(digest(coraa.CSV) == coraa.LIST, "Metadata")
    groups = defaultdict(dict)
    previous = {v[1] for v in coraa.index().values()}
    with coraa.CSV.open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            if row["dataset"] != "TEDx Talks" or row["variety"] != "pt_br":
                continue
            path = row["file_path"]
            require(re.fullmatch(r"[\w/-]+-\d+\.wav", path), "Path")
            unit = seal(path.rsplit("-", 1)[0])
            require(
                unit not in previous and seal(path) not in groups[unit],
                "Recording overlap",
            )
            groups[unit][seal(path)] = row["text"] if labels else path
    require(
        len(groups) == 14 and sum(map(len, groups.values())) == 814,
        "Archive population",
    )
    return {min(group): group[min(group)] for _, group in sorted(groups.items())}


def pin(home):
    verify()
    files = sample()
    (home / "models" / SMALL).symlink_to(
        (coraa.MODELS[SMALL] / "models" / SMALL).resolve(strict=True)
    )
    models = {n: verify_artifacts(n)["revision"] for n in (BASE, SMALL)}
    require(digest(coraa.ZIP) == coraa.SHA, "Audio archive")
    with ZipFile(coraa.ZIP) as archive:
        hashes = {
            k: hashlib.sha256(archive.read(p)).hexdigest() for k, p in files.items()
        }
    require(len(set(hashes.values())) == len(files), "Duplicate audio")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": fingerprint(),
        "models": models,
        "isolation": network(),
        "partition": seal(list(files)),
        "audio": seal(hashes),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "shared_speech.py",
                "shared_speech_score.py",
                "speech_handoff.py",
                "speech_recovery_trial.py",
                "falar_mcp.py",
                "coraa.py",
                "check.py",
                "falar_score.py",
                "paired.py",
            )
        },
        "source": read(HERE / "coraa-plan.json")["source"],
        "license": "CC BY-NC-ND 4.0 per authors. Local noncommercial research, aggregates only.",
        "archive": coraa.SHA,
        "metadata": coraa.LIST,
        "inputs": INPUTS,
        "policy": POLICY,
        "arms": {k: list(v) for k, v in ARMS.items()},
        "case_seconds": LIMIT,
        "prompts": PROMPTS,
        "scope": "Supplement, not official M01. CORAA test pt_br TEDx only. One clip per recording prefix, smallest sealed path in each, sorted by sealed prefix. 14 prefixes disjoint from pt_pt. Speaker and training overlap unknown. One corpus. No tuning or promotion. Four analyze arms in rotating order, same joint requests and ceilings. Single models run without repetition guard. Team starts fixed Base and may retry Small on explicit repetition only. Also check PT and EN ask and CLI team for every case separately. One fresh worker per decode. No deterministic ASR available.",
        "metrics": "Pooled WER including refusals as silence, lexical negation and number errors per FalAR. Paired 95% resampling by prefix with v1 seed. Exact count of case-sensitive substring que against supplied reference including missing cases. Check hit locations against accepted segments. Report coverage, agreement of team interfaces, latency, memory, steps, model loads, differences and unique wins. No independent critical decisions.",
    }


def decode(out, arm, pin):
    ex = out["execution"]
    require(
        not ex["generative_calls"] and ex["steps_used"] <= POLICY["max_steps"], "Budget"
    )
    if out["status"] != "ok":
        require(not out.get("result") and not out.get("evidence"), "Failure content")
        return {
            "error": out["error"]["code"],
            "steps": ex["steps_used"],
            "peak": ex.get("peak_tree_rss_kib"),
            "loads": ex["models_loaded"],
        }
    if arm == "team":
        record = extract(out, pin["models"])
        record["loads"] = len(record["attempts"])
        return record
    model, mode = ARMS[arm]
    op = out["operations"][0]["provenance"]
    result = out["result"]
    speech = result["transcribe"]["segments"]
    require(
        op["model"] == model
        and op["revision"] == pin["models"][model]
        and op["speech_decoding"] == mode
        and ex["models_loaded"] == 1
        and ex["steps"] == CAPS
        and ex["steps_used"] == 2
        and speech
        and all(out["evidence"][0]["id"] in out["result_evidence"][k] for k in CAPS),
        "Single model trace",
    )
    literal = result["literal"]
    hits = [
        [m["at"] if "at" in m else m["page"]["start"], m["line"], m["column"]]
        for m in literal["matches"]
    ]
    require(
        literal["case_sensitive"]
        and not literal["truncated"]
        and literal["count"] == len(hits)
        and hits == locations(speech),
        "Literal search",
    )
    return {
        "segments": [[s[k] for k in ("start", "end", "text")] for s in speech],
        "locations": hits,
        "steps": 2,
        "loads": 1,
        "peak": ex["peak_tree_rss_kib"],
    }


async def exercise(client, token, i, pin):
    names = list(ARMS)
    n = i % len(names)
    rows = {}
    args = {"file_ref": token, "policy": POLICY, "inputs": INPUTS}
    team = {**args, "capabilities": CAPS, "language": "pt"}
    for arm in names[n:] + names[:n]:
        model, mode = ARMS[arm]
        req = (
            team
            if arm == "team"
            else {
                **team,
                "policy": {
                    **POLICY,
                    "exclude_models": [BASE if model == SMALL else SMALL],
                },
                "inputs": {"query": QUERY, "speech_decoding": mode},
            }
        )
        preview = await call(client, "preview", {"request": req})
        require(
            preview["status"] == "preview"
            and not preview["execution"]["steps"]
            and preview["planning"]["graph"][0]["provider"]["id"] == model,
            "Preview",
        )
        start = time.monotonic()
        out = await call(client, "analyze", {"request": req})
        elapsed = time.monotonic() - start
        rows[arm] = {**decode(out, arm, pin), "seconds": elapsed}
    others = [
        await call(
            client, "ask", {**args, "presentation": "diagnostic", "instruction": q}
        )
        for q in PROMPTS
    ]
    others.append(await asyncio.to_thread(cli, team))
    for label, out in zip(("pt", "en", "cli"), others, strict=True):
        rows[label] = decode(out, "team", pin)
    return rows


async def run(home, proof):
    require(proof == read(PLAN), "Plan drift")
    ROOT.mkdir()
    hashes = {}
    with ZipFile(coraa.ZIP) as archive:
        async with server() as (client, _):
            info = await call(client, "capabilities", {})
            require(
                "speech_recovery" in info["contracts"]["transcribe"]
                and "literal" in info["contracts"],
                "Discovery",
            )
            for i, (key, name) in enumerate(sample().items()):
                start = time.monotonic()
                path = home / "segment.wav"
                path.write_bytes(archive.read(name))
                token = grant(path, ttl=LIMIT)["file_ref"]
                try:
                    rows = await exercise(client, token, i, proof)
                finally:
                    revoke(token)
                elapsed = time.monotonic() - start
                require(elapsed < LIMIT, "Deadline")
                target = ROOT / f"{key}.json"
                target.write_text(
                    json.dumps({"seconds": elapsed, "arms": rows}, allow_nan=False)
                )
                hashes[key] = digest(target)
                print("case", i + 1, flush=True, file=sys.stderr)
    require(
        fingerprint() == proof["engine"] and network() == proof["isolation"],
        "Environment drift",
    )
    (ROOT / "seal").write_text(
        json.dumps({"plan": digest(PLAN), "files": hashes}, sort_keys=True)
    )


def score():
    verify()
    proof = read(PLAN)
    receipt = read(ROOT / "seal")
    paths = {k: ROOT / f"{k}.json" for k in sample()}
    require(
        digest(PLAN) == receipt["plan"]
        and proof["protocol"] == LOCK
        and proof["partition"] == seal(list(paths))
        and proof["adapter"] == digest(Path(__file__))
        and all(digest(HERE / k) == v for k, v in proof["helpers"].items())
        and {k: digest(p) for k, p in paths.items()} == receipt["files"],
        "Seal",
    )
    refs = sample(labels=True)
    stats = {arm: Counter() for arm in ARMS}
    cases = []
    deltas = defaultdict(list)
    parity = Counter()
    for key, path in paths.items():
        data = read(path)
        rows = data["arms"]
        require(data["seconds"] < LIMIT, "Case time")
        entry = {"seconds": data["seconds"], "arms": {}}
        errors = {}
        for arm in ARMS:
            row = rows[arm]
            segments = [
                dict(zip(("start", "end", "text"), s, strict=True))
                for s in row.get("segments", [])
            ]
            metric = falar_score.measure(refs[key], segments)
            require(metric["words"] > 0, "Empty reference")
            metric["accepted"] = int("error" not in row)
            metric["exact_count"] = int(
                metric["accepted"] and len(row["locations"]) == refs[key].count(QUERY)
            )
            metric["recovered"] = int(
                arm == "team" and row["loads"] == 2 and metric["accepted"]
            )
            entry["arms"][arm] = {
                k: row.get(k) for k in ("seconds", "steps", "loads", "peak", "error")
            }
            entry["arms"][arm].update(metric)
            stats[arm].update(metric)
            errors[arm] = metric["edits"]
            deltas[arm].append((key, metric["edits"], metric["words"]))
        for arm in ("pt", "en", "cli"):
            parity[arm] += int(
                all(
                    rows[arm].get(k) == rows["team"].get(k)
                    for k in ("segments", "locations", "error", "steps", "loads")
                )
            )
        entry["exclusive"] = errors["team"] < min(
            v for k, v in errors.items() if k != "team"
        )
        entry["loss"] = errors["team"] > max(
            v for k, v in errors.items() if k != "team"
        )
        cases.append(entry)
    results = {}
    for arm, m in stats.items():
        rows = [c["arms"][arm] for c in cases]
        times = sorted(r["seconds"] for r in rows)
        diff = [
            (key, t - b, n)
            for (key, t, n), (_, b, _) in zip(deltas["team"], deltas[arm], strict=True)
        ]
        results[arm] = {
            **m,
            "wer": m["edits"] / m["words"],
            "wer_ci": interval(deltas[arm]),
            "team_delta_ci": interval(diff),
            "team_wins": sum(d < 0 for _, d, _ in diff),
            "team_losses": sum(d > 0 for _, d, _ in diff),
            "p50_seconds": (times[6] + times[7]) / 2,
            "p95_seconds": times[-1],
            "first_seconds": rows[0]["seconds"],
            "warm_client_seconds": sum(r["seconds"] for r in rows[1:]),
            "seconds": sum(times),
            "peak": max(r["peak"] or 0 for r in rows),
            "steps": sum(r["steps"] for r in rows),
            "loads": sum(r["loads"] for r in rows)
            if all(r["loads"] is not None for r in rows)
            else None,
        }
    return {
        "plan": digest(PLAN),
        "seal": digest(ROOT / "seal"),
        "parity": parity,
        "results": results,
        "cases": cases,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["score"]:
        print(json.dumps(score(), indent=2, allow_nan=False))
    else:
        with coraa.isolated(BASE) as home:
            proof = pin(home)
            if sys.argv[1:] == ["plan"]:
                with PLAN.open("x") as stream:
                    print(json.dumps(proof, indent=2, sort_keys=True), file=stream)
            else:
                require(sys.argv[1:] == ["run"], "Expected plan, run or score")
                asyncio.run(run(home, proof))
