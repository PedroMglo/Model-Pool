"""Compare partial planning and execution failures through installed CLI and MCP."""

import asyncio
import fcntl
import json
import subprocess
import sys

from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install
from disconnected_trial import network

from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1"
PLAN = HERE / "trace-audit-plan.json"
TAGS = ("rateproof", "traceaudit")
PROMPTS = {
    "classify": (
        "Count words and classify the text",
        "Conta as palavras e classifica o texto",
    ),
    "entities": (
        "Count words and extract entities",
        "Conta as palavras e extrai entidades",
    ),
    "semantic": (
        "Count words and do a semantic search",
        "Conta as palavras e faz pesquisa semântica",
    ),
    "verify": (
        "Verify the claim and count words",
        "Conta as palavras e verifica a afirmação",
    ),
    "literal": ("Find literal and count words", "Conta as palavras e pesquisa literal"),
    "ambiguous": ("Hello", "ajuda"),
}


def wheel(tag):
    return ROOT / tag / "1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"


def cases():
    codes = {
        "classify": "labels",
        "entities": "labels",
        "semantic": "query",
        "verify": "evidence",
        "literal": "query",
        "provider": "model_unavailable",
        "strict": "labels",
        "ambiguous": "ambiguous_request",
        "budget": "step_budget",
    }
    for idx, lang in enumerate(("en", "pt")):
        for name, code in codes.items():
            text = ("silver sentinel", "sentinela prata")[idx]
            data = {"text": text}
            if name == "provider":
                data["labels"] = ["A", "B"]
            prompt = PROMPTS.get(name, PROMPTS["classify"])[idx]
            req = {"prompt": prompt, "inputs": data, "allow_partial": name != "strict"}
            if name == "budget":
                req = {
                    "capabilities": ["count", "fields"],
                    "language": lang,
                    "inputs": data,
                    "allow_partial": True,
                    "policy": {"max_steps": 1},
                }
            yield f"{lang}-{name}-analyze", req, code
            if name in ("strict", "ambiguous", "budget"):
                continue
            yield (
                f"{lang}-{name}-ask",
                {"instruction": prompt, "inputs": data, "presentation": "structured"},
                code,
            )


def plan():
    verify()
    wheels = {tag: digest(wheel(tag)) for tag in TAGS}
    require(
        wheels["rateproof"]
        == json.loads((HERE / "results/source-rateproof.json").read_bytes())["wheel"],
        "Baseline",
    )
    return {
        "protocol": LOCK,
        "network": network(),
        "wheels": wheels,
        "files": {
            f: digest(HERE / f)
            for f in (
                "trace_trial.py",
                "check.py",
                "disconnected_trial.py",
                "context_migration.py",
                "../src/model_pool_mcp/daily.py",
                "../src/model_pool_mcp/graph.py",
                "../tests/test_trace_audit.py",
            )
        },
        "cases": list(map(list, cases())),
        "scope": "Diagnostic PT and EN fixtures. Empty store, identical budgets. Compare CLI and MCP for each wheel. Only failure phase and public trace code may change outside timing. No promotion.",
    }


def cli(method, req, status):
    cmd = [sys.executable, "-m", "model_pool_mcp.cli", method]
    body = req
    if method == "ask":
        cmd.extend([req["instruction"], "--inputs", "--json"])
        body = req["inputs"]
    p = subprocess.run(
        cmd,
        input=json.dumps(body),
        capture_output=True,
        check=False,
        text=True,
        timeout=30,
    )
    require(
        p.returncode == (2 if method == "ask" else int(status == "error")), "CLI status"
    )
    return json.loads(p.stdout)


def measure(tag, key, expected, response):
    _, name, method = key.split("-")
    trace = response["failure_trace"]
    execution = response["execution"]
    stopped = name in ("strict", "ambiguous")
    status = "error" if stopped else "partial"
    steps = [] if stopped else ["count"]
    if name == "provider":
        steps.append("classify")
    phase = "execution" if name in ("provider", "budget") else "planning"
    actual_phase = "execution" if tag == "rateproof" and not stopped else phase
    actual_code = (
        "ambiguous" if tag == "rateproof" and name == "ambiguous" else expected
    )
    issues = response["issues" if method == "ask" else "errors"]
    require(
        response["status"] == status
        and issues[0]["code"] == ("ambiguous" if name == "ambiguous" else expected),
        key,
    )
    require(
        trace["phase"] == actual_phase
        and trace["code"] == actual_code
        and trace["charged_steps"] == steps,
        key,
    )
    require(
        trace["worker_attempts"] == int(name == "provider")
        and trace["worker_errors"]
        == (
            [{"capability": "classify", "code": expected}] if name == "provider" else []
        ),
        key,
    )
    require(
        execution["models_loaded"] == execution["generative_calls"] == 0
        and execution["steps_used"] == len(steps),
        key,
    )
    if stopped:
        require(
            response["error"]["code"] == expected
            and not response.get("result")
            and not response.get("evidence"),
            key,
        )
    else:
        require(
            response["result"]["words"] == 2
            and set(response["result_evidence"]) == {"count"},
            key,
        )
    execution.pop("elapsed_ms")
    for op in response.get("operations", []):
        op.pop("elapsed_ms", None)
    trace.update(phase=phase, code=expected)
    return {"phase": actual_phase, "code": actual_code, "payload": seal(response)}


async def run(tag, frozen):
    files = check_install(wheel(tag), frozen["wheels"][tag])
    rows = {}
    async with server() as (session, version):
        for key, req, code in cases():
            method = key.split("-")[-1]
            response = await call(
                session, method, {"request": req} if method == "analyze" else req
            )
            local = cli(method, req, response["status"])
            rows[key] = measure(tag, key, code, response)
            require(rows[key] == measure(tag, key, code, local), key + " transport")
    return {
        "files": files,
        "protocol": version,
        "wheel": digest(wheel(tag)),
        "plan": digest(PLAN),
        "outcomes": rows,
    }


if __name__ == "__main__":
    action = sys.argv[1]
    with (ROOT / "trace-audit" / "trial.lock").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        frozen = plan()
        if action == "pin":
            with PLAN.open("x") as f:
                print(json.dumps(frozen, ensure_ascii=False, indent=2), file=f)
        elif action == "join":
            require(frozen == json.loads(PLAN.read_bytes()), "Frozen plan")
            folder = ROOT / "trace-audit"
            receipts = {
                tag: json.loads((folder / f"{tag}.json").read_bytes()) for tag in TAGS
            }
            records = {
                tag: receipt.pop("outcomes") for tag, receipt in receipts.items()
            }
            rows = {
                key: {tag: records[tag][key] for tag in TAGS} for key, _, _ in cases()
            }
            require(
                all(
                    pair["rateproof"]["payload"] == pair["traceaudit"]["payload"]
                    for pair in rows.values()
                ),
                "Non-diagnostic difference",
            )
            print(json.dumps({"receipts": receipts, "outcomes": rows}, indent=2))
        else:
            require(
                action in TAGS and frozen == json.loads(PLAN.read_bytes()),
                "Frozen plan",
            )
            print(json.dumps(asyncio.run(run(action, frozen)), indent=2))
