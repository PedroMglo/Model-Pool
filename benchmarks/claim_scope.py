"""Audit direction of natural language inference on a local technical manual."""

import asyncio
import hashlib
import json
import os
import subprocess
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

ROOT = massive.BASE.parent / "claimscope"
PLAN = HERE / "claim-scope-plan.json"
SOURCE = ROOT.parent / "manual/inputs/manual.pdf"
VERSIONS = ("intentroute", "claimscope")
CAP = "verify_claim"
POLICY = {"max_seconds": 60, "max_threads": 1, "max_mib": 3072, "max_steps": 1}
PROMPTS = {
    "en": [
        "Verify the claim «{claim}» against «{evidence}»",
        "Given the evidence «{evidence}», verify the claim «{claim}»",
    ],
    "pt": [
        "Verifica a afirmação «{claim}» com base em «{evidence}»",
        "Com base em «{evidence}», verifica a afirmação «{claim}»",
    ],
}
# PDF page, sentence prefix, Portuguese paraphrase of premise, then positive
# and negative hypotheses written for this diagnostic. No external fact check.
EXAMPLES = [
    (
        7,
        "Speex is mainly designed",
        "O Speex foi concebido sobretudo para três frequências de amostragem, 8, 16 e 32 kHz.",
        (
            "Speex was designed for 16 kHz among other rates.",
            "Speex was designed for just one sampling rate.",
        ),
        (
            "O Speex foi concebido para 16 kHz entre outras frequências.",
            "O Speex foi concebido para uma única frequência de amostragem.",
        ),
    ),
    (
        7,
        "Speex is a lossy codec",
        "O Speex é um codec com perdas que comprime o sinal de voz à custa da fidelidade.",
        (
            "Speex sacrifices fidelity for compression.",
            "Speex compresses without any loss of fidelity.",
        ),
        (
            "O Speex sacrifica fidelidade para comprimir a voz.",
            "O Speex comprime sem qualquer perda de fidelidade.",
        ),
    ),
    (
        7,
        "The Speex encoding process",
        "Na maioria dos casos a codificação do Speex é controlada por um parâmetro de qualidade entre 0 e 10.",
        (
            "The maximum value of the quality parameter is 10.",
            "The maximum value of the quality parameter is 5.",
        ),
        (
            "O valor máximo do parâmetro de qualidade é 10.",
            "O valor máximo do parâmetro de qualidade é 5.",
        ),
    ),
    (
        7,
        "With Speex, it is possible",
        "No Speex é possível variar a complexidade permitida ao codificador.",
        (
            "The encoder complexity can be changed.",
            "The encoder complexity is fixed and cannot be changed.",
        ),
        (
            "A complexidade do codificador pode variar.",
            "A complexidade do codificador é fixa e não pode mudar.",
        ),
    ),
    (
        8,
        "VAD is always implicitly",
        "Ao codificar em VBR, a deteção de voz é sempre ativada implicitamente e a opção só é útil fora desse modo.",
        (
            "VBR automatically activates VAD.",
            "In VBR mode VAD is never activated automatically.",
        ),
        (
            "O modo VBR ativa a deteção de voz automaticamente.",
            "No modo VBR a deteção de voz nunca é ativada automaticamente.",
        ),
    ),
    (
        9,
        "Speech codecs in general",
        "Os codecs de voz, incluindo o Speex, tendem a ter maus resultados com entradas ruidosas e a amplificar o ruído.",
        (
            "Speex tends to perform poorly on noisy signals.",
            "Speex always performs well on noisy signals.",
        ),
        (
            "O Speex tende a ter maus resultados com sinais ruidosos.",
            "O Speex tem sempre bons resultados com sinais ruidosos.",
        ),
    ),
]


def cases():
    require(digest(SOURCE) == read(HERE / "manual-plan.json")["source"], "Manual")
    pages = (
        subprocess.check_output(
            ["/usr/bin/pdftotext", "-f", "7", "-l", "9", SOURCE, "-"]
        )
        .decode()
        .split("\f")
    )
    batches = {k: [] for k in PROMPTS}
    for page, prefix, pt, en_claims, pt_claims in EXAMPLES:
        text = " ".join(pages[page - 7].split())
        require(text.count(prefix) == 1, "Page")
        start = text.index(prefix)
        en = text[start : text.index(".", start) + 1]
        for lang, ev, claims in [("en", en, en_claims), ("pt", pt, pt_claims)]:
            for claim, truth in zip(
                claims, ("entailment", "contradiction"), strict=True
            ):
                batches[lang].append((page, claim, ev, truth))
    return batches


def plan():
    verify()
    return {
        "protocol": LOCK,
        "dataset": digest(SOURCE),
        "credit": read(HERE / "manual-plan.json")["credit"],
        "manual": digest(HERE / "manual-plan.json"),
        "tool": digest(Path("/usr/bin/pdftotext")),
        "revision": massive.PINS[massive.NLI],
        "versions": {
            v: digest(HERE / "results" / f"offline-{v}.json") for v in VERSIONS
        },
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "claim_scope.py",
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
                {
                    "page": r[0],
                    "key": seal(r),
                    "target": r[3],
                    "first": ("claim", "evidence")[(j + j // 2) % 2],
                }
                for j, r in enumerate(batch)
            ]
            for lang, batch in cases().items()
        },
        "policy": POLICY,
        "prompts": PROMPTS,
        "scope": "Diagnostic. Six English manual sentences, Portuguese paraphrases, two evaluator-written claims each. Alternate orientation within pages and polarity. Same source. No translation or independent accuracy certification.",
        "execution": "Run ask on both wheels, assess operand direction by exact returned evidence. On candidate require full parity against structured analyze without prompt, CLI on first per language. Count neutral as withheld. Check role conflicts and exclusion without work. No automatic action.",
    }


def audit(out):
    x = out["execution"]
    (ev,) = out["evidence"]
    r = out["result"]
    require(
        out["status"] == "ok"
        and x["steps"] == [CAP]
        and x["steps_used"] == x["models_loaded"] == 1
        and not x["generative_calls"]
        and 0 < x["peak_tree_rss_kib"] <= 3072 * 1024,
        "Execution",
    )
    require(
        ev["capability"] == CAP
        and not ev["depends_on"]
        and out["result_evidence"] == {"verify": [ev["id"]]}
        and ev["provenance"]["model"] == massive.NLI
        and ev["provenance"]["revision"] == massive.PINS[massive.NLI]
        and ev["location"] == {"passage_index": None},
        "Evidence",
    )
    scores = r["scores"]
    require(
        set(scores) == {"entailment", "contradiction", "neutral"}
        and all(0 <= v <= 1 for v in scores.values())
        and abs(sum(scores.values()) - 1) <= 1e-5
        and scores[r["relation"]] == max(scores.values())
        and r["limitations"],
        "Scores",
    )
    return r


async def exercise(main, batches, candidate, private):
    data = {}
    for lang, batch in batches.items():
        rows = []
        for j, (_, claim, evidence, truth) in enumerate(batch):
            full = {"claim": claim, "evidence": evidence}
            prompt = PROMPTS[lang][(j + j // 2) % 2].format(**full)
            args = {
                "instruction": prompt,
                "presentation": "diagnostic",
                "policy": POLICY,
            }
            req = {
                "inputs": full,
                "language": lang,
                "capabilities": [CAP],
                "policy": POLICY,
            }
            outputs = {}
            costs = {}
            arms = ["ask", "analyze"] if candidate else ["ask"]
            for arm in arms if j % 2 == 0 else reversed(arms):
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
                outputs[arm] = audit(out)
            result = outputs["ask"]
            require(result["evidence"] in (evidence, claim), "Unknown premise")
            row = {
                "key": seal(batch[j]),
                "bound": result["evidence"] == evidence,
                "response": seal(result),
                "costs": costs,
            }
            if candidate:
                require(row["bound"] and result == outputs["analyze"], "Direction")
                if j == 0:
                    require(
                        audit(command(dict(req, prompt=prompt), private)) == result,
                        "CLI",
                    )
                row["relation"] = result["relation"]
                row["correct"] = result["relation"] == truth
                row["accepted"] = result["relation"] != "neutral"
            rows.append(row)
        if candidate:
            for tool in ("ask", "analyze"):
                for inputs, policy in [
                    ({"claim": "X"}, POLICY),
                    (dict(full, evidence="X"), POLICY),
                    (full, dict(POLICY, exclude=[CAP])),
                ]:
                    out = (
                        await main.tool(
                            "ask", **dict(args, inputs=inputs, policy=policy)
                        )
                        if tool == "ask"
                        else await main.tool(
                            "analyze",
                            request=dict(
                                req, prompt=prompt, inputs=inputs, policy=policy
                            ),
                        )
                    )
                    require(
                        out["status"] in ("error", "abstain", "clarify")
                        and not out.get("result")
                        and not out["execution"]["steps_used"],
                        "Control",
                    )
        data[lang] = rows
    return data


async def run(key):
    candidate = key == VERSIONS[-1]
    require(
        key in VERSIONS
        and plan() == read(PLAN)
        and os.environ["MODEL_POOL_CONSUMER"] == "claim-scope",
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
    with massive.nli_store(), (folder / "logs").open("xb") as logs:
        checked = verify_artifacts(massive.NLI)
        require(
            checked["status"] == "ok"
            and checked["revision"] == massive.PINS[massive.NLI],
            "Weights",
        )
        engine = fingerprint()
        private = [os.environ["MODEL_POOL_HOME"], str(HERE.parent)]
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
        and all(
            case[1] not in log and case[2] not in log
            for batch in batches.values()
            for case in batch
        ),
        "Privacy",
    )
    require(
        observed
        == (
            {"started": 53, "server": 1, "worker": 50, "cli": 2}
            if candidate
            else {"started": 25, "server": 1, "worker": 24}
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
        "controls": 12 if candidate else 0,
        "rows": rows,
    }


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "pin":
        save(PLAN, plan())
    else:
        print(json.dumps(asyncio.run(run(action)), indent=2))
