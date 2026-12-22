"""Exercise the same embedding workload through both local providers and transports."""

import argparse
import asyncio
import json
import math
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from model_pool_mcp.catalog import root
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

PRIMARY = "e5-small"
SECONDARY = "paraphrase-minilm"
MODELS = (PRIMARY, SECONDARY)
INPUTS = {
    "texts": [
        "O elevador do terminal abre pela porta do lado norte.",
        "The terminal lift opens onto the north side.",
    ],
    "embedding_role": "passage",
}
CASES = (
    ("ordinary", MODELS, {}, PRIMARY),
    ("primary-unavailable", (SECONDARY,), {}, SECONDARY),
    ("primary-excluded", MODELS, {"exclude_models": [PRIMARY]}, SECONDARY),
    ("both-unavailable", (), {}, "model_unavailable"),
    ("budget-refusal", MODELS, {"max_mib": 256}, "resource_budget"),
)


def cli(request):
    run = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps(request),
        encoding="utf-8",
        capture_output=True,
        timeout=60,
    )
    report = json.loads(run.stdout)
    require(
        run.returncode == (0 if report["status"] == "ok" else 1),
        "CLI response/exit status disagreement",
    )
    return report


def checked(out, expected):
    execution = out["execution"]
    require(not execution["generative_calls"], "Unexpected generation")
    if expected not in MODELS:
        require(
            out["status"] != "ok"
            and out["error"]["code"] == expected
            and not out.get("result")
            and not execution["models_loaded"]
            and not execution["steps"]
            and execution["steps_used"] <= 1,
            "Unexpected refusal or resource use",
        )
        return {"error": expected}
    require(out["status"] == "ok", "Expected embedding")
    result = out["result"]
    vectors = result["vectors"]
    operations = out["operations"]
    require(
        execution["steps"] == ["embed"]
        and execution["models_loaded"] == 1
        and operations[0]["provenance"]["model"] == expected
        and out["result_evidence"]["embed"]
        and len(vectors) == len(INPUTS["texts"])
        and all(
            len(row) == 384 and math.isclose(math.hypot(*row), 1.0, abs_tol=1e-6)
            for row in vectors
        ),
        "Provider, representation or execution contract",
    )
    return {
        "provider": expected,
        "revision": operations[0]["provenance"]["revision"],
        "representation": result["representation_id"],
        "signature": seal(vectors),
    }


async def evaluate(secondary):
    verify()
    isolation = network()
    paths = {
        PRIMARY: (root() / "models" / PRIMARY).resolve(strict=True),
        SECONDARY: secondary.resolve(strict=True),
    }
    observations = []
    for case, installed, policy, expected in CASES:
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(
                os.environ, MODEL_POOL_HOME=home, MODEL_POOL_MINILM_RESEARCH="1"
            ),
        ):
            models = Path(home) / "models"
            models.mkdir()
            for model in installed:
                (models / model).symlink_to(paths[model])
                require(verify_artifacts(model)["status"] == "ok", "Model integrity")
            async with server() as (session, version):
                for lang in ("pt", "en"):
                    request = {
                        "capabilities": ["embed"],
                        "language": lang,
                        "inputs": INPUTS,
                        "policy": {
                            "max_steps": 1,
                            "max_seconds": 45,
                            "max_threads": 1,
                            **policy,
                        },
                    }
                    plan = await call(session, "preview", {"request": request})
                    require(
                        not plan["execution"]["steps"], "Preview executed inference"
                    )
                    if expected not in MODELS:
                        require(
                            plan["planning"]["graph"][0].get("unavailable") == expected,
                            "Preview refusal",
                        )
                    first = await call(session, "analyze", {"request": request})
                    second = await asyncio.to_thread(cli, request)
                    target = checked(first, expected)
                    require(checked(second, expected) == target, "CLI/MCP parity")
                    observations.append(
                        {
                            "case": case,
                            "language": lang,
                            "plan_status": plan["status"],
                            **target,
                        }
                    )
    normal = {r["representation"] for r in observations if r.get("provider") == PRIMARY}
    recovered = {
        r["representation"] for r in observations if r.get("provider") == SECONDARY
    }
    require(
        len(normal) == len(recovered) == 1 and not normal & recovered,
        "Interchangeable representation",
    )
    require(network() == isolation, "Network changed")
    return {
        "adapter": digest(Path(__file__)),
        "helpers": {"check.py": digest(HERE / "check.py")},
        "protocol": LOCK,
        "mcp_transport_version": version,
        "isolation": isolation,
        "observations": observations,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--research-model", required=True, type=Path)
    args = parser.parse_args()
    print(
        json.dumps(
            asyncio.run(evaluate(args.research_model)), indent=2, allow_nan=False
        )
    )
