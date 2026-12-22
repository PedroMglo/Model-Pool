"""Probe a freshly installed distribution from the isolated kit."""

import asyncio
import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

from check import preflight, require

import model_pool_mcp

KIT = Path(__file__).parent
manifest = json.loads((KIT / "manifest.json").read_bytes())
stage = sys.argv[1]
folder = Path(model_pool_mcp.__file__).parent
require(
    folder.is_relative_to(Path(sys.prefix)) and sys.prefix != sys.base_prefix,
    "Wrong package",
)
with ZipFile(KIT / stage / manifest["wheel"]) as wheel:
    installed = {
        str(f.relative_to(folder)): f
        for f in folder.rglob("*")
        if f.is_file() and "__pycache__" not in f.parts
    }
    expected = {
        f.split("/", 1)[1]
        for f in wheel.namelist()
        if f.startswith("model_pool_mcp/") and not f.endswith("/")
    }
    require(
        set(installed) == expected
        and all(
            f.read_bytes() == wheel.read("model_pool_mcp/" + name)
            for name, f in installed.items()
        ),
        "Installed content",
    )
protocol = asyncio.run(preflight({"catalogue": manifest["stdio"]["preview_only"]}))
require(protocol == manifest["stdio"], "MCP compatibility")


def cli(request):
    return json.loads(
        subprocess.check_output(
            [sys.prefix + "/bin/model-pool", "analyze"],
            text=True,
            input=json.dumps(request),
            timeout=45,
        )
    )


forecast = cli(
    {"capabilities": ["forecast"], "inputs": {"values": [1, 2, 3, 4, 5], "horizon": 2}}
)
require(
    forecast["status"] == "ok"
    and forecast["result"]["forecast"] == [6, 7]
    and forecast["execution"]["models_loaded"] == 0
    and forecast["evidence"],
    "Legacy CLI",
)
if stage == "candidate":
    response = cli(
        {
            "capabilities": ["solve_linear"],
            "inputs": {"matrix": [[1, 1], [1, -1], [2, 0]], "values": [10, 4, 13]},
            "policy": {"risk": "critical", "max_steps": 2},
        }
    )
    require(
        response["status"] == "ok"
        and response["result"]["verification"]["proof_multipliers"] == ["1", "1", "-1"]
        and response["execution"]["critical_checks"][0]["method"]
        == "rational_contradiction",
        "Candidate CLI",
    )
print(
    json.dumps(
        {
            "files": len(installed),
            "wheel": manifest["files"][stage + "/" + manifest["wheel"]],
            "protocol": protocol["protocol"],
            "previews": len(protocol["preview_only"]),
            "legacy_cli": True,
            "linear_check": stage == "candidate",
        }
    )
)
