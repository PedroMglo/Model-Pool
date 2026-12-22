"""Audit refusal accounting through real CLI and stdio requests to installed wheels."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install
from disconnected_trial import network
from provider_dependencies import DEP, MODEL, REQUEST, live

DENIALS = {
    "model_unavailable": {},
    "model_excluded": {"exclude_models": [DEP]},
    "quality_threshold": {"minimum_quality": "qualified"},
    "resource_budget": {"max_mib": 1024},
}


def audit(out, code):
    execution = out["execution"]
    require(
        out["status"] == "error"
        and out["error"]["code"] == code
        and not out.get("result")
        and not execution["steps"]
        and not execution["generative_calls"]
        and execution["steps_used"] == 1,
        "Refusal",
    )
    return {
        "loads": execution["models_loaded"],
        "steps": execution["steps_used"],
        "error": code,
    }


async def run():
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(
            os.environ, MODEL_POOL_HOME=home, MODEL_POOL_CONSUMER="dependency-test"
        ),
    ):
        files = Path(home) / "models"
        files.mkdir()
        original = HERE.parent / "artifacts/store/models"
        (files / MODEL).symlink_to((original / MODEL).resolve(strict=True))
        results = {}
        async with server() as (client, protocol):
            for code, changes in DENIALS.items():
                if code == "model_excluded":
                    (files / DEP).symlink_to((original / DEP).resolve(strict=True))
                req = {**REQUEST, "policy": {**REQUEST["policy"], **changes}}
                pre = await call(client, "preview", {"request": req})
                require(
                    pre["status"] == "preview"
                    and pre["execution"]["steps_used"] == 0
                    and pre["planning"]["graph"][0]["unavailable"] == code,
                    "Preview",
                )
                out = await call(client, "analyze", {"request": req})
                cli = await asyncio.to_thread(
                    subprocess.run,
                    [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
                    text=True,
                    input=json.dumps(req),
                    capture_output=True,
                    timeout=30,
                    check=False,
                )
                require(
                    cli.returncode == 1
                    and not cli.stderr
                    and home not in (cli.stdout + json.dumps([out, pre])),
                    "CLI",
                )
                row = audit(out, code)
                require(row == audit(json.loads(cli.stdout), code), "CLI parity")
                results[code] = row
        return {"protocol": protocol, "parity": len(results), "cases": results}


def main(stage, wheel):
    require(stage in ("providerdeps", "admittrace"), "Build")
    verify()
    isolation = network()
    installation = HERE / f"results/offline-{stage}.json"
    expected = json.loads(installation.read_text())["installation"]["candidate"][
        "wheel"
    ]
    count = check_install(wheel, expected)
    denials = asyncio.run(run())
    repeat = asyncio.run(live())
    for k in DENIALS:
        cost = denials["cases"][k]["loads"]
        if stage == "admittrace" or k == "model_excluded":
            require(type(cost) is int and cost == 0, "Meter")
        else:
            require(cost is None, "Unknown")
    for case in ("absent", "excluded"):
        row = repeat["cases"][case]
        require(row["loads"] == denials["cases"][row["error"]]["loads"], "Repeat")
    require(repeat["cases"]["restored"]["loads"] == 1, "Recovery")
    return {
        "protocol": LOCK,
        "isolation": isolation,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "check.py",
                "disconnected_trial.py",
                "context_migration.py",
                "provider_dependencies.py",
            )
        },
        "installation": digest(installation),
        "wheel": expected,
        "files": count,
        "denials": denials,
        "repeat": repeat,
        "scope": "Actual dependency restoration and four pre-worker denials. One charged step per analyze attempt. The earlier build reported unknown loads for three denials. The client never equates missing data with zero. No model promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(main(sys.argv[1], Path(sys.argv[2])), indent=2, allow_nan=False))
