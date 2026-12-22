"""Recheck both planning and delivery, preserving all prior refusal observations."""

import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from statistics import median
from unittest.mock import patch

import open_boxes as previous
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

PLAN = HERE / "no-match-plan.json"
FOLDER = previous.source.ROOT.parent / "nomatch" / "checks"
BOX = "detect_objects"
ENTITY = "extract_entities"
MODELS = {BOX: "yolos-int8", ENTITY: "gliner-multi"}
PROMPTS = {
    BOX: previous.detect.PROMPTS,
    ENTITY: {"pt": "Extrai entidades", "en": "Extract entities"},
}
TEXTS = ["It is quiet here.", "Está tudo calmo."]
POLICY = {
    BOX: previous.detect.POLICY,
    ENTITY: {"max_seconds": 90, "max_threads": 1, "max_mib": 6000, "max_steps": 1},
}


def plan():
    verify()
    reports = {
        k: digest(HERE / "results" / k)
        for k in ("open-boxes.json", "open-box-parity.json", "open-image.json")
    }
    images = json.loads((HERE / "results/open-boxes.json").read_text())
    require(
        previous.source.inventory() == json.loads(previous.source.FILES.read_text())
        and digest(previous.WORK / "seal") == images["sealed"],
        "Reference photos",
    )
    versions = {}
    for name in [*MODELS.values(), "gliner-backbone"]:
        manifest = verify_artifacts(name)
        require(manifest["status"] == "ok", "Installed revision")
        versions[name] = manifest["revision"]
    require(versions[MODELS[BOX]] == images["receipt"]["model"], "Changed detector")
    return {
        "protocol": LOCK,
        "engine": fingerprint(),
        "isolation": network(),
        "baseline": reports,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "no_match_trial.py",
                "open_boxes.py",
                "open_image_source.py",
                "open_image_trial.py",
                "isolation_probe.py",
                "check.py",
                "disconnected_trial.py",
                "horizon_trial.py",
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
            ]
        ),
        "partition": seal(previous.trial.population()),
        "cases": previous.source.SIZE,
        "models": versions,
        "policy": POLICY,
        "prompts": PROMPTS,
        "case_seconds": 500,
        "scope": "Diagnostic replay. All 256 previous Open Images predictions by hash. Verify preview routing, measured provider, trace, refusal status, unchanged boxes and cost separately. Compare ask PT/EN and CLI on every previous refusal and every 64th image. No gain, no promotion.",
        "entity_control": {
            "texts": TEXTS,
            "labels": ["person"],
            "scope": "Additional local bilingual negative control, no quality credit.",
        },
    }


def cli(req):
    p = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps(req),
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )
    out = json.loads(p.stdout)
    require(p.returncode == (0 if out["status"] == "ok" else 1), "CLI status")
    return out


def verify_out(out, cap, version):
    ex = out["execution"]
    require(
        ex["steps_used"] == 1
        and ex["models_loaded"] == 1
        and ex["generative_calls"] == 0
        and 0 < ex["peak_tree_rss_kib"] <= POLICY[cap]["max_mib"] * 1024,
        "Worker cost",
    )
    if out["status"] == "ok":
        require(
            not ex.get("no_matches")
            and out["evidence"]
            and out["result_evidence"]
            and ex["steps"] == [cap],
            "Successful result",
        )
        provider = out["operations"][0]["provenance"]
        result = out["result"]["objects" if cap == BOX else "entities"]
        require(result, "No empty success")
    else:
        require(
            out["status"] == "abstain"
            and out["error"]["code"] == "empty_result"
            and not out.get("result")
            and not out.get("evidence")
            and not out.get("result_evidence"),
            "Refusal",
        )
        trace = out["failure_trace"]
        require(
            trace["code"] == "empty_result"
            and trace["worker_attempts"] == 1
            and trace["worker_errors"] == [{"capability": cap, "code": "empty_result"}],
            "Refusal trace",
        )
        (provider,) = ex["no_matches"]
        require(
            provider["capability"] == cap
            and provider["peak_tree_rss_kib"] == ex["peak_tree_rss_kib"]
            and provider["elapsed_ms"] >= 0,
            "Cost provenance",
        )
        result = []
    require(
        provider["model"] == MODELS[cap] and provider["revision"] == version, "Provider"
    )
    return result


async def check(client, pin, cap, args, expected, control, private):
    start = time.monotonic()
    version = pin["models"][MODELS[cap]]
    shared = {"policy": POLICY[cap], **args}
    req = {"capabilities": [cap], **shared}
    preview = await client.tool("preview", request=req)
    graph = preview["planning"]["graph"]
    require(
        preview["status"] == "preview"
        and preview["planning"]["steps"] == [cap]
        and preview["execution"]["models_loaded"] == 0
        and not preview["execution"]["steps"]
        and len(graph) == 1
        and graph[0]["provider"]["id"] == MODELS[cap]
        and graph[0]["provider"]["revision"] == version,
        "Planned provider",
    )
    begin = time.monotonic()
    out = await client.tool("analyze", request=req)
    elapsed = time.monotonic() - begin
    require(verify_out(out, cap, version) == expected, "Detection drift")
    if control:
        more = [
            await client.tool(
                "ask", instruction=prompt, presentation="diagnostic", **shared
            )
            for prompt in PROMPTS[cap].values()
        ]
        more.append(await asyncio.to_thread(cli, req))
        require(
            all(
                verify_out(r, cap, version) == expected and r["status"] == out["status"]
                for r in more
            ),
            "Parity",
        )
        require(all(k not in json.dumps(more) for k in private), "Disclosure")
    runtime = time.monotonic() - start
    require(
        0 < elapsed <= POLICY[cap]["max_seconds"] and runtime <= pin["case_seconds"],
        "Deadline",
    )
    return {
        "status": out["status"],
        "seconds": elapsed,
        "case_seconds": runtime,
        "peak": out["execution"]["peak_tree_rss_kib"],
        "control": control,
        "matches": len(expected),
        "answer": seal(expected),
    }


async def run(home):
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Plan drift")
    FOLDER.mkdir()
    baseline = json.loads((previous.WORK / "seal").read_text())
    private = [str(home), str(HERE.parent), "private_image_check_204"]
    rows = []
    hashes = {}
    async with connect({}, private) as client:
        caps = (await client.tool("capabilities"))["contracts"]
        require(set(MODELS) <= set(caps), "Discovery")
        for i, (key, sha) in enumerate(previous.trial.population()):
            path = home / "private_image_check_204.jpg"
            path.write_bytes(
                (previous.source.ROOT / "photos" / (key + ".jpg")).read_bytes()
            )
            saved = previous.WORK / f"{i}.json"
            require(
                digest(path) == sha and digest(saved) == baseline["hashes"][str(i)],
                "Frozen input",
            )
            old = json.loads(saved.read_text())
            token = grant(path, ttl=pin["case_seconds"])["file_ref"]
            try:
                row = await check(
                    client,
                    pin,
                    BOX,
                    {"file_ref": token, "inputs": {}},
                    old["objects"],
                    i % 64 == 0 or not old["objects"],
                    private + [token],
                )
            finally:
                revoke(token)
            target = FOLDER / f"{i}.json"
            save(target, row)
            hashes[str(i)] = digest(target)
            rows.append(row)
            if i % 16 == 0:
                print(i + 1, previous.source.SIZE, file=sys.stderr, flush=True)
        entity = await check(
            client,
            pin,
            ENTITY,
            {"inputs": {"texts": TEXTS, "labels": ["person"]}},
            [],
            True,
            private + TEXTS,
        )
    require(pin == plan(), "Final drift")
    save(FOLDER / "seal", {"plan": digest(PLAN), "hashes": hashes, "entity": entity})
    times = sorted(r["seconds"] for r in rows)
    return {
        "receipt": pin,
        "sealed": digest(FOLDER / "seal"),
        "statuses": Counter(r["status"] for r in rows),
        "planned": len(rows),
        "executed": len(rows),
        "traced": len(rows),
        "controls": dict(Counter(r["status"] for r in rows if r["control"])),
        "boxes": sum(r["matches"] for r in rows),
        "entity": entity,
        "promotion": False,
        "cost": {
            "p50": median(times),
            "p95": times[math.ceil(0.95 * len(times)) - 1],
            "max": max(times),
            "peak": max(r["peak"] for r in rows),
            "seconds": sum(times),
        },
    }


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, MODEL_POOL_HOME=tmp, XDG_RUNTIME_DIR=tmp),
    ):
        home = Path(tmp)
        (home / "models").mkdir()
        for name in (*MODELS.values(), "gliner-backbone"):
            (home / "models" / name).symlink_to(
                (previous.WEIGHTS.parent / name).resolve(strict=True)
            )
        if sys.argv[1:] == ["pin"]:
            save(PLAN, plan())
        else:
            require(sys.argv[1:] == ["run"], "pin | run")
            print(
                json.dumps(
                    asyncio.run(run(home)), allow_nan=False, indent=2, sort_keys=True
                )
            )
