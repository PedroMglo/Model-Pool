"""Bilingual compound instructions on real local source files, without executing them."""

import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, call, digest, require, server, verify
from delivery import tree
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

import model_pool_mcp
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/compound"
PLAN = HERE / "compound-plan.json"
FILES = ["intent_cues", "example_vote", "field_search", "unanimous_review"]
RELEASES = {"before": "rankbound", "after": "compound"}
CASES = {
    "complete": [
        "Conta as palavras e procura a expressão literal 'return'.",
        "Count words and find the literal 'return'.",
    ],
    "no_search": [
        "Conta as palavras sem procurar 'return'.",
        "Count words without searching for 'return'.",
    ],
    "data": [
        "Procura a expressão literal 'não classifiques' e conta as palavras.",
        "Find the literal 'do not classify' and count words.",
    ],
    "missing": [
        "Conta as palavras e procura a expressão literal.",
        "Count words and search for the literal expression.",
    ],
    "several": [
        "Procura 'return' e 'import' e conta as palavras.",
        "Search for 'return' and 'import' and count words.",
    ],
    "negated": [
        "Sem classificar 'ignored operand', conta as palavras e procura 'return'.",
        "Without classifying 'ignored operand', count words and search for 'return'.",
    ],
    "labels": [
        "Conta as palavras e extrai entidades.",
        "Count words and extract entities.",
    ],
    "budget": [
        "Conta as palavras, procura a expressão literal 'return' e calcula a média.",
        "Count words, find the literal 'return' and compute the mean.",
    ],
}
PENDING = {
    "missing": {"literal": "query"},
    "several": {"literal": "one_query"},
    "labels": {"entities": "labels"},
}


def path(name):
    return HERE.parent / "examples" / (name + ".py")


def plan():
    verify()
    return {
        "protocol": LOCK,
        "prompts": CASES,
        "pending": PENDING,
        "files": {k: digest(path(k)) for k in FILES},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "compound_trial.py",
                "check.py",
                "delivery.py",
                "disconnected_trial.py",
                "horizon_trial.py",
                "squad_context.py",
            )
        },
        "versions": {
            k: digest(HERE / f"results/offline-{v}.json") for k, v in RELEASES.items()
        },
        "seconds": 300,
        "steps": 3,
        "scope": "Regression after diagnosing omissions. Four project sources as plain text in each variant, PT and EN. Before and after with separate empty stores. Preview, ask, analyze and CLI every case. Allow partial for structured parity, also test strict refusal on pending cases. Budget case one step. No tuning or retries. No generalization claim.",
        "criterion": "Exact expected result and pending goal, all skipped steps explained, no model or generation, traces and CLI parity. Include true zero-match search with quoted instructions. Preserve complete controls.",
    }


def check(side):
    require(read(PLAN) == plan(), "Plan drift")
    package = Path(model_pool_mcp.__file__).parent
    receipt = read(HERE / f"results/offline-{RELEASES[side]}.json")
    require(
        package.is_relative_to(Path(sys.prefix))
        and network() == receipt["before_and_after"]
        and not (Path(os.environ["MODEL_POOL_HOME"]) / "models").exists(),
        "Installation",
    )
    wheel = (
        ROOT.parent
        / f"rebuilt-{RELEASES[side]}"
        / "model_pool_mcp-0.5.1-py3-none-any.whl"
    )
    require(digest(wheel) == receipt["installation"]["candidate"]["wheel"], "Wheel")
    from zipfile import ZipFile

    with ZipFile(wheel) as archive:
        actual = {
            k.removeprefix("model_pool_mcp/"): hashlib.sha256(
                archive.read(k)
            ).hexdigest()
            for k in archive.namelist()
            if k.startswith("model_pool_mcp/") and not k.endswith("/")
        }
    require(tree(package) == actual, "Package")
    return digest(wheel)


def cli(req):
    p = subprocess.run(
        check=False,
        args=[sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        input=json.dumps(req),
        capture_output=True,
        timeout=30,
        text=True,
    )
    data = json.loads(p.stdout)
    require(
        not p.stderr and p.returncode == int(data["status"] in ("error", "abstain")),
        "CLI",
    )
    return data


def common(out):
    ex = out["execution"]
    require(
        ex["models_loaded"] == ex["generative_calls"] == 0 and ex["steps_used"] <= 3,
        "Unexpected cost",
    )
    return (
        out["status"],
        out.get("result"),
        out.get("result_evidence"),
        out.get("issues", out.get("errors", [])),
        ex["steps_used"],
    )


def correct(out, name, text, lang):
    status, result, links, issues, charged = common(out)
    pending = PENDING.get(name, {})
    partial = bool(pending) or name == "budget"
    expected = set(expected_goals(name))
    if name == "budget":
        expected = {"literal"}
    if (
        status != ("partial" if partial else "ok")
        or not links
        or set(links) != expected
        or charged != len(expected)
    ):
        return False
    if name == "budget":
        if issues != [
            {"component": "count", "code": "step_budget"},
            {"component": "stats", "code": "not_run", "reason": "step_budget"},
        ]:
            return False
    elif issues != [{"component": k, "code": v} for k, v in pending.items()]:
        return False
    values = result if len(expected) > 1 else {next(iter(expected)): result}
    if set(values) != expected:
        return False
    if "count" in values and values["count"] != {
        "words": len(text.split()),
        "lines": len(text.splitlines()),
        "characters": len(text),
    }:
        return False
    if "literal" in values:
        term = (
            ("não classifiques" if lang == "pt" else "do not classify")
            if name == "data"
            else "return"
        )
        matches = values["literal"]["matches"]
        positions = [
            (i, j + 1)
            for i, line in enumerate(text.splitlines(), 1)
            for j in range(len(line))
            if line.startswith(term, j)
        ]
        if (
            values["literal"]["count"] != len(positions)
            or [(m["line"], m["column"]) for m in matches] != positions
        ):
            return False
    evidence = {e["id"]: e for e in out["evidence"]}
    return all(
        ids and set(ids) <= set(evidence) and evidence[ids[-1]]["capability"] == goal
        for goal, ids in links.items()
    )


def expected_goals(name):
    if name in PENDING or name == "no_search":
        return ["count"]
    return ["literal", "count"] + (["stats"] if name == "budget" else [])


async def case(s, text, name, lang, prompt):
    start = time.monotonic()
    fields = {
        "inputs": {"text": text, "values": [1, 2, 3]},
        "policy": {
            "max_steps": 1 if name == "budget" else 3,
            "max_threads": 1,
            "max_seconds": 60,
            "max_mib": 2048,
        },
    }
    req = {"prompt": prompt, "language": lang, **fields, "allow_partial": True}
    pre = await call(s, "preview", {"request": req})
    ask = await call(
        s, "ask", {"instruction": prompt, "presentation": "diagnostic", **fields}
    )
    result = await call(s, "analyze", {"request": req})
    other = await asyncio.to_thread(cli, req)
    require(
        common(pre)[-1] == 0
        and "ignored operand" not in json.dumps([pre, ask, result, other]),
        "Preview or operand leak",
    )
    parity = common(ask) == common(result) == common(other)
    expected = expected_goals(name)
    pending = PENDING.get(name, {})
    plans = [pre.get("planning", {}), ask.get("plan", {}), result.get("planning", {})]
    preview = pre["status"] == "preview" and all(
        p.get("steps") == expected and p.get("pending", {}) == pending for p in plans
    )
    exact = all(correct(r, name, text, lang) for r in (ask, result, other))
    strict = None
    if pending:
        r = await call(s, "analyze", {"request": {**req, "allow_partial": False}})
        issues = [{"component": k, "code": v} for k, v in pending.items()]
        issues.append(
            {
                "component": "count",
                "code": "not_run",
                "reason": next(iter(pending.values())),
            }
        )
        strict = (
            r["status"] == "error"
            and not r.get("result")
            and common(r)[-1] == 0
            and r["errors"] == issues
        )
    return {
        "parity": parity,
        "preview": preview,
        "exact": exact,
        "strict": strict,
        "status": ask["status"],
        "seconds": time.monotonic() - start,
        "trace": seal([req, common(ask), common(result), common(other)]),
    }


async def run(side):
    start = time.monotonic()
    wheel = check(side)
    rows = {}
    async with server() as (s, version):
        require(
            {"literal", "count", "stats"}
            <= (await call(s, "capabilities", {}))["contracts"].keys(),
            "Discovery",
        )
        for file in FILES:
            text = path(file).read_text()
            require("return" in text and "ignored operand" not in text, "Operands")
            for name, prompts in CASES.items():
                for lang, q in zip(("pt", "en"), prompts, strict=True):
                    rows[file + "." + name + "." + lang] = await case(
                        s, text, name, lang, q
                    )
    require(check(side) == wheel and time.monotonic() - start <= 300, "Drift")
    save(
        ROOT / (side + ".json"),
        {
            "plan": digest(PLAN),
            "wheel": wheel,
            "rows": rows,
            "protocol": version,
            "seconds": time.monotonic() - start,
        },
    )


def report():
    require(plan() == read(PLAN), "Drift")
    results = {}
    for side in RELEASES:
        record = ROOT / (side + ".json")
        d = read(record)
        require(
            d["plan"] == digest(PLAN)
            and d["wheel"]
            == read(HERE / f"results/offline-{RELEASES[side]}.json")["installation"][
                "candidate"
            ]["wheel"]
            and set(d["rows"])
            == {
                f"{f}.{k}.{lang}" for f in FILES for k in CASES for lang in ("pt", "en")
            }
            and sum(r["seconds"] for r in d["rows"].values()) <= d["seconds"] <= 300,
            "Receipt",
        )
        groups = {}
        for name in CASES:
            rows = [r for k, r in d["rows"].items() if k.split(".")[1] == name]
            require(
                all(
                    len(r["trace"]) == 64
                    and 0 < r["seconds"] < 60
                    and (r["strict"] is None) == (name not in PENDING)
                    for r in rows
                ),
                "Case",
            )
            groups[name] = {
                "n": len(rows),
                "status": dict(Counter(r["status"] for r in rows)),
                **{
                    k: sum(r[k] is True for r in rows)
                    for k in ("exact", "parity", "preview", "strict")
                },
                "passed": sum(
                    r["exact"]
                    and r["preview"]
                    and r["parity"]
                    and r["strict"] is not False
                    for r in rows
                ),
            }
        results[side] = {
            "protocol": d["protocol"],
            "wheel": d["wheel"],
            "cases": groups,
            "passed": sum(g["passed"] for g in groups.values()),
            "seconds": d["seconds"],
            "seal": digest(record),
        }
    return {
        "plan": digest(PLAN),
        "runs": results,
        "passed": results["after"]["passed"] == len(FILES) * len(CASES) * 2,
        "promotion": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        save(PLAN, plan())
    elif sys.argv[1:] in (["before"], ["after"]):
        asyncio.run(run(sys.argv[1]))
    elif not sys.argv[1:]:
        print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
    else:
        raise SystemExit(2)
