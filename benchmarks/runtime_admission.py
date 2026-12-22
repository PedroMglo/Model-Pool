"""Compare installed providers, selection and real stdio dispatch across CPU profiles."""

import asyncio
import base64
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, digest, require, verify
from delivery import payload, read, tree
from disconnected_trial import network
from isolation_probe import connect

import model_pool_mcp
from model_pool_mcp.families import FAMILY
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/runtimecheck"
MODELS = {
    "transcribe": "whisper-base",
    "ocr": "tesseract-fast",
    "analyze_document": "docling-heron",
    "extract_entities": "gliner-multi",
    "embed": "e5-small",
}


def cases():
    def file(name):
        p = ROOT / "fixtures" / name
        return {
            "file_type": p.suffix[1:],
            "file_b64": base64.b64encode(p.read_bytes()).decode(),
        }

    return {
        "transcribe": file("speech.wav"),
        "ocr": file("ocr.png"),
        "analyze_document": file("native.pdf"),
        "extract_entities": {
            "text": "Ana works at Acme in Lisbon.",
            "labels": ["person", "organization", "location"],
        },
        "embed": {"texts": ["The invoice is ready."], "embedding_role": "query"},
    }


def useful(cap, data):
    if cap == "transcribe":
        return "invoice" in " ".join(x["text"] for x in data["segments"]).lower()
    if cap == "extract_entities":
        return any(
            x["text"] == "Ana" and x["label"] == "person" for x in data["entities"]
        )
    if cap == "embed":
        return (
            len(data["vectors"]) == 1
            and len(data["vectors"][0]) == 384
            and any(data["vectors"][0])
        )
    if cap == "ocr":
        return len(data["pages"]) == 1 and "123.45" in data["pages"][0]["text"]
    return cap == "analyze_document" and "123.45" in data["markdown"]


async def run(phase):
    verify()
    net = network()
    build = "launchpolicy" if phase == "before" else "runtimecheck"
    wheel = ROOT.parent / f"rebuilt-{build}" / "model_pool_mcp-0.5.1-py3-none-any.whl"
    require(
        phase in ("before", "after", "full")
        and digest(wheel)
        == read(HERE / f"results/offline-{build}.json")["installation"]["candidate"][
            "wheel"
        ],
        "Package receipt",
    )
    require(
        tree(Path(model_pool_mcp.__file__).parent)
        == {
            k.removeprefix("model_pool_mcp/"): v
            for k, v in payload(wheel).items()
            if k.startswith("model_pool_mcp/")
        },
        "Engine differs from tested package",
    )
    samples = cases()
    rows = {}
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(
            os.environ,
            MODEL_POOL_HOME=home,
            XDG_RUNTIME_DIR=home,
            MODEL_POOL_CONSUMER="runtime-probe",
        ),
    ):
        (Path(home) / "models").symlink_to(
            (HERE.parent / "artifacts/store/models").resolve(strict=True)
        )
        engine = fingerprint()
        async with connect({}, [home]) as session:
            info = await session.tool("capabilities")
            models = {m["id"]: m for m in info["models"]}
            for name in {*MODELS.values(), "gliner-backbone", "docling-tableformer"}:
                require(
                    verify_artifacts(name)["status"] == "ok", "Local model verification"
                )
            for cap, model in MODELS.items():
                req = {
                    "capabilities": [cap],
                    "inputs": samples[cap],
                    "language": "en",
                    "policy": {"max_steps": 1, "max_seconds": 60, "max_threads": 1},
                }
                available = model in info["families"][FAMILY[cap]][cap]["ready"]
                plan = await session.tool("preview", request=req)
                node = plan["planning"]["graph"][0]
                picked = node.get("provider", {}).get("id")
                require(
                    models[model]["installed"]
                    and plan["status"] == "preview"
                    and not plan["execution"]["steps"],
                    cap + " inputs",
                )
                out = await session.tool("analyze", request=req)
                count = out["execution"]["models_loaded"]
                require(
                    out["execution"]["steps_used"] == 1
                    and out["execution"]["generative_calls"] == 0,
                    cap + " budget",
                )
                missing = models[model].get("missing_runtime", [])
                if phase == "full" or cap == "embed":
                    require(
                        available
                        and picked == model
                        and not missing
                        and out["status"] == "ok"
                        and out.get("result_evidence")
                        and count == 1
                        and useful(cap, out["result"]),
                        cap + " positive control",
                    )
                else:
                    require(
                        out["error"]["code"] == "dependency_missing"
                        and not out.get("result")
                        and not out.get("result_evidence")
                        and out["failure_trace"]["charged_steps"] == [cap],
                        cap + " refusal",
                    )
                    if phase == "before":
                        require(
                            available and picked == model and count is None,
                            cap + " previous behavior",
                        )
                    else:
                        # The generic inventory covers all document formats.
                        # PDF requests also need the PDFium binding in this profile.
                        expected = missing + (
                            ["pypdfium2"] if cap == "analyze_document" else []
                        )
                        require(
                            not available
                            and picked is None
                            and missing
                            and node["unavailable"] == "dependency_missing"
                            and node["comparison"]["rejected"][0]["missing"] == expected
                            and count == 0,
                            cap + " runtime admission",
                        )
                rows[cap] = {
                    "provider": model,
                    "revision": models[model]["revision"],
                    "ready": available,
                    "preview": picked or node["unavailable"],
                    "execution": out.get("error", {}).get("code", out["status"]),
                    "missing": missing,
                    "request_missing": node["comparison"]["rejected"][0]["missing"]
                    if missing
                    else [],
                    "loads": count,
                }
    require(network() == net, "Network changed")
    return {
        "phase": phase,
        "scope": "Local CPU stdio regression with synthetic files and existing weights. No quality promotion.",
        "adapter": digest(Path(__file__)),
        "protocol": LOCK,
        "wheel": digest(wheel),
        "engine": engine,
        "network": net,
        "inputs": seal(samples),
        "results": rows,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run(sys.argv[1])), indent=2, sort_keys=True))
