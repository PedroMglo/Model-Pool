"""Known synthetic challenge. Compare claim policies at the same three-step cap."""

import asyncio
import json
from pathlib import Path

from check import call, digest, require, server, verify
from claimpath_check import BASE, MATRIX, NETWORK, TEXT, WHEEL
from delivery import read
from disconnected_trial import network

SAMPLES = {
    "pt": (
        "O comboio não parte ao meio-dia.",
        "O comboio tem uma carruagem azul.",
        "A composição ferroviária sai às doze horas do dia.",
        "A biblioteca abre aos sábados.",
    ),
    "en": (
        "The train does not leave at noon.",
        "The train has a blue carriage.",
        "The railway service departs at twelve in the afternoon.",
        "The library opens on Saturdays.",
    ),
}


def panel(lang):
    fact, question, unrelated = TEXT[lang]
    denial, near, equivalent, distractor = SAMPLES[lang]
    for case, passages, label in [
        ("unrelated", [unrelated, unrelated + " 42"], "neutral"),
        ("different_topic", [distractor, unrelated], "neutral"),
        ("different_property", [near, distractor], "neutral"),
        ("verbatim", [fact, unrelated], "entailment"),
        ("paraphrase", [distractor, equivalent], "entailment"),
        ("denial", [unrelated, denial], "contradiction"),
        ("conflict", [fact, denial], "abstain"),
    ]:
        yield case, {"claim": fact, "query": question, "passages": passages}, label


async def run():
    from context_migration import check_install

    verify()
    wheel = BASE / "claimpath/1/dist" / WHEEL
    sha = read(MATRIX)["wheel"]
    require(
        network() == NETWORK and check_install(wheel, sha) == 56, "Offline installation"
    )
    policy = {"max_steps": 3, "max_seconds": 60, "max_threads": 1}
    rows = []
    async with server() as (session, version):
        for lang in TEXT:
            for i, (case, data, expected) in enumerate(panel(lang)):
                for mode in (
                    ["adaptive", "contrast"] if i % 2 == 0 else ["contrast", "adaptive"]
                ):
                    q = {
                        "language": lang,
                        "capabilities": ["verify_claim"],
                        "inputs": {**data, "evidence_mode": mode},
                        "policy": policy,
                    }
                    out = await call(session, "analyze", {"request": q})
                    ex = out["execution"]
                    require(
                        out["status"] in ("ok", "abstain")
                        and not ex["generative_calls"]
                        and ex["steps_used"] <= 3,
                        "Execution",
                    )
                    proposal = out.get("result", {}).get("relation")
                    if out["status"] == "abstain":
                        require(not proposal, "Unexpected proposal")
                        answer = "abstain"
                    else:
                        require(
                            proposal in ("entailment", "neutral", "contradiction"),
                            "Missing proposal",
                        )
                        answer = proposal
                    rows.append(
                        {
                            "language": lang,
                            "case": case,
                            "mode": mode,
                            "expected": expected,
                            "answer": answer,
                            "reason": out.get("error", {}).get("code"),
                            "steps": ex["steps"],
                            "loads": ex["models_loaded"],
                        }
                    )
    totals = {}
    for mode in ("adaptive", "contrast"):
        group = [r for r in rows if r["mode"] == mode]
        accepted = [r for r in group if r["answer"] != "abstain"]
        require(len(group) == 14, "Panel size")
        totals[mode] = {
            "n": len(group),
            "accepted": len(accepted),
            "correct_accepted": sum(r["expected"] == r["answer"] for r in accepted),
            "correct_abstentions": sum(
                r["expected"] == r["answer"] == "abstain" for r in group
            ),
            "loads": sum(r["loads"] for r in group),
        }
    return {
        "scope": "Synthetic diagnostic on known examples, no qualification. Neutral is a decision. Conflict requires abstention.",
        "adapter": digest(Path(__file__)),
        "fixtures": digest(Path(__file__).with_name("claimpath_check.py")),
        "wheel": sha,
        "protocol": version,
        "isolation": network(),
        "policy": policy,
        "summary": totals,
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
