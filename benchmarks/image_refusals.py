"""Audit only recorded empty responses. Never rerun interrupted measurements."""

import asyncio
import json
import sys
import time
from pathlib import Path
from zipfile import ZipFile

import image_index as base
import image_ties
import no_match_trial as trial
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

PLAN = HERE / "image-refusals-plan.json"
ROOT = HERE.parent / "artifacts/benchmarks/v1/matrixproof/empty-images"
CAP = trial.BOX
MODEL = trial.MODELS[CAP]


def population():
    cases = []
    missing = []
    for group in (base, image_ties):
        stamp = json.loads((group.WORK / "seal").read_text())
        report = json.loads((HERE / "results" / f"{group.WORK.name}.json").read_text())
        pin = report["receipt"]
        rows = group.population()
        require(
            stamp["plan"] == digest(group.PLAN)
            and report["sealed"] == digest(group.WORK / "seal")
            and digest(base.coco.INDEX) == pin["dataset"]
            and pin["partition"] == seal(rows)
            and pin["policy"] == base.POLICY
            and pin["license"] == 4
            and len(rows) == len(stamp["hashes"]) == 256,
            "Source changed",
        )
        for i, (name, sha) in enumerate(rows):
            path = group.WORK / f"{i}.json"
            require(digest(path) == stamp["hashes"][str(i)], "Record changed")
            row = json.loads(path.read_text())
            for key in base.MODELS:
                reason = row[key]["observed"].get("error")
                if reason == "adapter_interruption":
                    missing.append((group.WORK.name, i, key))
                elif reason:
                    require(reason == "empty_result" and key == CAP, "Other outcomes")
                    cases.append((name, sha, pin["models"][MODEL]))
    require(
        len(cases) == len({r[1] for r in cases}) == 3
        and sorted(missing) == [("image-index", 32, k) for k in sorted(base.MODELS)],
        "Population",
    )
    return cases


def receipt():
    verify()
    rows = population()
    weight = verify_artifacts(MODEL)
    require(
        weight["status"] == "ok" and all(v == weight["revision"] for _, _, v in rows),
        "Weights",
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": fingerprint(),
        "network": network(),
        "policy": base.POLICY,
        "case_seconds": 240,
        "prompts": base.PROMPTS[CAP],
        "version": weight["revision"],
        "population": seal(rows),
        "cases": len(rows),
        "interrupted_not_repeated": 2,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "results/image-index.json",
                "results/image-ties.json",
                "image_index.py",
                "image_ties.py",
                "no_match_trial.py",
                "isolation_probe.py",
                "coco_inventory.py",
                "check.py",
                "results/offline-matrixproof.json",
            )
        },
        "scope": "All recorded empty detections across both sealed COCO image studies. License 4 only. Never retry interrupted case 32 for either model. Test provider, one charged step, model load, memory and absence of results across analyze, PT and EN diagnostic ask and CLI. Diagnostic replication only. No ranking changes, annotations, promotion or retries.",
    }


async def run():
    pin = receipt()
    require(pin == json.loads(PLAN.read_text()), "Drift")
    ROOT.mkdir()
    markers = [str(HERE.parent), str(ROOT)]
    with ZipFile(base.coco.checked(base.coco.IMAGES)) as archive:
        async with connect({}, markers) as client:
            for i, (name, sha, revision) in enumerate(population()):
                t = time.monotonic()
                path = ROOT / f"case-{i}.jpg"
                with path.open("xb") as f:
                    f.write(archive.read("val2017/" + name))
                require(digest(path) == sha, "JPEG changed")
                token = grant(path, ttl=240)["file_ref"]
                markers.append(token)
                args = {"file_ref": token, "inputs": {}, "policy": base.POLICY}
                req = {**args, "capabilities": [CAP]}
                try:
                    preview = await client.tool("preview", request=req)
                    (node,) = preview["planning"]["graph"]
                    require(
                        preview["status"] == "preview"
                        and preview["execution"]["steps_used"] == 0
                        and node["provider"]["id"] == MODEL
                        and node["provider"]["revision"] == revision,
                        "Preview",
                    )
                    replies = [await client.tool("analyze", request=req)]
                    for prompt in pin["prompts"]:
                        replies.append(
                            await client.tool(
                                "ask",
                                instruction=prompt,
                                presentation="diagnostic",
                                **args,
                            )
                        )
                    replies.append(trial.cli(req))
                    for out in replies:
                        require(
                            trial.verify_out(out, CAP, revision) == []
                            and out["failure_trace"]["charged_steps"] == [CAP]
                            and not any(m in json.dumps(out) for m in markers)
                            and out["execution"]["peak_tree_rss_kib"]
                            <= 1024 * base.POLICY["max_mib"],
                            "Trace",
                        )
                finally:
                    revoke(token)
                denied = await client.tool("preview", request=req)
                require(
                    denied.get("error", {}).get("code") == "invalid_reference",
                    "Revocation",
                )
                elapsed = time.monotonic() - t
                require(elapsed < pin["case_seconds"], "Deadline")
                with (ROOT / f"{i}.json").open("x") as f:
                    json.dump(
                        {
                            "seconds": elapsed,
                            "responses": [
                                {
                                    "cost": out["execution"],
                                    "trace": out["failure_trace"],
                                }
                                for out in replies
                            ],
                        },
                        f,
                    )
    require(receipt() == pin, "Drift")


def report():
    pin = receipt()
    require(json.loads(PLAN.read_text()) == pin, "Changed plan")
    seals = {}
    peak = []
    for i, (_, sha, version) in enumerate(population()):
        path = ROOT / f"{i}.json"
        seals[path.name] = digest(path)
        case = json.loads(path.read_text())
        require(
            digest(ROOT / f"case-{i}.jpg") == sha
            and len(case["responses"]) == 4
            and 0 < case["seconds"] < 240,
            "Case",
        )
        for r in case["responses"]:
            trace = r["trace"]
            ex = r["cost"]
            (provider,) = ex["no_matches"]
            require(
                trace["charged_steps"] == [CAP]
                and trace["code"] == "empty_result"
                and trace["worker_attempts"] == 1
                and ex["models_loaded"] == ex["steps_used"] == 1
                and ex["generative_calls"] == 0
                and provider["model"] == MODEL
                and provider["revision"] == version
                and 0 < ex["peak_tree_rss_kib"] <= base.POLICY["max_mib"] * 1024,
                "Missing trace",
            )
            peak.append(ex["peak_tree_rss_kib"])
    return {
        "plan": digest(PLAN),
        "receipts": seals,
        "verified_refusals": len(peak),
        "peak_worker_tree_kib": max(peak),
        "promotion": False,
        "scope": pin["scope"],
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        with PLAN.open("x") as f:
            print(json.dumps(receipt(), indent=2, sort_keys=True), file=f)
    elif sys.argv[1:] == ["--run"]:
        asyncio.run(run())
    elif not sys.argv[1:]:
        print(json.dumps(report(), indent=2, sort_keys=True))
    else:
        raise SystemExit(2)
