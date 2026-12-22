"""Evaluate the inventory of Python definitions in entire installed packages."""

import asyncio
import json
import os
import sys
import time
import tokenize
from collections import Counter
from pathlib import Path
from statistics import median

from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

SITE = HERE.parent / ".venv/lib/python3.12/site-packages"
PLAN = HERE / "symbols-plan.json"
BASE = HERE.parent / "artifacts/benchmarks/v1/symbols"
RECOVERY = HERE / "symbols-recovery.json"
PACKAGES = {
    "jinja2": ("3.1.6", "BSD-3-Clause"),
    "packaging": ("26.4", "Apache-2.0 OR BSD-2-Clause"),
}
CAPS = ["inspect_python", "inspect_code"]
PROMPTS = {
    "pt": "Lista as classes e funções deste módulo Python",
    "en": "List the classes and functions in this Python module",
}
POLICY = {"max_seconds": 20, "max_mib": 2048, "max_threads": 1, "max_steps": 2}


def paths(name):
    return sorted(
        (SITE / name).rglob("*.py"), key=lambda p: seal(p.relative_to(SITE).as_posix())
    )


def source(path):
    with tokenize.open(path) as stream:
        return stream.read()


def receipt():
    verify()
    packages = {}
    seen = set()
    for name, (version, license_id) in PACKAGES.items():
        dist = SITE / f"{name}-{version}.dist-info"
        files = paths(name)
        hashes = [digest(p) for p in files]
        require(files and not seen.intersection(hashes), "Shared modules")
        require(all(0 < len(source(p)) <= 100000 for p in files), "Eligibility")
        seen.update(hashes)
        packages[name] = {
            "version": version,
            "license": license_id,
            "licenses": {
                p.name: digest(p) for p in sorted((dist / "licenses").iterdir())
            },
            "metadata": digest(dist / "METADATA"),
            "modules": hashes,
        }
    return {
        "lock": LOCK,
        "engine": fingerprint(),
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
        "packages": packages,
        "ruff": digest(SITE.parents[2] / "bin/ruff"),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "symbol_inventory.py",
                "archive/symbol_inventory_initial.py.txt",
                "archive/symbols-initial.json",
                "symbols-recovery.json",
                "check.py",
                "olm_review.py",
                "disconnected_trial.py",
            )
        },
        "prompts": PROMPTS,
        "caps": CAPS,
        "policy": POLICY,
        "case_seconds": 180,
        "protocol": "One entire distribution per group. No tuning. SHA256 order by relative path. Alternate analyzers. Preview both, ask both languages and CLI for both analyzers on every module. No code execution requested.",
        "score": "Multiset of (def or class, name, line) by Python lexical tokens after sealing. Count nested, async and repeated declarations. A truncated or invalid inventory is not accepted. Compare raw omissions separately. No judgement of imports or syntax errors.",
    }


def declarations(stream):
    it = tokenize.generate_tokens(stream.readline)
    result = []
    for token in it:
        if token.type == tokenize.NAME and token.string in ("def", "class"):
            name = next(it)
            require(name.type == tokenize.NAME, "Expected declaration name")
            result.append((token.string, name.string, token.start[0]))
    return Counter(result)


def observed(result):
    kinds = {
        "ClassDef": "class",
        "FunctionDef": "def",
        "AsyncFunctionDef": "def",
        "function_definition": "def",
        "class_definition": "class",
    }
    return sorted(
        [kinds[x["kind"]], x["name"], x["line"]]
        for x in result["symbols"]
        if x["kind"] != "pair"
    )


async def measure(client, cap, common, prompt=None):
    if prompt:
        tool = "ask"
        args = dict(common, instruction=prompt)
    else:
        tool = "analyze"
        req = dict(common, capabilities=[cap])
        args = {"request": req}
        preview = await call(client, "preview", args)
        require(
            preview["status"] == "preview" and not preview["execution"]["steps"], "Plan"
        )
    tick = time.monotonic()
    out = await call(client, tool, args)
    elapsed = time.monotonic() - tick
    ex = out["execution"]
    require(not ex["generative_calls"] and not ex["models_loaded"], "Unexpected model")
    ok = out["status"] == "ok"
    result = out.get("result") or {}
    if ok:
        require(result and out["result_evidence"] and ex["steps"] == [cap], "Trace")
    if not prompt:
        command = await asyncio.to_thread(cli, req)
        parity = command["status"] == out["status"] and command.get(
            "result"
        ) == out.get("result")
    else:
        parity = None
    return {
        "status": out["status"],
        "selected": ex["steps"] == [cap],
        "trace": bool(out.get("result_evidence")),
        "seconds": elapsed,
        "peak": ex["peak_tree_rss_kib"],
        "truncated": bool(result.get("truncated")),
        "valid": ok
        and result.get("syntax_valid", True)
        and not result.get("has_error"),
        "symbols": observed(result) if ok else [],
        "cli_equal": parity,
    }


async def run():
    require(receipt() == json.loads(PLAN.read_text()), "Plan")
    home = Path(os.environ["MODEL_POOL_HOME"])
    require(
        home.resolve() == BASE / "home" and not (home / "models").exists(), "Storage"
    )
    network()
    work = BASE / "predictions"
    recovery = json.loads(RECOVERY.read_text())
    hashes = recovery["hashes"]
    require({p.name: digest(p) for p in work.glob("*.json")} == hashes, "Recovery")
    async with server() as (client, version):
        require(
            set(CAPS) <= (await call(client, "capabilities", {}))["contracts"].keys(),
            "Discovery",
        )
        for name in PACKAGES:
            for i, path in enumerate(paths(name)):
                key = f"{name}-{i}.json"
                if key == recovery["failed"] or key in hashes:
                    continue
                start = time.monotonic()
                common = {
                    "inputs": {"code": source(path), "code_language": "python"},
                    "policy": POLICY,
                }
                arms = {}
                for cap in CAPS if i % 2 == 0 else CAPS[::-1]:
                    arms[cap] = await measure(client, cap, common)
                for lang, prompt in PROMPTS.items():
                    arms[lang] = await measure(client, CAPS[0], common, prompt)
                record = {
                    "seconds": time.monotonic() - start,
                    "hash": digest(path),
                    "arms": arms,
                }
                out = work / f"{name}-{i}.json"
                out.write_text(json.dumps(record))
                hashes[out.name] = digest(out)
    require(not any((home / "models").glob("**/*")), "Unexpected model files")
    network()
    require(receipt() == json.loads(PLAN.read_text()), "Inputs changed")
    (BASE / "seal").write_text(
        json.dumps({"hashes": hashes, "protocol": version, "plan": digest(PLAN)})
    )


def score():
    data = json.loads((BASE / "seal").read_text())
    plan = json.loads(PLAN.read_text())
    require(receipt() == plan and data["plan"] == digest(PLAN), "Plan")
    work = BASE / "predictions"
    expected = {
        f"{name}-{i}.json" for name in PACKAGES for i in range(len(paths(name)))
    }
    recovery = json.loads(RECOVERY.read_text())
    expected.remove(recovery["failed"])
    require(recovery["hashes"].items() <= data["hashes"].items(), "Previous output")
    require(
        expected == data["hashes"].keys()
        and all(digest(work / k) == v for k, v in data["hashes"].items()),
        "Seal",
    )
    results = {}
    for name in PACKAGES:
        rows, truth = [], []
        for i, path in enumerate(paths(name)):
            if f"{name}-{i}.json" == recovery["failed"]:
                continue
            row = json.loads((work / f"{name}-{i}.json").read_text())
            require(row["hash"] == digest(path), "Module")
            rows.append(row)
            with tokenize.open(path) as stream:
                truth.append(declarations(stream))
        group = {
            "interrupted": len(paths(name)) - len(rows),
            "max_case": max(r["seconds"] for r in rows),
            "definitions": sum(x.total() for x in truth),
        }
        arms = {}
        for arm in [*CAPS, *PROMPTS]:
            stats = Counter()
            costs = []
            for row, ref in zip(rows, truth, strict=True):
                item = row["arms"][arm]
                prediction = Counter(map(tuple, item["symbols"]))
                accept = item["valid"] and not item["truncated"]
                stats["selected"] += item["selected"]
                stats["traced"] += item["trace"]
                stats["cli_mismatch"] += item["cli_equal"] is False
                stats["differs_from_ast"] += (
                    item["symbols"] != row["arms"][CAPS[0]]["symbols"]
                )
                stats["accepted"] += accept
                stats["correct"] += accept and prediction == ref
                stats["truncated"] += item["truncated"]
                stats["failures"] += item["status"] != "ok"
                stats["missing"] += (ref - prediction).total()
                stats["extra"] += (prediction - ref).total()
                stats["matched"] += (prediction & ref).total()
                stats["peak"] = max(stats["peak"], item["peak"])
                costs.append(item["seconds"])
            arms[arm] = {
                **stats,
                "cases": len(rows),
                "first": costs[0],
                "p50": median(costs),
                "p95": sorted(costs)[(95 * len(costs) - 1) // 100],
                "seconds": sum(costs),
                "max": max(costs),
            }
        results[name] = dict(group, arms=arms)
    return {
        "receipt": plan,
        "seal": digest(BASE / "seal"),
        "protocol": data["protocol"],
        "results": results,
        "scope": "Offline supplement, one consumer. Empty model store. No independent audit of cross-consumer leaks. Natural-language requests use automatic routing. Acceptance of complete inventories only is the consumer's rule.",
    }


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        print(json.dumps(receipt(), indent=2))
    elif sys.argv[1] == "run":
        asyncio.run(run())
    elif sys.argv[1] == "score":
        print(json.dumps(score(), indent=2, allow_nan=False))
