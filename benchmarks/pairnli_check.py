"""Confirm single and batched claim parity on the installed candidate."""

import argparse
import asyncio
import json
from pathlib import Path

from check import HERE, call, digest, require, server, verify
from delivery import read
from disconnected_trial import network
from offline_trial import WHEEL
from textscan_check import NETWORK, RESULTS, verify_package

MATRIX = RESULTS / "reuse-pairnli.json"
SOURCE = RESULTS / "source-pairnli.json"
PREVIOUS = RESULTS / "source-claimpath.json"
REPORT = RESULTS / "pairnli-parity.json"
CHANGES = [
    "contracts.py",
    "daily.py",
    "decisions.py",
    "families.py",
    "graph.py",
    "presentation.py",
    "search.py",
    "worker.py",
]
FIXTURES = {
    "en": ("The boat is anchored.", "The boat is not anchored.", "The lamps are cold."),
    "pt": (
        "O barco está ancorado.",
        "O barco não está ancorado.",
        "As lâmpadas estão frias.",
    ),
}
PROMPTS = {"pt": "Verifica estas afirmações", "en": "Verify these claims"}


async def audit():
    from context_migration import check_install, cli

    from model_pool_mcp.qualification import seal

    archive = HERE.parent / "artifacts/benchmarks/v1/pairnli/1/dist" / WHEEL
    sha = digest(archive)
    require(
        check_install(archive, sha) == 56 and network() == NETWORK, "Offline candidate"
    )
    items = {}
    async with server() as (session, version):
        for lang, (a, b, c) in FIXTURES.items():
            pairs = [
                {"claim": claim, "evidence": evidence}
                for claim, evidence in ((a, a), (b, a), (a, c), (c, a))
            ]
            q = {
                "inputs": {"claim_pairs": pairs},
                "policy": {
                    "max_steps": 4,
                    "max_threads": 1,
                    "include_intermediate": True,
                },
                "capabilities": ["verify_claim"],
                "language": lang,
            }
            plan = await call(session, "preview", {"request": q})
            require(
                plan["planning"]["cost_review"]["required_steps"] == 4
                and not plan["execution"]["models_loaded"],
                "Preview",
            )
            expected = []
            for pair in pairs:
                out = await call(session, "analyze", {"request": q | {"inputs": pair}})
                require(
                    out["status"] == "ok" and out["execution"]["models_loaded"] == 1,
                    "Single claim",
                )
                expected.append({k: out["result"][k] for k in ("scores", "relation")})
            for channel, out in [
                ("analyze", await call(session, "analyze", {"request": q})),
                ("cli", cli("analyze", q)),
                (
                    "ask",
                    await call(
                        session,
                        "ask",
                        {
                            "instruction": PROMPTS[lang],
                            "inputs": q["inputs"],
                            "presentation": "diagnostic",
                            "policy": q["policy"],
                        },
                    ),
                ),
            ]:
                ex = out["execution"]
                require(
                    out["status"] == "ok"
                    and ex["models_loaded"] == 1
                    and ex["steps_used"] == 4
                    and not ex["generative_calls"]
                    and out["evidence"][0]["location"]
                    == {"pair_indices": [0, 1, 2, 3]},
                    "Batch",
                )
                actual = out["result"]["relations"]
                require(
                    actual == [{"index": i, **row} for i, row in enumerate(expected)],
                    "Single vs batch",
                )
                require(all(s not in str(out) for s in (a, b, c)), "Input echo")
                items[lang + "-" + channel] = seal(actual)
            for name, policy, code in [
                ("budget", {"max_steps": 3}, "step_budget"),
                ("excluded", {"exclude": ["verify_claim"]}, "excluded"),
                (
                    "critical",
                    {"risk": "critical"},
                    "independent_verification_unavailable",
                ),
            ]:
                out = await call(
                    session, "analyze", {"request": q | {"policy": policy}}
                )
                require(
                    out["error"]["code"] == code
                    and not out["execution"]["models_loaded"]
                    and not out.get("result"),
                    "Preflight",
                )
                items[lang + "-" + name] = code
            bad = [pairs[0], {"claim": a, "evidence": "boat " * 900}]
            out = await call(
                session,
                "analyze",
                {
                    "request": q
                    | {"inputs": {"claim_pairs": bad}, "allow_partial": True}
                },
            )
            require(
                out["error"]["code"] == "token_limit"
                and not any(out.get(k) for k in ("result", "operations", "evidence")),
                "Prefix",
            )
            items[lang + "-overflow"] = "token_limit"
    return {
        "wheel": sha,
        "adapter": digest(Path(__file__)),
        "protocol": version,
        "isolation": network(),
        "outcomes": items,
    }


def check(wheel=None):
    verify()
    trial = read(REPORT)
    require(
        trial["adapter"] == digest(Path(__file__))
        and trial["isolation"] == NETWORK
        and trial["wheel"] == read(MATRIX)["wheel"],
        "Trial",
    )
    outcomes = trial["outcomes"]
    require(len(outcomes) == 14, "Trial scope")
    for lang in FIXTURES:
        a = outcomes[lang + "-analyze"]
        require(
            a == outcomes[lang + "-cli"] == outcomes[lang + "-ask"] and len(a) == 64,
            "Batch parity",
        )
        for key, code in (
            ("overflow", "token_limit"),
            ("critical", "independent_verification_unavailable"),
            ("budget", "step_budget"),
            ("excluded", "excluded"),
        ):
            require(outcomes[lang + "-" + key] == code, "Batch refusal")
    return verify_package(wheel, MATRIX, PREVIOUS, trial["protocol"], 651, CHANGES) | {
        "parity": digest(REPORT),
        "parity_adapter": digest(Path(__file__)),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", action="store_true")
    parser.add_argument("--create", action="store_true")
    parser.add_argument("--wheel", type=Path)
    args = parser.parse_args()
    if args.audit:
        print(json.dumps(asyncio.run(audit()), indent=2))
    else:
        require(not args.create or args.wheel, "Expected candidate wheel")
        receipt = check(args.wheel)
        if args.create:
            print(json.dumps(receipt, indent=2))
        else:
            require(receipt == read(SOURCE), "Receipt changed")
            print("Verified", receipt["wheel"])
