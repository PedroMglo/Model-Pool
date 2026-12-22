"""Verify the frozen programme, optionally probe the project's actual stdio server."""

import argparse
import asyncio
import hashlib
import json
import os
import sys
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

LOCK = "55a4f72ced1fffc67cd7017a31a62ff429731f8ea7018b0a9d3ac7c3cde95db4"
HERE = Path(__file__).resolve().parent
VERSION = HERE / "v1"


def require(condition, message):
    if not condition:
        raise ValueError(message)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify(root=VERSION):
    seal = root / "SHA256SUMS"
    require(digest(seal) == LOCK, "Selo v1 alterado")
    for line in seal.read_text().splitlines():
        expected, name = line.split("  ")
        require(digest(root / name) == expected, f"Alteração em {name}")
    rows = {}
    for line in (root / "desafios.md").read_text().splitlines():
        if line.startswith("| ") and not line.startswith("| ID "):
            key, source, level, scope, task, ops, metric, control = (
                col.strip() for col in line.strip("|").split("|")
            )
            require(
                key not in rows
                and "https://" in source
                and all((level, scope, task, ops, metric, control)),
                key,
            )
            rows[key] = ops.split()
    expected = [
        f"{family}{i + 1:02}"
        for family, n in zip("QDMRCP", (7, 3, 5, 5, 4, 3))
        for i in range(n)
    ]
    require(list(rows) == expected, "Inventário v1 incompleto ou reordenado")
    return rows


@asynccontextmanager
async def server():
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    with (
        tempfile.TemporaryDirectory() as runtime,
        patch.dict(os.environ, XDG_RUNTIME_DIR=runtime),
    ):
        config = StdioServerParameters(
            command=sys.executable,
            args=["-m", "model_pool_mcp.server"],
            env=dict(os.environ),
        )
        async with stdio_client(config) as pipes, ClientSession(*pipes) as session:
            init = await session.initialize()
            require(init.capabilities.tools is not None, "Servidor sem ferramentas")
            yield session, init.protocolVersion


async def call(session, tool, args):
    response = await session.call_tool(tool, args)
    require(not response.isError and response.structuredContent, f"Falha de {tool}")
    return response.structuredContent


async def preflight(rows):
    from model_pool_mcp import __version__
    from model_pool_mcp.references import grant

    async with server() as (session, version):
        names = {t.name for t in (await session.list_tools()).tools}
        require(
            {"capabilities", "ask", "analyze", "preview"} <= names,
            "Ferramentas em falta",
        )
        info = await call(session, "capabilities", {})
        require(
            info["schema_version"] == info["policy_version"] == 1, "Versão incompatível"
        )
        contracts = info["contracts"]
        caps = sorted(
            {c for k, ops in rows.items() if not k.startswith("P") for c in ops}
        )
        require(set(caps) <= contracts.keys(), "Operação em falta")
        refs = []
        for name in ("a.csv", "b.csv"):
            path = Path(os.environ["XDG_RUNTIME_DIR"]) / name
            path.write_text("item,valor\na,1\nb,2\n")
            refs.append(grant(path)["file_ref"])
        sample = {
            "text": "Porto",
            "texts": ["Porto", "Braga"],
            "labels": ["local", "pessoa"],
            "embedding_role": "passage",
            "claim": "Porto",
            "evidence": "Porto",
            "query": "Porto",
            "passages": ["Porto", "Braga"],
            "code": "x = 1",
            "file_b64": "AAAA",
            "matrix": [[1, 2], [2, 3], [3, 4], [4, 5], [5, 6]],
            "values": [1, 2, 3, 4, 5],
            "weights": [1, 1, 1, 1, 1],
            "capacity": 3,
        }
        for cap in caps:
            spec = contracts[cap]
            sample["file_type"] = next(iter(spec["formats"]), None)
            req = {
                "schema_version": 1,
                "capabilities": [cap],
                "inputs": {k: sample[k] for k in spec["inputs"] if k in sample},
            }
            if cap == "rows":
                req["file_ref"] = refs[0]
            if cap == "align":
                req["file_refs"] = refs
            data = await call(session, "preview", {"request": req})
            require(data.get("status") == "preview", f"{cap}: {data.get('error')}")
            require(cap in {n["capability"] for n in data["planning"]["graph"]}, cap)
            execution = data["execution"]
            require(
                execution["steps"] == []
                and execution["generative_calls"] == execution["models_loaded"] == 0,
                cap,
            )
        valid = {"inputs": {"values": [1, 2, 3, 4, 5]}, "capabilities": ["stats"]}
        result = await call(session, "analyze", {"request": valid})
        require(
            result["status"] == "ok" and result["execution"]["steps"] == ["stats"],
            "stats",
        )
        invalid = await session.call_tool(
            "analyze", {"request": {**valid, "schema_version": 999}}
        )
        require(invalid.isError, "Aceitou esquema inválido")
        return {
            "lock": LOCK,
            "engine": __version__,
            "protocol": version,
            "contracts": len(contracts),
            "preview_only": caps,
            "P01_local": ["initialize", "list_tools", "valid", "invalid"],
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stdio", action="store_true")
    args = parser.parse_args()
    rows = verify()
    print(
        json.dumps(
            asyncio.run(preflight(rows))
            if args.stdio
            else {"lock": LOCK, "challenges": len(rows)},
            indent=2,
        )
    )
