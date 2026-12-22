"""One redundant measurement on each Q02 balance, with and without a unit error."""

import asyncio
import json
import sys
import time
from fractions import Fraction
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install
from disconnected_trial import network
from matrix_proof import SOURCE, cases
from offline_trial import WHEEL
from olm_review import cli
from textscan_check import NETWORK

from model_pool_mcp.contracts import AskRequest
from model_pool_mcp.daily import ask
from model_pool_mcp.qualification import seal

POLICY = {
    "risk": "critical",
    "max_steps": 2,
    "max_mib": 1024,
    "max_threads": 1,
    "max_seconds": 30,
    "include_intermediate": True,
}


def audit(out, inputs, cells, conflict, old, inline=False):
    ex = out["execution"]
    require(
        ex["steps_used"] == 2
        and ex["models_loaded"] == ex["generative_calls"] == 0
        and ex["elapsed_ms"] <= 31000,
        "Costs",
    )
    if old and conflict:
        require(
            out["status"] == "abstain"
            and out["error"]["code"] == "unverified"
            and not any(
                out.get(k)
                for k in ("result", "operations", "result_evidence", "evidence")
            ),
            "Unverified",
        )
        return "abstain"
    require(
        out["status"] == "ok" and 0 < ex["peak_tree_rss_kib"] <= 1024 * 1024,
        "Execution",
    )
    source, proof = out["evidence"]
    result = out["result"]
    cert = result["verification"]
    method = "rational_contradiction" if conflict else "rational_substitution"
    require(
        out["result_evidence"] == {"linear": ["e0", "e1"]}
        and ex["steps"] == ["solve_linear"]
        and source["id"] == "e0"
        and source["capability"] == "solve_linear"
        and not source["depends_on"]
        and proof["id"] == "e1"
        and proof["depends_on"] == ["e0"]
        and proof["capability"] == method
        and proof["value"] == cert
        and cert["method"] == method
        and cert["verified"] is True
        and ex["critical_checks"]
        == [
            {
                "goal": "linear",
                "capability": "solve_linear",
                "method": method,
                "verified": True,
                "proposal_id": "e0",
                "verification_id": "e1",
            }
        ],
        "Trace",
    )
    if inline:
        require(
            cert["written_equations"] is True
            and result["variables"] == ["x", "y", "z"],
            "Written terms",
        )
    if conflict:
        require(
            result["consistent"] is False
            and result["solution"] == "EmptySet"
            and result["rational_values"] is None,
            "Wrong conflict",
        )
        require(
            cert["proof_rows"] == list(range(4)) and cert["proof_rhs"] == "1",
            "Expected all rows",
        )
        weights = list(map(Fraction, cert["proof_multipliers"]))
        require(len(weights) == 4 and all(weights), "Missing weight")
        # Sum the original equations column by column independently of the engine.
        columns = [*zip(*inputs["matrix"], strict=True), inputs["values"]]
        sums = [
            sum(w * x for w, x in zip(weights, col, strict=True)) for col in columns
        ]
        require(sums == [0, 0, 0, 1], "Invalid contradiction")
    else:
        require(
            result["consistent"] is True
            and result["rational_values"] == list(map(str, cells))
            and result["solution"] == "{" + str(cells) + "}",
            "Changed point",
        )
    return seal({k: v for k, v in cert.items() if k != "written_equations"})


async def run(tag):
    verify()
    wheel = HERE.parent / "artifacts/benchmarks/v1" / tag / "1/dist" / WHEEL
    sha = digest(wheel)
    require(check_install(wheel, sha) == 56 and network() == NETWORK, "Offline package")
    old = tag == "pairlimit"
    outcomes = {}
    problems = cases()
    async with server() as (session, version):
        for i, (_, args, cells) in enumerate(problems):
            events, alerts, cost, price = args
            for delta in (0, 1):
                observed = cells[0] + delta
                data = {
                    "matrix": [[1, 0, 1], [1, 1, 0], [0, 1, price], [1, 0, 0]],
                    "values": [events, alerts, cost, observed],
                }
                q = {
                    "capabilities": ["solve_linear"],
                    "inputs": data,
                    "policy": POLICY,
                    "allow_partial": True,
                }
                start = time.monotonic()
                preview = await call(session, "preview", {"request": q})
                require(
                    preview["status"] == "preview"
                    and preview["execution"]["steps_used"] == 0
                    and preview["planning"]["steps"]
                    == ["solve_linear", "rational_substitution"],
                    "Plan",
                )
                outs = {
                    "mcp": await call(session, "analyze", {"request": q}),
                    "cli": cli(q),
                }
                terms = f"x+z={events}; x+y={alerts}; y+{price}z={cost}; x={observed}"
                for lang, header in (
                    ("pt", "Resolve o sistema de equações"),
                    ("en", "Solve the linear system"),
                ):
                    outs[lang] = await call(
                        session,
                        "ask",
                        {
                            "instruction": header + ": " + terms,
                            "inputs": {},
                            "policy": POLICY,
                            "presentation": "diagnostic",
                        },
                    )
                require(time.monotonic() - start < 180, "Panel budget")
                checks = {
                    k: audit(out, data, cells, delta, old, k in ("pt", "en"))
                    for k, out in outs.items()
                }
                require(len(set(checks.values())) == 1, "Interface drift")
                if delta and not old:
                    require(
                        outs["pt"]["answer"] == "O sistema não tem solução."
                        and outs["en"]["answer"] == "The system has no solution.",
                        "Language",
                    )
                outcomes[f"{i}-{delta}"] = {
                    "proof": checks["mcp"],
                    "interfaces": list(outs),
                    "ms": [o["execution"]["elapsed_ms"] for o in outs.values()],
                }
    with patch(
        "model_pool_mcp.native.equations",
        return_value=(["x", "y"], [[1, 0], [0, 1]], [1, 1]),
    ):
        fault = ask(
            AskRequest(
                instruction="Solve: x+y=2, 2x+2y=4",
                inputs={},
                policy=POLICY,
                presentation="diagnostic",
            )
        )
    if old:
        require(
            fault["status"] == "ok" and fault["result"]["verification"]["verified"],
            "Baseline changed",
        )
    else:
        require(
            fault["status"] == "abstain"
            and fault["error"]["code"] == "verification_conflict"
            and not any(fault.get(k) for k in ("result", "operations", "evidence")),
            "Parse fault",
        )
    return {
        "wheel": sha,
        "adapter": digest(Path(__file__)),
        "suite": digest(HERE / "matrix_proof.py"),
        "source": digest(SOURCE),
        "partition": seal(problems),
        "protocol": version,
        "lock": LOCK,
        "isolation": NETWORK,
        "policy": POLICY,
        "outcomes": outcomes,
        "parse_fault": fault["status"],
    }


if __name__ == "__main__":
    require(sys.argv[1:] in (["pairlimit"], ["linproof"]), "Package")
    print(json.dumps(asyncio.run(run(sys.argv[1])), indent=2, sort_keys=True))
