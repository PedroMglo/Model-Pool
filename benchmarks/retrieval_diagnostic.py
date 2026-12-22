"""Small original bilingual controls. Never use as qualification or as v1 scores."""

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts

ROOT = HERE.parent / "artifacts"
PINS = {
    "e5-small": "614241f622f53c4eeff9890bdc4f31cfecc418b3",
    "paraphrase-minilm": "e8f8c211226b894fcb81acc59f3b34ba3efd5f42",
    "mmarco-minilm": "1427fd652930e4ba29e8149678df786c240d8825",
}
BUDGET = {"max_steps": 3, "max_seconds": 60, "max_threads": 2, "max_mib": 3500}
CASE_SECONDS = 600
CASES = [
    (
        "pt",
        "onde posso deixar a bicicleta",
        2,
        [
            "Bicicleta sem luz paga multa.",
            "A oficina fica junto ao parque.",
            "Estacionamento para velocípedes junto ao cais.",
            "O museu fecha às sete.",
        ],
    ),
    (
        "en",
        "lost travel card replacement",
        0,
        [
            "If you misplace your pass, request a duplicate at the kiosk.",
            "Travel card fares are rising.",
            "A lost dog was found.",
            "Replacement buses run today.",
        ],
    ),
    (
        "pt",
        "como anular uma compra",
        1,
        [
            "O cliente pode fazer uma compra online.",
            "Para cancelar uma encomenda use a área pessoal.",
            "Anular uma multa exige um recurso.",
            "O estafeta já chegou.",
        ],
    ),
    (
        "en",
        "when should I take the last train",
        3,
        [
            "I train at the gym.",
            "The last bus leaves at dusk.",
            "The train platform is upstairs.",
            "The final rail service departs at midnight.",
        ],
    ),
    (
        "pt",
        "recibo de vencimento",
        0,
        [
            "O recibo de vencimento está no portal de pessoal.",
            "Pode pedir recibo no balcão.",
            "O prazo de vencimento termina amanhã.",
            "O depósito foi devolvido.",
        ],
    ),
    (
        "en",
        "platform for the ferry",
        1,
        [
            "The online booking platform will be offline.",
            "Ferry passengers should board at pier seven.",
            "The ferry café serves coffee.",
            "Tickets are valid tomorrow.",
        ],
    ),
    (
        "pt",
        "Abertura ao domingo",
        1,
        [
            "Sunday traffic restrictions.",
            "The shop welcomes customers on Sundays from noon.",
            "Opening times on weekdays.",
            "Public transport on Sundays.",
        ],
    ),
    (
        "en",
        "how do I borrow a book",
        2,
        [
            "A livraria tem descontos.",
            "O leitor avariou.",
            "O empréstimo de livros requer cartão da biblioteca.",
            "O livro é sobre economia.",
        ],
    ),
]
VARIANTS = {"lexical": 1, "first": 2, "adaptive": 3, "default": 3, "recovery": 3}


def request(query, passages, variant):
    return {
        "capabilities": ["rerank"],
        "inputs": {
            "query": query,
            "passages": passages,
            "retrieval_mode": "rerank" if variant == "default" else "cooperative",
        },
        "policy": dict(BUDGET, max_steps=VARIANTS[variant]),
    }


async def measure(client, req, gold):
    preview = await call(client, "preview", {"request": req})
    require(
        preview["status"] == "preview" and preview["execution"]["models_loaded"] == 0,
        "preview",
    )
    t = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    elapsed = time.monotonic() - t
    abstained = (
        out["status"] == "abstain" and out["error"]["code"] == "insufficient_evidence"
    )
    require(out["status"] == "ok" or abstained, str(out.get("error")))
    result, execution = out["result"], out["execution"]
    require(
        execution["steps_used"] <= req["policy"]["max_steps"]
        and not execution["generative_calls"],
        "limits",
    )
    if not abstained:
        require(out["evidence"] and out["result_evidence"]["rerank"], "trace")
    hit = None if abstained else result["ranking"][0]["index"]
    row = {
        "abstained": abstained,
        "first": hit,
        "correct": hit == gold and len(result.get("tied_first", [hit])) == 1,
        "tied": len(result.get("tied_first", [hit])) > 1,
        "disagreement": result.get("disagreement", False),
        "participants": []
        if abstained
        else result.get("participants", ["mmarco-minilm"]),
        "skipped": out["errors"][0]["skipped"]
        if abstained
        else result.get("skipped", {}),
        "seconds": round(elapsed, 4),
        "steps": execution["steps_used"],
        "models": execution["models_loaded"],
        "peak_tree_kib": execution["peak_tree_rss_kib"],
    }
    return row, result


async def run():
    verify()
    seal = digest(Path(__file__))
    report = {
        "scope": "synthetic development only",
        "lock": LOCK,
        "adapter": seal,
        "pins": PINS,
        "limits": BUDGET,
        "max_seconds_per_case": CASE_SECONDS,
        "receipts": {},
        "cases": [{"language": lang, "gold": gold} for lang, _, gold, _ in CASES],
    }
    started = time.monotonic()
    times = [0.0] * len(CASES)
    for recovery in (False, True):
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(
                os.environ, MODEL_POOL_HOME=folder, MODEL_POOL_MINILM_RESEARCH="1"
            ),
        ):
            models = Path(folder) / "models"
            models.mkdir()
            for name, pin in PINS.items():
                if recovery and name != "paraphrase-minilm":
                    continue
                store = (
                    "benchmarks/research-store"
                    if name == "paraphrase-minilm"
                    else "store"
                )
                (models / name).symlink_to(
                    (ROOT / store / "models" / name).resolve(strict=True)
                )
                receipt = verify_artifacts(name)
                require(receipt["revision"] == pin and receipt["status"] == "ok", name)
            code = fingerprint()
            report["receipts"]["recovery" if recovery else "all"] = code
            async with server() as (client, protocol):
                report["protocol"] = protocol
                caps = await call(client, "capabilities", {})
                require(
                    "cooperative" in caps["contracts"]["rerank"]["retrieval_mode"],
                    "contract",
                )
                for i, (lang, q, gold, passages) in enumerate(CASES):
                    t = time.monotonic()
                    for variant in VARIANTS:
                        if recovery != (variant == "recovery"):
                            continue
                        req = request(q, passages, variant)
                        row, result = await measure(client, req, gold)
                        report["cases"][i][variant] = row
                        if variant == "adaptive" and i < 2:
                            out = await call(
                                client,
                                "ask",
                                {
                                    "instruction": "Pesquisa semântica"
                                    if lang == "pt"
                                    else "Semantic search",
                                    "inputs": req["inputs"],
                                    "policy": req["policy"],
                                },
                            )
                            cli = await asyncio.to_thread(
                                subprocess.run,
                                [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
                                input=json.dumps(req),
                                capture_output=True,
                                check=True,
                                text=True,
                                timeout=65,
                            )
                            require(
                                out["result"]
                                == result
                                == json.loads(cli.stdout)["result"],
                                "parity",
                            )
                            row["ask_cli_parity"] = True
                    times[i] += time.monotonic() - t
                    require(times[i] < CASE_SECONDS, "time")
            require(fingerprint() == code and digest(Path(__file__)) == seal, "changed")
    report["total_seconds"] = round(time.monotonic() - started, 3)
    require(report["total_seconds"] < CASE_SECONDS, "global cap incl setup")
    report["summary"] = {}
    for variant in VARIANTS:
        rows = [case[variant] for case in report["cases"]]
        pairs = [
            (row["correct"], case["adaptive"]["correct"])
            for row, case in zip(rows, report["cases"], strict=True)
        ]
        report["summary"][variant] = {
            "abstained": sum(r["abstained"] for r in rows),
            "correct": sum(x for x, _ in pairs),
            "adaptive_gains": pairs.count((False, True)),
            "adaptive_losses": pairs.count((True, False)),
            "both_miss": pairs.count((False, False)),
            "model_loads": sum(r["models"] for r in rows),
            "seconds": round(sum(r["seconds"] for r in rows), 3),
        }
    return report


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
