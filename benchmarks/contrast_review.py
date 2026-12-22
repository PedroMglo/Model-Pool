"""Bilingual diagnostic of retrieval, contradictions and irrelevant passages. Not a corpus score."""

import asyncio
import json
import tempfile
from pathlib import Path

from check import call, digest, require, server

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

# Controlled paraphrases and deliberately false counterclaims, written for this test.
PAIRS = [
    (
        "pt",
        "A eletricidade foi medida em Portugal.",
        "As medições de eletricidade foram feitas em Portugal.",
        "As medições de eletricidade não foram feitas em Portugal.",
    ),
    (
        "en",
        "The series measures electricity consumption in Portugal.",
        "The electricity consumption data were recorded in Portugal.",
        "Electricity consumption was not recorded in Portugal.",
    ),
    (
        "pt",
        "O ficheiro contém 370 clientes.",
        "O número de clientes no ficheiro é 370.",
        "O ficheiro tem apenas 12 clientes.",
    ),
    (
        "en",
        "The file contains 370 customers.",
        "There are 370 customers in the file.",
        "The file contains only twelve customers.",
    ),
]


async def review():
    report = {"engine": fingerprint(), "evaluator": digest(Path(__file__)), "cases": []}
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "source.txt"
        async with server() as (session, version):
            report["protocol"] = version
            for index, (language, claim, support, opposition) in enumerate(PAIRS):
                neutral = [
                    "A sensor measures the temperature of a machine.",
                    "O táxi percorreu a avenida.",
                ]
                for trial, paragraphs, expected in [
                    ("support", [support, *neutral], "entailment"),
                    ("conflict", [support, opposition, *neutral], "conflict"),
                    ("unrelated", neutral, "insufficient_evidence"),
                ]:
                    req = {
                        "schema_version": 1,
                        "capabilities": ["verify_claim"],
                        "language": language,
                        "inputs": {
                            "claim": claim,
                            "query": claim,
                            "evidence_mode": "contrast",
                        },
                        "policy": {
                            "max_steps": 4,
                            "max_mib": 5200,
                            "max_threads": 2,
                            "max_seconds": 90,
                        },
                    }
                    token = None
                    if trial == "conflict":
                        path.write_text(
                            "\n".join(
                                paragraphs
                                + [
                                    f"Sensor {i} reports a temperature reading."
                                    for i in range(16)
                                ]
                            )
                        )
                        token = grant(path)["file_ref"]
                        req["file_ref"] = token
                    else:
                        req["inputs"]["passages"] = paragraphs
                    try:
                        out = await call(session, "analyze", {"request": req})
                        if token:
                            require(token not in str(out), "Exposed grant")
                    finally:
                        if token:
                            revoke(token)
                    require(out["status"] in {"ok", "abstain"}, str(out.get("error")))
                    result = out["result"]
                    code = out.get("error", {}).get("code") or result.get("relation")
                    execution = out["execution"]
                    require(
                        execution["steps"].count("verify_claim") <= 1
                        and execution["generative_calls"] == 0,
                        "NLI batch",
                    )
                    report["cases"].append(
                        {
                            "id": index,
                            "language": language,
                            "case": trial,
                            "expected": expected,
                            "observed": code,
                            "correct": code == expected,
                            "execution": execution,
                            "reviews": result.get("reviews")
                            or out["errors"][0]["reviews"],
                        }
                    )
    return report


if __name__ == "__main__":
    print(json.dumps(asyncio.run(review()), indent=2))
