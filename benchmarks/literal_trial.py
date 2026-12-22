"""Installed, offline probe of mandatory references in bilingual manual searches."""

import asyncio
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import bitext
import cqa_trial
import route_matrix as routes
from check import HERE, LOCK, digest, require, verify
from delivery import tree
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect

import model_pool_mcp
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

PLAN = HERE / "literal-plan.json"
ROOT = HERE.parent
WORK = ROOT / "artifacts/benchmarks/v1/literalproof"
WHEEL = (
    ROOT
    / "artifacts/benchmarks/v1/rebuilt-literalproof/model_pool_mcp-0.5.1-py3-none-any.whl"
)
POLICY = {**routes.LIMITS, "max_steps": 2}
TRACKS = ("present", "missing", "other")
ARMS = ("prior", "guard")
LANG = ("pt", "en")
TASKS = {
    "--locale": (
        "Como escolho o idioma das páginas?",
        "How do I choose the language used for pages?",
    ),
    "--manpath": (
        "Onde posso alterar a pesquisa de manuais?",
        "Can I change where the reader looks for manuals?",
    ),
    "--config-file": (
        "Como leio preferências de outro ficheiro?",
        "How can I load settings from another file?",
    ),
    "--systems": (
        "Como vejo documentação de outros sistemas?",
        "How can I browse another system's documentation?",
    ),
    "--regex": (
        "Posso pesquisar por expressão regular?",
        "How can I search using a regular expression?",
    ),
    "--wildcard": (
        "Como procuro nomes com um padrão de ficheiros?",
        "Can I use a shell pattern to find matching names?",
    ),
    "--sections": (
        "Como escolho a ordem de pesquisa por secção?",
        "How can I change which sections are searched first?",
    ),
    "--debug": (
        "Como obtenho pormenores de diagnóstico?",
        "How can I see diagnostic details?",
    ),
}


def entries(path):
    env = {
        **os.environ,
        "MANWIDTH": "210",
        "LC_ALL": "C.UTF-8",
        "MAN_NO_HYPHENATION": "1",
        "MAN_NO_JUSTIFY": "1",
    }
    raw = subprocess.check_output(["man", "-l", "-P", "cat", path], env=env, timeout=10)
    text = subprocess.check_output(
        ["col", "-bx"], input=raw, timeout=10, env=env
    ).decode()
    data = {}
    for row in re.findall(
        r"^       -\S[^\n]*\n(?:^              [^\n]+\n)+", text, re.MULTILINE
    ):
        lines = row.strip("\n").splitlines()
        if len(lines) < 2 or not lines[0].startswith("       -"):
            continue
        match = re.search(r"--[a-z][a-z-]+", lines[0])
        if match:
            name = match[0]
            require(name not in data, "duplicate")
            data[name] = " ".join(row.split())
    return data


def population():
    sources = {}
    cases = []
    for j, lang in enumerate(LANG):
        base = Path("/usr/share/man") / ("pt" if j == 0 else "") / "man1"
        catalog = {}
        for program in ("man", "apropos", "whatis"):
            path = base / (f"{program}.1.gz" if j == 0 else f"{program}.man-db.1.gz")
            require(path.is_file() and not path.is_symlink(), "Missing manual")
            sources[lang + "-" + program] = digest(path)
            catalog.update(
                {(program, k): f"{program}(1) {v}" for k, v in entries(path).items()}
            )
        for i, (flag, questions) in enumerate(TASKS.items()):
            target = ("man", flag)
            alternate = ("apropos", flag)
            refs = ["man(1)", flag]
            query = " ".join([*refs, questions[j]])
            # Prefer other shared switches. Keep the requested flag out of
            # distractors so only the explicit namesakes can contain it.
            others = sorted(
                (k for k in catalog if k[1] != flag and flag not in catalog[k]),
                key=lambda k: (k[1] not in TASKS, seal([flag, k])),
            )
            for t, track in enumerate(TRACKS):
                first = (
                    [target, alternate]
                    if t == 0
                    else []
                    if t == 1
                    else [alternate, ("whatis", flag)]
                )
                keys = sorted(
                    first + others[: 8 - len(first)],
                    key=lambda k: seal([flag, "slot", k]),
                )
                passages = [catalog[k] for k in keys]
                require(
                    len(set(passages)) == 8 and max(map(len, passages)) < 12000,
                    "Catalogue",
                )
                cases.append(
                    {
                        "id": f"{lang}-{i}-{track}",
                        "language": lang,
                        "track": track,
                        "refs": refs,
                        "query": query,
                        "passages": passages,
                        "gold": keys.index(target) if t == 0 else None,
                        "parity": i == 0,
                        "order": list(reversed(ARMS))
                        if (i + t + j) % 2
                        else list(ARMS),
                    }
                )
    return sources, cases


def plan():
    verify()
    files, cases = population()
    package = Path(model_pool_mcp.__file__).parent
    require(package.is_relative_to(Path(sys.prefix)), "Install required")
    with bitext.store([routes.A]):
        model = verify_artifacts(routes.A)
        require(
            model["status"] == "ok" and model["revision"] == bitext.PINS[routes.A],
            "Weights",
        )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "network": network(),
        "wheel": digest(WHEEL),
        "package": seal(tree(package)),
        "engine": engine,
        "model": {routes.A: model["revision"]},
        "sources": files,
        "population": seal(cases),
        "cases": len(cases),
        "policy": POLICY,
        "arms": ARMS,
        "tracks": TRACKS,
        "code": {
            k: digest(HERE / k)
            for k in (
                "literal_trial.py",
                "literal_score.py",
                "cqa_trial.py",
                "route_matrix.py",
                "check.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "entity_validation.py",
                "bitext.py",
                "disconnected_trial.py",
                "delivery.py",
                "horizon_trial.py",
            )
        },
        "scope": "Diagnostic only. man-db 2.13.1. Eight paired questions per language. Local rendered man(1), apropos(1), whatis(1) descriptions. Constructed lists with the requested manual and a namesake, no switch, or two namesakes only. Known command and option. Exact section lookup is a structural control. No transfer or promotion.",
        "design": "Same query and eight passages, support limit 1. Alternate prior and mandatory literals. Compare post-filter of prior winner and single unambiguous literal match in client. No redirect, no missing reference on success. Report wrong, correct, withheld, loads, decision time including preview, process peak and parity on first topic in each track and language.",
    }, cases


def request(case, arm):
    inputs = {
        "query": case["query"],
        "passages": case["passages"],
        "retrieval_mode": "cooperative",
        "retrieval_support_limit": 1,
        "retrieval_overflow": "pool",
    }
    if arm == "guard":
        inputs["retrieval_literals"] = case["refs"]
    return {
        "language": case["language"],
        "capabilities": ["rerank"],
        "policy": POLICY,
        "inputs": inputs,
    }


async def measure(client, home, case, arm):
    req = request(case, arm)
    start = time.monotonic()
    pre = await client.tool("preview", request=req)
    plan = pre["planning"]
    selection = plan["retrieval_selection"]
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps_used"]
        and not pre["execution"]["models_loaded"]
        and plan.get("retrieval_literal_count", 0) == (2 if arm == "guard" else 0)
        and not any(s in json.dumps(plan) for s in case["refs"]),
        "Preview",
    )

    def observe(out):
        row = cqa_trial.observe(out, req, home)
        if row["top"] is not None:
            row["proof"] = out["result"]["support"].get("literal_spans")
        return row

    out = await client.tool("analyze", request=req)
    elapsed = time.monotonic() - start
    row = observe(out)
    peak = out["execution"].get("peak_tree_rss_kib", 0)
    require(
        row["loads"] == len(selection["encoder_order"])
        and 0 < elapsed < POLICY["max_seconds"]
        and (0 < peak <= POLICY["max_mib"] * 1024 if row["loads"] else peak == 0),
        "Resource accounting",
    )
    if case["parity"]:
        ask = await client.tool(
            "ask",
            instruction=routes.PROMPTS[LANG.index(case["language"])],
            inputs=req["inputs"],
            policy=POLICY,
            presentation="diagnostic",
        )
        cli = await asyncio.to_thread(routes.transport.cli, req)
        require(observe(ask) == row == observe(cli), "Interface drift")
    return {
        **row,
        "input": seal(req),
        "seconds": elapsed,
        "peak": peak,
        "checked": case["parity"],
    }


async def run():
    pin, cases = plan()
    require(json.loads(PLAN.read_bytes()) == json.loads(json.dumps(pin)), "Plan drift")
    folder = WORK / "packets"
    folder.mkdir()
    events = folder / "events"
    settings = {
        "PYTHONPATH": str(HERE / "observation") + os.pathsep + os.environ["PYTHONPATH"],
        "MODEL_POOL_TEST_EVENTS": str(events),
    }
    files = {}
    with bitext.store([routes.A]) as home, patch.dict(os.environ, settings):
        require(fingerprint() == pin["engine"], "Engine")
        async with connect(settings, [str(home), str(ROOT)]) as client:
            info = await client.tool("capabilities")
            require("retrieval_literals" in info["contracts"]["rerank"], "Discovery")
            for case in cases:
                packets = {
                    k: await measure(client, home, case, k) for k in case["order"]
                }
                path = folder / (case["id"] + ".json")
                save(path, packets)
                files[path.name] = digest(path)
    require(plan()[0] == pin, "Source drift")
    save(
        WORK / "seal",
        {
            "plan": digest(PLAN),
            "files": files,
            "events": Counter(events.read_text().splitlines()),
        },
    )


if __name__ == "__main__":
    if sys.argv[1] == "pin":
        save(PLAN, plan()[0])
    elif sys.argv[1] == "run":
        asyncio.run(run())
