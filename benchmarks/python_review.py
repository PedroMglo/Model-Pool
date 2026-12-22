"""Two whole local Python module trees. Token oracle after sealing predictions."""

import asyncio
import io
import json
import os
import shutil
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from math_titles import observe
from symbol_inventory import SITE, declarations, observed, source
from wheel_inventory import peak

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

BASE = HERE.parent / "artifacts/benchmarks/v1"
WORK = BASE / "codechecks"
PLAN = HERE / "python-review-plan.json"
REPORT = HERE / "results/python-review.json"
ORIGINS = {"h11": ("h11", "h11-0.16.0"), "pyyaml": ("yaml", "pyyaml-6.0.5")}
QUESTIONS = {
    "inventory": {
        "pt": "Lista as classes e funções deste módulo Python.",
        "en": "List the classes and functions in this Python module.",
    },
    "diagnostics": {
        "pt": "Lista as classes e funções deste módulo Python e apresenta os diagnósticos.",
        "en": "List the classes and functions in this Python module and report lint diagnostics.",
    },
}
POLICY = {
    "max_seconds": 20,
    "max_mib": 2048,
    "max_threads": 1,
    "max_steps": 2,
    "exclude": ["embed"],
}
LIMIT = 120
RUFF = BASE / "naturalview/full/bin/ruff"
WHEEL = BASE / "inspection/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"


def files(name):
    return sorted((SITE / ORIGINS[name][0]).rglob("*.py"), key=digest)


def pin():
    verify()
    network()
    require(
        Path(sys.prefix) == BASE / "inspection/full/env"
        and Path(shutil.which("ruff")) == RUFF
        and not (Path(sys.prefix) / "bin/ruff").exists()
        and Path(os.environ["MODEL_POOL_HOME"]) == WORK / "home"
        and not (WORK / "home/models").exists(),
        "Installation",
    )
    origins = {}
    seen = set()
    for name, (_, dist) in ORIGINS.items():
        paths = files(name)
        hashes = [digest(p) for p in paths]
        require(
            hashes
            and not seen.intersection(hashes)
            and len(set(hashes)) == len(hashes)
            and all(0 < len(source(p)) <= 100000 for p in paths),
            "Population",
        )
        seen.update(hashes)
        info = SITE / (dist + ".dist-info")
        origins[name] = {
            "distribution": dist,
            "modules": hashes,
            "metadata": digest(info / "METADATA"),
            "license": digest(next((info / "licenses").glob("LICENSE*"))),
        }
    return {
        "protocol": LOCK,
        "origins": origins,
        "engine": fingerprint(),
        "wheel": digest(WHEEL),
        "ruff": digest(RUFF),
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "helpers": {
            p: digest(HERE / p)
            for p in (
                "python_review.py",
                "symbol_inventory.py",
                "check.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "math_titles.py",
                "wheel_inventory.py",
                "disconnected_trial.py",
            )
        },
        "policy": POLICY,
        "case_seconds": LIMIT,
        "prompts": QUESTIONS,
        "design": "Entire h11 and yaml Python trees. SHA256 order within origin. PT and EN ask preview and execution, with and without a lint request. Alternate the order every module. Inspect code as data only. No imports of evaluated files by the analyzer. Offline with empty store. Reject unplanned steps, missing trace, private path, unexpected process or network event. No training or promotion.",
        "scoring": "After sealing all predictions, compare inventories with lexical declarations including line, kind and repetitions. For diagnostics also require the same ordered Ruff codes, messages and locations as direct isolated replay on stdin. Ruff parity does not verify diagnostic correctness. The questions have distinct goals and are not interchangeable controls. An incomplete report is not an accepted inventory.",
    }


def save(path, data):
    with path.open("x") as f:
        print(json.dumps(data, indent=2), file=f)


def findings(rows):
    return [
        [d.get("code"), d["message"], d["location"], d["end_location"]] for d in rows
    ]


async def ask(client, path, job, language):
    query = {
        "instruction": QUESTIONS[job][language],
        "inputs": {"code": source(path), "code_language": "python"},
        "policy": POLICY,
    }
    steps = ["inspect_python"] + (["inspect_code"] if job == "diagnostics" else [])
    pre = await client.tool("ask", preview=True, **query)
    graph = pre["plan"]["graph"]
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps"]
        and [n["capability"] for n in graph] == steps
        and pre["plan"]["cost_review"]["required_steps"] == len(steps),
        "Plan",
    )
    tick = time.monotonic()
    out = await client.tool("ask", **query)
    elapsed = time.monotonic() - tick
    ex = out["execution"]
    result = out.get("result") or {}
    memory = max(peak(client), ex.get("peak_tree_rss_kib") or 0)
    require(
        ex["steps"] == steps
        and ex["steps_used"] == len(steps)
        and ex["models_loaded"] == ex["generative_calls"] == 0
        and 0 < elapsed <= POLICY["max_seconds"]
        and 0 < memory <= POLICY["max_mib"] * 1024,
        "Resource limits",
    )
    require(
        result
        and out["status"] in ("ok", "partial")
        and [e["capability"] for e in out["evidence"]] == steps
        and out["result_evidence"]["code"] == [e["id"] for e in out["evidence"]],
        "Trace",
    )
    diag = result.get("ruff_diagnostics", [])
    require(
        all(d["filename"] == "input.py" for d in diag)
        and ("ruff_diagnostics" in result) == (job == "diagnostics"),
        "Diagnostics",
    )
    return {
        "job": job,
        "language": language,
        "seconds": elapsed,
        "peak_kib": memory,
        "steps": steps,
        "accepted": out["status"] == "ok"
        and result.get("syntax_valid") is True
        and not result.get("truncated")
        and (job == "inventory" or result.get("ruff_status") == "complete"),
        "inventory": observed(result),
        "findings": findings(diag),
    }


async def run():
    spec = pin()
    events = WORK / "python.events"
    require(
        spec == json.loads(PLAN.read_bytes()) and not events.exists(),
        "Plan drift or prior run",
    )
    predictions = {}
    with observe(events):
        async with connect(
            {}, [str(HERE.parent), str(Path.home()), "private_python_marker"]
        ) as client:
            for name in ORIGINS:
                predictions[name] = {}
                for i, path in enumerate(files(name)):
                    order = [(job, lang) for job in QUESTIONS for lang in ("pt", "en")]
                    if i % 2:
                        order.reverse()
                    start = time.monotonic()
                    async with asyncio.timeout(LIMIT):
                        rows = [await ask(client, path, *pair) for pair in order]
                    item = WORK / (digest(path) + ".json")
                    save(item, {"case_seconds": time.monotonic() - start, "rows": rows})
                    predictions[name][digest(path)] = digest(item)
                print(name, len(predictions[name]), flush=True)
    require(spec == pin(), "Drift")
    save(
        WORK / "python-commit.json",
        {"plan": digest(PLAN), "predictions": predictions, "events": digest(events)},
    )


def score():
    data = pin()
    commit = WORK / "python-commit.json"
    frozen = json.loads(commit.read_bytes())
    events = WORK / "python.events"
    require(
        data == json.loads(PLAN.read_bytes())
        and frozen["plan"] == digest(PLAN)
        and frozen["events"] == digest(events),
        "Trial drift",
    )
    counts = Counter(events.read_text().splitlines())
    n = sum(len(x["modules"]) for x in data["origins"].values())
    require(
        counts["worker"] == 6 * n
        and counts["server"] == 1
        and not counts.keys() - {"server", "started", "worker", "other"},
        "Events",
    )
    groups = {}
    for name in ORIGINS:
        cases = []
        for path in files(name):
            item = WORK / (digest(path) + ".json")
            require(
                frozen["predictions"][name][digest(path)] == digest(item),
                "Prediction drift",
            )
            case = json.loads(item.read_bytes())
            text = source(path)
            expected = sorted(
                [list(x) for x in declarations(io.StringIO(text)).elements()]
            )
            cmd = [
                RUFF,
                "check",
                "--isolated",
                "--no-cache",
                "--output-format",
                "json",
                "--stdin-filename",
                "input.py",
                "-",
            ]
            direct = subprocess.run(
                cmd, input=text, capture_output=True, encoding="utf-8", timeout=10
            )
            require(direct.returncode in (0, 1), "Ruff replay")
            original = findings(json.loads(direct.stdout))
            for row in case["rows"]:
                inventory = row.pop("inventory")
                diagnostics = row.pop("findings")
                row["inventory_match"] = inventory == expected
                row["diagnostics_match"] = diagnostics == (
                    original if row["job"] == "diagnostics" else []
                )
            cases.append(
                {
                    "module": digest(path),
                    "symbols": len(expected),
                    "findings": len(original),
                    **case,
                }
            )
        groups[name] = cases
    return {
        "plan": digest(PLAN),
        "commit": digest(commit),
        "events": counts,
        "groups": groups,
        "promotion": False,
    }


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "pin":
        save(PLAN, pin())
    elif action == "run":
        asyncio.run(run())
    elif action == "score":
        save(REPORT, score())
    else:
        raise SystemExit(2)
