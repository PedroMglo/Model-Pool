"""Run inside an isolated venv, without PYTHONPATH. Read only the installed package."""

import argparse
import asyncio
import json
import subprocess
import sys
from pathlib import Path
from zipfile import ZipFile

from check import digest, preflight, require, verify

import model_pool_mcp
from model_pool_mcp.policy import fingerprint


def analyze(inputs):
    result = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps({"capabilities": ["forecast"], "inputs": inputs}),
        check=True,
        text=True,
        capture_output=True,
        timeout=30,
    )
    out = json.loads(result.stdout)
    require(
        out["status"] == "ok"
        and out["execution"]["models_loaded"] == 0
        and out["evidence"],
        "forecast",
    )
    return out["result"]["forecast"]


def probe(wheel, development):
    package = Path(model_pool_mcp.__file__).parent
    require(
        package.is_relative_to(Path(sys.prefix)) and sys.prefix != sys.base_prefix,
        "Wrong installation",
    )
    with ZipFile(wheel) as archive:
        files = {
            name.removeprefix("model_pool_mcp/")
            for name in archive.namelist()
            if name.startswith("model_pool_mcp/") and name.endswith((".py", ".json"))
        }
        require(
            files
            == {p.name for p in package.iterdir() if p.suffix in (".py", ".json")},
            "Package residue",
        )
        require(
            all(
                archive.read("model_pool_mcp/" + name) == (package / name).read_bytes()
                for name in files
            ),
            "Content",
        )
    require(("retrieval.py" in files) == development, "Unexpected build")
    protocol = asyncio.run(preflight(verify()))
    data = {"values": [1, 2, 3, 4, 5], "horizon": 2}
    require(analyze(data) == [6, 7], "Legacy CLI")
    if development:
        require(analyze(dict(data, forecast_mode="local")) == [5, 5], "New option")
    return {
        "wheel": digest(wheel),
        "probe": digest(Path(__file__)),
        "engine": fingerprint(),
        "files": len(files),
        "legacy_cli": True,
        "development": development,
        "stdio": protocol,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("wheel", type=Path)
    parser.add_argument("--development", action="store_true")
    args = parser.parse_args()
    print(json.dumps(probe(args.wheel, args.development), indent=2))
