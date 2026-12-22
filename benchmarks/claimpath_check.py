"""Paired offline MCP regression for adaptive claim admission and evidence delivery."""

import argparse
import asyncio
import json
import tempfile
from pathlib import Path

from check import HERE, call, digest, require, server, verify
from delivery import read
from disconnected_trial import network
from offline_trial import WHEEL
from textscan_check import NETWORK, RESULTS, verify_package

MATRIX = RESULTS / "reuse-claimpath.json"
SOURCE = RESULTS / "source-claimpath.json"
PREVIOUS = RESULTS / "source-roworder.json"
BASE = HERE.parent / "artifacts/benchmarks/v1"
TRIALS = {name: RESULTS / f"claim-{name}.json" for name in ("roworder", "claimpath")}
TEXT = {
    "pt": (
        "O comboio parte ao meio-dia.",
        "A que horas parte o comboio?",
        "A rua está fechada.",
    ),
    "en": (
        "The train leaves at noon.",
        "When does the train leave?",
        "The street is closed.",
    ),
}
CASES = {
    "short": (1, []),
    "excluded": (3, ["nli-minilm"]),
    "no_ranker": (3, ["mmarco-minilm"]),
    "long": (2, []),
    "separate": (3, ["nli-minilm"]),
    "supported": (2, []),
    "unrelated": (2, []),
}


async def audit(name):
    from context_migration import check_install

    from model_pool_mcp.references import grant, revoke

    verify()
    wheel = BASE / name / "1/dist" / WHEEL
    sha = digest(wheel)
    require(
        check_install(wheel, sha) == 56 and network() == NETWORK, "Installed package"
    )
    rows = {}
    async with server() as (session, version):
        with tempfile.TemporaryDirectory() as tmp:
            for language, (fact, question, unrelated) in TEXT.items():
                source = Path(tmp) / (language + ".txt")
                source.write_text(
                    "\n".join([fact] + [f"{i} {unrelated}" for i in range(16)])
                )
                token = grant(source)["file_ref"]
                try:
                    for case, (steps, denied) in CASES.items():
                        inputs = {"claim": fact, "query": question}
                        q = {
                            "capabilities": (["rerank"] if case == "separate" else [])
                            + ["verify_claim"],
                            "language": language,
                            "inputs": inputs,
                            "allow_partial": True,
                            "policy": {
                                "max_steps": steps,
                                "exclude_models": denied,
                                "max_threads": 1,
                                "max_seconds": 60,
                                "include_intermediate": True,
                            },
                        }
                        if case == "long":
                            q["file_ref"] = token
                        else:
                            inputs["passages"] = (
                                [fact, unrelated]
                                if case != "unrelated"
                                else [unrelated, unrelated + " 42"]
                            )
                        args = {"request": q}
                        plan = await call(session, "preview", args)
                        require(
                            plan["status"] == "preview"
                            and not plan["execution"]["steps"]
                            and not plan["execution"]["models_loaded"],
                            "Preview started work",
                        )
                        out = await call(session, "analyze", args)
                        ex = out["execution"]
                        require(
                            not ex["generative_calls"]
                            and ex["steps_used"] <= steps
                            and token not in str(out),
                            "Limits",
                        )
                        result = out.get("result", {})
                        rows[f"{language}-{case}"] = {
                            "status": out["status"],
                            "errors": [e["code"] for e in out.get("errors", [])],
                            "steps": ex["steps"],
                            "loads": ex["models_loaded"],
                            "operations": [
                                op["capability"] for op in out.get("operations", [])
                            ],
                            "evidence": len(out.get("evidence", [])),
                            "outputs": sorted(out.get("result_evidence", {})),
                            "relation": result.get("relation"),
                            "first": result.get("passage_index"),
                            "ranked": [p["index"] for p in result.get("ranking", [])],
                        }
                        if name == "claimpath" and out["status"] == "error":
                            require(
                                not result
                                and not any(
                                    t in str(out) for t in (fact, unrelated, question)
                                ),
                                "Unfinished answer",
                            )
                finally:
                    revoke(token)
    return {
        "wheel": sha,
        "adapter": digest(Path(__file__)),
        "protocol": version,
        "isolation": network(),
        "outcomes": rows,
    }


def validate(rows, old):
    require(
        set(rows) == {f"{lang}-{case}" for lang in TEXT for case in CASES},
        "Case coverage",
    )
    for lang in TEXT:
        for case in CASES:
            row = rows[f"{lang}-{case}"]
            ranking = ["rerank"]
            pair = ranking + ["verify_claim"]
            steps, ops, outputs, ranked = [], [], [], []
            status, errors, relation, first = "error", ["step_budget"], None, None
            evidence = 0
            if case in ("excluded", "no_ranker", "separate"):
                errors = ["model_excluded"]
            if case == "separate":
                status = "partial"
                steps = pair if old else ranking
                ops = outputs = ranking
                ranked = [0, 1]
            elif case == "supported" or (case == "unrelated" and lang == "pt"):
                # Pin the known false positive separately. It is not a correct decision.
                status, errors, relation, first = (
                    "ok",
                    [],
                    "entailment",
                    int(case == "unrelated"),
                )
                steps = ops = pair
                outputs = ["verify"]
            elif case == "unrelated":
                steps = pair
                if old:
                    ops = pair
            elif old:
                if case == "long":
                    steps = ops = ["embed", "rerank"]
                    evidence = 1
                elif case == "no_ranker":
                    steps = ranking
                else:
                    steps = pair if case == "excluded" else ranking
                    ops = ranking
            loads = len(steps) - int(
                old and case in ("excluded", "no_ranker", "separate")
            )
            require(
                row
                == {
                    "status": status,
                    "errors": errors,
                    "steps": steps,
                    "loads": loads,
                    "operations": ops,
                    "evidence": evidence + len(ops),
                    "outputs": outputs,
                    "relation": relation,
                    "first": first,
                    "ranked": ranked,
                },
                f"Claim outcome {lang}-{case}",
            )


def check(wheel=None):
    verify()
    old, new = map(read, TRIALS.values())
    for trial, receipt in ((old, read(PREVIOUS)), (new, read(MATRIX))):
        require(
            trial["adapter"] == digest(Path(__file__))
            and trial["isolation"] == NETWORK
            and trial["wheel"] == receipt["wheel"]
            and trial["protocol"] == new["protocol"],
            "Claim trial identity",
        )
        validate(trial["outcomes"], trial is old)
    return verify_package(
        wheel, MATRIX, PREVIOUS, new["protocol"], 644, ["daily.py", "search.py"]
    ) | {
        "claim_adapter": digest(Path(__file__)),
        "trials": {k: digest(v) for k, v in TRIALS.items()},
        "known_errors": ["pt-unrelated"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", choices=TRIALS)
    parser.add_argument("--wheel", type=Path)
    parser.add_argument("--create", action="store_true")
    args = parser.parse_args()
    if args.audit:
        print(json.dumps(asyncio.run(audit(args.audit)), indent=2))
    else:
        require(not args.create or args.wheel, "Expected candidate wheel")
        receipt = check(args.wheel)
        if args.create:
            print(json.dumps(receipt, indent=2))
        else:
            require(receipt == read(SOURCE), "Receipt changed")
            print("Verified", receipt["wheel"])
