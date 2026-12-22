"""Separate intent routing, decision quality and abstention on sealed MASSIVE cases."""

import asyncio
import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import massive
from check import HERE, LOCK, digest, require, verify
from delivery import tree
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from squad_context import read
from wheel_inventory import command

import model_pool_mcp
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = massive.BASE.parent / "intentroute"
PLAN = HERE / "intent-route-plan.json"
SOURCE = HERE / "results/massive.json"
VERSIONS = ("pagelimits", "intentroute")
CAP = "classify_intent"
PROMPTS = {
    "pt": [
        "Classificação de intenção",
        "Classifica a intenção deste pedido",
        "Identifica a intenção",
        "Qual é a intenção deste pedido?",
        "Classifique a intenção",
        "Classifica a intenção de «{}»",
        "Classifica esta mensagem por intenção",
        "Deteta a intenção",
        "Determina a intenção",
        "Classificação da intenção",
        "Identifica a intenção da mensagem «{}»",
        "Qual é a intenção de «{}»?",
    ],
    "en": [
        "Intent classification",
        "Classify the intent of this message",
        "Identify the intent",
        "What is the intent of this request?",
        "Classify intent",
        "Classify the intent of «{}»",
        "Classify this message by intent",
        "Detect intent",
        "Determine the intent",
        "Identify the user's intent",
        "Identify the intent of «{}»",
        "What is the intent of «{}»?",
    ],
}
TOPIC = {"pt": "Classifica o tema", "en": "Classify the topic"}
POLICY = {"max_seconds": 60, "max_threads": 1, "max_mib": 3072, "max_steps": 1}
STRATA = {"correct": 4, "error": 4, "abstain": 2, "outside": 2}


def cases():
    report = read(SOURCE)
    require(report["receipt"] == read(massive.PLAN), "Source")
    result = {}
    for lang, rows in massive.inventory().items():
        folder = massive.BASE / lang
        require(
            digest(folder / "seal") == report["results"][lang]["seal"],
            "Historical seal",
        )
        pin = read(folder / "seal")
        require(pin["plan"] == digest(massive.PLAN), "Original plan")
        buckets = {k: [] for k in STRATA}
        for i, row in enumerate(rows):
            if i % 16 == 0:
                path = folder / f"{massive.NLI}-{i}.json"
                require(digest(path) == pin["hashes"][path.name], "Predictions")
                block = read(path)["rows"]
            value = block[i % 16][CAP][0]
            actual = list(massive.OPTIONS)[value] if value is not None else None
            expected = row["intent"]
            label = (
                ("abstain" if expected in massive.OPTIONS else "outside")
                if actual is None
                else ("correct" if actual == expected else "error")
            )
            buckets[label].append((i, row["utt"], label, value, expected))
        take = [case for key, count in STRATA.items() for case in buckets[key][:count]]
        require(
            len(take) == len(PROMPTS[lang]) == 12
            and all("«" not in t and "»" not in t for _, t, *_ in take),
            "Sample",
        )
        result[lang] = take
    return result


def plan():
    verify()
    return {
        "protocol": LOCK,
        "source": digest(SOURCE),
        "massive_plan": digest(massive.PLAN),
        "dataset": massive.SHA,
        "revision": massive.PINS[massive.NLI],
        "versions": {
            v: digest(HERE / "results" / f"offline-{v}.json") for v in VERSIONS
        },
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "intent_route.py",
                "massive.py",
                "check.py",
                "delivery.py",
                "bitext.py",
                "disconnected_trial.py",
                "horizon_trial.py",
                "isolation_probe.py",
                "squad_context.py",
                "wheel_inventory.py",
                "observation/sitecustomize.py",
            )
        },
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
        "population": {
            lang: [
                {"index": i, "stratum": s, "key": seal([i, t, s, v, y])}
                for i, t, s, v, y in batch
            ]
            for lang, batch in cases().items()
        },
        "strata": STRATA,
        "prompts": PROMPTS,
        "topic": TOPIC,
        "policy": POLICY,
        "scope": "Diagnostic only. First four correct, four erroneous, two supported withheld and two out-of-scope withheld in each sealed MASSIVE test order. Outcome-conditioned, never estimate accuracy from this sample. Compare identical automatic previews for 12 prompts per language, including three quoted texts. No provider allowed in preview. Preserve generic classification.",
        "execution": "Only candidate executes requests. Alternate ask and explicit analyze order, full labels and scores must agree. Require previous decision, trace, one verified NLI provider, no generation. CLI on first per locale. Check exclusion, conflicting texts and missing text. No automatic action or threshold changes.",
    }


def audit(out, lang, labels):
    execution = out["execution"]
    (ev,) = out["evidence"]
    result = out["result"]
    require(
        out["status"] == "ok"
        and execution["steps"] == [CAP]
        and execution["steps_used"] == execution["models_loaded"] == 1
        and not execution["generative_calls"]
        and 0 < execution["peak_tree_rss_kib"] <= 3072 * 1024,
        "Execution",
    )
    require(
        ev["capability"] == CAP
        and not ev["depends_on"]
        and out["result_evidence"] == {CAP: [ev["id"]]}
        and ev["provenance"]["model"] == massive.NLI
        and ev["provenance"]["revision"] == massive.PINS[massive.NLI]
        and ev["location"]
        == {
            "template_language": lang,
            "alternatives": len(labels),
            "abstained": result["abstained"],
        },
        "Evidence",
    )
    ordered = result["labels"]
    margin = ordered[0]["score"] - ordered[1]["score"]
    choice = (
        ordered[0]["label"] if ordered[0]["score"] >= 0.8 and margin >= 0.2 else None
    )
    require(
        sorted(v["label"] for v in ordered) == sorted(labels)
        and all(0 <= v["score"] <= 1 for v in ordered)
        and ordered == sorted(ordered, key=lambda x: -x["score"])
        and result["abstained"] is (choice is None)
        and result["selection"] == choice
        and result["margin"] == margin,
        "Decision",
    )
    return result


async def exercise(main, batches, candidate, private):
    data = {}
    for lang, batch in batches.items():
        labels = [v[int(lang == "en")] for v in massive.OPTIONS.values()]
        rows = []
        for j, (prompt, case) in enumerate(zip(PROMPTS[lang], batch, strict=True)):
            i, text, stratum, prior, truth = case
            full = {"text": text, "labels": labels}
            args = {
                "instruction": prompt.format(text),
                "inputs": {"labels": labels} if "{}" in prompt else full,
                "policy": POLICY,
                "presentation": "diagnostic",
            }
            pre = await main.tool("ask", preview=True, **args)
            require(
                pre["status"] in ("preview", "clarify")
                and pre["execution"]["steps_used"]
                == pre["execution"]["models_loaded"]
                == 0
                and not pre.get("result"),
                "Preview",
            )
            row = {
                "index": i,
                "stratum": stratum,
                "steps": pre["plan"]["steps"],
                "status": pre["status"],
            }
            rows.append(row)
            if not candidate:
                continue
            require(
                row["steps"] == [CAP]
                and pre["status"] == "preview"
                and pre["plan"]["graph"][-1]["capability"] == CAP,
                "Routing",
            )
            req = {
                "inputs": full,
                "language": lang,
                "capabilities": [CAP],
                "policy": POLICY,
            }
            outputs = {}
            costs = {}
            for arm in ("ask", "analyze") if j % 2 == 0 else ("analyze", "ask"):
                tick = time.monotonic()
                out = (
                    await main.tool("ask", **args)
                    if arm == "ask"
                    else await main.tool("analyze", request=req)
                )
                costs[arm] = {
                    "seconds": time.monotonic() - tick,
                    "rss": out["execution"]["peak_tree_rss_kib"],
                }
                outputs[arm] = audit(out, lang, labels)
                if arm == "ask":
                    if prior is None:
                        require(
                            (
                                "Não foi possível"
                                if lang == "pt"
                                else "insufficient evidence"
                            )
                            in out["answer"]
                            and not any(l in out["answer"] for l in labels),
                            "Abstention",
                        )
                    else:
                        require(labels[prior] in out["answer"], "Presentation")
            result = outputs["ask"]
            require(
                outputs["analyze"] == result
                and result["selection"]
                == (labels[prior] if prior is not None else None),
                "Parity",
            )
            if j == 0:
                require(audit(command(req, private), lang, labels) == result, "CLI")
            row.update(
                costs=costs,
                response=seal(result),
                accepted=prior is not None,
                correct=prior is not None and list(massive.OPTIONS)[prior] == truth,
            )
        control = await main.tool(
            "ask", instruction=TOPIC[lang], inputs=full, policy=POLICY, preview=True
        )
        require(
            control["plan"]["steps"] == ["classify"]
            and not control["execution"]["steps_used"],
            "Topic",
        )
        if candidate:
            for prompt, inputs, policy in (
                (PROMPTS[lang][2], {}, POLICY),
                (PROMPTS[lang][5].format("x"), full, POLICY),
                (PROMPTS[lang][1], full, dict(POLICY, exclude=[CAP])),
            ):
                denied = await main.tool(
                    "ask",
                    instruction=prompt,
                    inputs=inputs,
                    policy=policy,
                    presentation="diagnostic",
                )
                require(
                    denied["status"] in ("abstain", "clarify", "error")
                    and not denied.get("result")
                    and not denied["execution"]["steps_used"],
                    "Control",
                )
        data[lang] = rows
    return data


async def run(key):
    candidate = key == VERSIONS[-1]
    require(
        key in VERSIONS
        and plan() == read(PLAN)
        and os.environ["MODEL_POOL_CONSUMER"] == "intent-route",
        "Plan",
    )
    base = Path(model_pool_mcp.__file__).parent
    offline = read(HERE / "results" / f"offline-{key}.json")["installation"]
    wheel = ROOT.parent / ("rebuilt-" + key) / "model_pool_mcp-0.5.1-py3-none-any.whl"
    require(
        base.is_relative_to(Path(sys.prefix))
        and digest(wheel) == offline["candidate"]["wheel"],
        "Installed",
    )
    with ZipFile(wheel) as package:
        members = {
            p.split("/", 1)[1]: hashlib.sha256(package.read(p)).hexdigest()
            for p in package.namelist()
            if p.startswith("model_pool_mcp/")
        }
        require(len(members) == 56 and members == tree(base), "Files")
    isolated = network()
    folder = ROOT / key
    folder.mkdir()
    events = folder / "events"
    settings = {
        "PYTHONPATH": str(HERE / "observation") + os.pathsep + os.environ["PYTHONPATH"],
        "MODEL_POOL_TEST_EVENTS": str(events),
    }
    batches = cases()
    with massive.nli_store() as home, (folder / "logs").open("xb") as logs:
        checked = verify_artifacts(massive.NLI)
        require(
            checked["status"] == "ok"
            and checked["revision"] == massive.PINS[massive.NLI],
            "Weights",
        )
        engine = fingerprint()
        private = [str(home), str(HERE.parent)]
        launch = asyncio.create_subprocess_exec

        async def logged(*args, **kwargs):
            return await launch(*args, stderr=logs, **kwargs)

        with (
            patch.object(asyncio, "create_subprocess_exec", logged),
            patch.dict(os.environ, settings),
        ):
            async with connect(settings, private) as main:
                rows = await exercise(main, batches, candidate, private)
        require(engine == fingerprint(), "Engine")
    log = (folder / "logs").read_text()
    observed = Counter(events.read_text().splitlines())
    require(
        log
        and all(s not in log for s in private)
        and all(case[1] not in log for batch in batches.values() for case in batch),
        "Privacy",
    )
    require(
        observed
        == (
            {"started": 53, "server": 1, "worker": 50, "cli": 2}
            if candidate
            else {"started": 1, "server": 1}
        ),
        "Events",
    )
    require(network() == isolated and plan() == read(PLAN), "Drift")
    return {
        "plan": digest(PLAN),
        "wheel": digest(wheel),
        "engine": engine,
        "events": observed,
        "isolation": isolated,
        "topic": 2,
        "controls": 6 if candidate else 0,
        "rows": rows,
    }


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "pin":
        save(PLAN, plan())
    else:
        print(json.dumps(asyncio.run(run(action)), indent=2))
