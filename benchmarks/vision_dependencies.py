"""Check routing before and after providing the optional Pillow wheel offline."""

import asyncio
import json
import sys
import time
from pathlib import Path
from zipfile import ZipFile

import image_index as source
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

ROOT = HERE.parent / "artifacts/benchmarks/v1/visiondeps"
PLAN = HERE / "vision-dependencies-plan.json"
PHASES = ("missing", "present")


def pin():
    verify()
    old = json.loads((HERE / "results/image-index.json").read_text())
    require(digest(source.WORK / "seal") == old["sealed"], "Original index")
    seal = json.loads((source.WORK / "seal").read_text())
    require(digest(source.WORK / "0.json") == seal["hashes"]["0"], "Control")
    for model, rev in old["receipt"]["models"].items():
        status = verify_artifacts(model)
        require(status["status"] == "ok" and status["revision"] == rev, "Weights")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "results/image-index.json",
                "image_index.py",
                "coco_inventory.py",
                "check.py",
                "olm_review.py",
                "disconnected_trial.py",
                "local-cpu312.txt",
            )
        },
        "network": network(),
        "image": source.population()[0][1],
        "models": old["receipt"]["models"],
        "policy": source.POLICY,
        "case_seconds": 240,
        "phases": PHASES,
        "prompts": source.PROMPTS,
        "scope": "Installation control, no qualification. First successful control image in the original COCO license 4 sample, index 0. No repeated refusals. Require preview, analyze, CLI and diagnostic PT/EN ask for both providers, before and after installing the pinned Pillow wheel. No extra inference on failure. Compare image embeddings and object labels to the historical signatures. Text query changes similarity only.",
    }


def check_negative(out, cap):
    ex = out["execution"]
    f = out["failure_trace"]
    require(
        out["status"] in ("error", "abstain")
        and out["error"]["code"] == f["code"] == "dependency_missing"
        and not any(out.get(k) for k in ("result", "evidence", "result_evidence"))
        and all(
            set(op) == {"capability", "error", "elapsed_ms"}
            and op["capability"] == cap
            and op["error"] == "dependency_missing"
            for op in out.get("operations", [])
        )
        and ex["models_loaded"] == ex["generative_calls"] == 0
        and ex["steps_used"] == 1
        and not ex.get("no_matches")
        and f["charged_steps"] == [cap]
        and f["worker_errors"] == [{"capability": cap, "code": "dependency_missing"}],
        "Expected runtime refusal",
    )


async def run(phase):
    config = json.loads(PLAN.read_text())
    require(json.loads(json.dumps(pin())) == config and phase in PHASES, "Plan drift")
    start = time.monotonic()
    prior = json.loads((source.WORK / "0.json").read_text())
    target = ROOT / f"{phase}.jpg"
    name, sha = source.population()[0]
    with (
        ZipFile(source.coco.checked(source.coco.IMAGES)) as archive,
        target.open("xb") as f,
    ):
        f.write(archive.read("val2017/" + name))
    require(digest(target) == sha, "Input drift")
    present = phase == "present"
    summary = {}
    async with server() as (client, _):
        available = await call(client, "capabilities", {})
        require(
            available["engine_dependencies"]["vision"] is present, "Wrong environment"
        )
        token = grant(target, ttl=config["case_seconds"])["file_ref"]
        try:
            for cap, model in source.MODELS.items():
                args = {"file_ref": token, "inputs": {}, "policy": source.POLICY}
                req = {"capabilities": [cap], **args}
                preview = await call(client, "preview", {"request": req})
                (node,) = preview["planning"]["graph"]
                require(
                    preview["status"] == "preview"
                    and preview["execution"]["steps_used"] == 0,
                    "Preview",
                )
                if present:
                    require(node["provider"]["id"] == model, "Selection")
                else:
                    require(
                        node.get("unavailable") == "dependency_missing"
                        and "provider" not in node,
                        "Availability",
                    )
                responses = [await call(client, "analyze", {"request": req}), cli(req)]
                for prompt in source.PROMPTS[cap]:
                    responses.append(
                        await call(
                            client,
                            "ask",
                            {
                                **args,
                                "instruction": prompt,
                                "presentation": "diagnostic",
                            },
                        )
                    )
                for out in responses:
                    wire = json.dumps(out)
                    require(token not in wire and str(ROOT) not in wire, "Grant leak")
                    if present:
                        require(
                            out["status"] == "ok"
                            and source.extract(out, cap, config)
                            == prior[cap]["observed"],
                            "Changed result",
                        )
                        require(
                            out["operations"][0]["provenance"]["packages"]["pillow"]
                            == "11.3.0",
                            "Pillow version",
                        )
                    else:
                        check_negative(out, cap)
                summary[cap] = {
                    "calls": len(responses),
                    "statuses": [r["status"] for r in responses],
                    "loads": sum(r["execution"]["models_loaded"] for r in responses),
                }
        finally:
            revoke(token)
    elapsed = time.monotonic() - start
    require(elapsed < config["case_seconds"], "Deadline")
    return {
        "plan": digest(PLAN),
        "engine": fingerprint(),
        "phase": phase,
        "seconds": elapsed,
        "methods": summary,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        with PLAN.open("x") as f:
            print(json.dumps(pin(), indent=2, sort_keys=True), file=f)
    elif len(sys.argv) == 2 and sys.argv[1] in PHASES:
        phase = sys.argv[1]
        with (ROOT / f"{phase}.json").open("x") as f:
            json.dump(asyncio.run(run(phase)), f)
    elif not sys.argv[1:]:
        data = [json.loads((ROOT / f"{k}.json").read_text()) for k in PHASES]
        require(
            data[0]["engine"] != data[1]["engine"]
            and all(
                r["plan"] == digest(PLAN) and r["phase"] == k
                for r, k in zip(data, PHASES, strict=True)
            ),
            "Conditions",
        )
        print(
            json.dumps(
                {"observations": data, "promotion": False}, indent=2, sort_keys=True
            )
        )
    else:
        raise SystemExit(2)
