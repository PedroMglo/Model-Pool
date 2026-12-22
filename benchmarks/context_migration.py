"""Cross-version check of 35 legacy contracts from installed, byte-checked wheels."""

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network

import model_pool_mcp
from model_pool_mcp.references import grant, revoke

SAMPLE = {
    "text": "Porto and Braga",
    "texts": ["Porto", "Braga"],
    "labels": ["city", "person"],
    "embedding_role": "passage",
    "claim": "Porto",
    "evidence": "Porto",
    "query": "Porto",
    "passages": ["Porto", "Braga"],
    "code": "x = 1",
    "code_language": "python",
    "file_b64": "AAAA",
    "matrix": [[1, 2], [2, 3], [3, 4], [4, 5], [5, 6]],
    "values": [1, 2, 3, 4, 5],
    "weights": [1, 1, 1, 1, 1],
    "capacity": 3,
}
EXECUTE = ["count", "literal", "stats", "forecast", "optimize_selection"]
FIELDS = ["inputs", "output", "formats", "verification", "accepts_derived_text"]
PROMPTS = ["Conta as palavras", "Count the words"]


def seal(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()


def check_install(wheel, expected):
    require(digest(wheel) == expected, "Unexpected wheel")
    package = Path(model_pool_mcp.__file__).parent
    with ZipFile(wheel) as archive:
        files = {
            name.split("/", 1)[1]
            for name in archive.namelist()
            if name.startswith("model_pool_mcp/") and name.endswith((".py", ".json"))
        }
        require(
            files == {p.name for p in package.iterdir() if p.suffix in (".py", ".json")}
            and all(
                (package / name).read_bytes() == archive.read("model_pool_mcp/" + name)
                for name in files
            ),
            "Mixed versions",
        )
    return len(files)


def cli(method, req, prompt=None):
    cmd = [sys.executable, "-m", "model_pool_mcp.cli", method]
    if prompt:
        cmd.extend([prompt, "--inputs", "--json"])
    p = subprocess.run(
        cmd,
        input=json.dumps(req),
        text=True,
        capture_output=True,
        timeout=60,
        check=False,
    )
    if p.returncode:
        require(
            method == "preview"
            and p.returncode == 1
            and not p.stdout
            and json.loads(p.stderr)["error"] == "invalid_request",
            "Unexpected CLI exit",
        )
        return {"status": "rejected"}
    return json.loads(p.stdout)


def plan(out, cap):
    require(
        out["status"] == "preview"
        and out["execution"]["steps_used"] == 0
        and out["execution"]["models_loaded"]
        == out["execution"]["generative_calls"]
        == 0,
        "Preview " + cap,
    )
    graph = out["planning"]["graph"]
    if cap == "semantic":
        require(
            any(n["id"] == "semantic" and n["capability"] == "rerank" for n in graph),
            "Missing semantic ranking",
        )
    else:
        require(cap in {n["capability"] for n in graph}, "Missing " + cap)
    return [[n["capability"], n["condition"]] for n in graph]


def exact(out):
    require(
        out["status"] == "ok"
        and out["execution"]["models_loaded"]
        == out["execution"]["generative_calls"]
        == 0
        and out.get("result")
        and out.get("result_evidence"),
        "Legacy deterministic result",
    )
    return {"fingerprint": seal(out["result"]), "steps": out["execution"]["steps"]}


async def exercise(wheel, build):
    verify()
    trial = HERE / "results/offline-reading.json"
    expected = json.loads(trial.read_text())["installation"][build]["wheel"]
    count = check_install(wheel, expected)
    result = {
        "files": count,
        "wheel": expected,
        "contracts": {},
        "executed": {},
        "prompts": [],
    }
    async with server() as (client, protocol):
        details = await call(client, "capabilities", {})
        require(
            details["schema_version"] == details["policy_version"] == 1
            and len(details["contracts"]) == 35,
            "Shape",
        )
        result["protocol"] = protocol
        result["context"] = "context_size" in details["contracts"]["rerank"]
        specs = details["contracts"]
        result["family_count"] = sum(bool(v.get("family")) for v in specs.values())
        refs = []
        for i in range(2):
            f = Path(os.environ["XDG_RUNTIME_DIR"]) / f"items{i}.csv"
            f.write_text("item,valor\na,1\nb,2\n")
            refs.append(grant(f, ttl=600)["file_ref"])
        for cap, spec in sorted(specs.items()):
            fields = {k: spec[k] for k in FIELDS}
            sample = {**SAMPLE, "file_type": next(iter(spec["formats"]), None)}
            req = {
                "schema_version": 1,
                "capabilities": [cap],
                "inputs": {k: sample[k] for k in spec["inputs"] if k in sample},
            }
            if cap == "rows":
                req["file_ref"] = refs[0]
            if cap == "align":
                req["file_refs"] = refs
            mcp_plan = plan(await call(client, "preview", {"request": req}), cap)
            require(mcp_plan == plan(cli("preview", req), cap), "CLI plan " + cap)
            result["contracts"][cap] = {
                "contract": seal(fields),
                "plan": mcp_plan,
                "input": seal(req["inputs"]),
            }
            if cap in EXECUTE:
                if cap == "optimize_selection":
                    req["policy"] = {"risk": "critical"}
                response = await call(client, "analyze", {"request": req})
                if cap == "optimize_selection":
                    require(
                        response["result"]["verification"]["verified"], "Verification"
                    )
                out = exact(response)
                require(out == exact(cli("analyze", req)), "CLI execution " + cap)
                result["executed"][cap] = out
        for prompt in PROMPTS:
            data = {"text": SAMPLE["text"]}
            out = exact(
                await call(
                    client,
                    "ask",
                    {
                        "instruction": prompt,
                        "inputs": data,
                        "presentation": "structured",
                    },
                )
            )
            require(out == exact(cli("ask", data, prompt)), "CLI ask")
            result["prompts"].append(out)
        req = {
            "capabilities": ["rerank"],
            "inputs": {
                "context_size": 2,
                "query": "Porto",
                "passages": ["Porto", "Braga"],
            },
        }
        new = await client.call_tool("preview", {"request": req})
        accepted = not new.isError and new.structuredContent.get("status") == "preview"
        require(
            accepted
            == result["context"]
            == (cli("preview", req)["status"] == "preview"),
            "New option detection",
        )
        result["new_option_accepted"] = accepted
        for ref in refs:
            revoke(ref)
        prior = await call(
            client,
            "analyze",
            {"request": {"capabilities": ["count"], "inputs": {}, "file_ref": refs[0]}},
        )
        require(
            prior["error"]["code"] == "invalid_reference" and not prior.get("result"),
            "Revocation",
        )
        result["revoked"] = True
    return result


def compare(before, after):
    a = before["contracts"]
    b = after["contracts"]
    require(
        set(a) == set(b) and not before["context"] and after["context"],
        "Contract surface",
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "isolation": network(),
        "installation": digest(HERE / "results/offline-reading.json"),
        "helpers": {k: digest(HERE / k) for k in ("check.py", "disconnected_trial.py")},
        "contract_differences": [k for k in a if a[k]["contract"] != b[k]["contract"]],
        "input_differences": [k for k in a if a[k]["input"] != b[k]["input"]],
        "graph_differences": [k for k in a if a[k]["plan"] != b[k]["plan"]],
        "execution_differences": [
            k for k in EXECUTE if before["executed"][k] != after["executed"][k]
        ],
        "ask_changed": before["prompts"] != after["prompts"],
        "baseline": before,
        "candidate": after,
        "scope": "Two Linux CPython 3.12 distributions in the same full environment. 35 previews per CLI and stdio, synthetic valid input shapes. Discovery compared on required fields, advertised formats, output keys, verification and derived text. Family coverage recorded separately. Compare graph capability and condition in order. Five deterministic executions, PT and EN ask, revoked reference and one new option. No inference or external conformance claim.",
    }


if __name__ == "__main__":
    network()
    action = sys.argv[1]
    if action == "compare":
        print(
            json.dumps(
                compare(*(json.loads(Path(p).read_text()) for p in sys.argv[2:])),
                indent=2,
            )
        )
    else:
        require(action in ("candidate", "baseline"), "Unknown build")
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            print(
                json.dumps(asyncio.run(exercise(Path(sys.argv[2]), action)), indent=2)
            )
