"""Join batch-local diagnostics to source rows across two full batches and a tail."""

import asyncio
import json
from pathlib import Path

from check import HERE, call, digest, require, server, verify
from context_migration import check_install
from delivery import read
from disconnected_trial import network
from offline_trial import WHEEL
from pairlimit_check import BASE, LANG, MODEL, NETWORK, REV, SOURCE

from examples.claim_intake import prepare_claim_batches

EMPTY = [0, 3, 41, 66, 104]
LONG = [1, 25, 67, 68, 107, 132]


async def exercise(session, lang, word):
    rows = [
        {
            "evidence": "" if i in EMPTY else word * (510 if i in LONG else 1),
            "claim": str(i),
        }
        for i in range(135)
    ]
    groups, invalid = prepare_claim_batches(rows, lang)
    require(
        invalid == EMPTY and [len(ids) for ids, _ in groups] == [64, 64, 2], "Intake"
    )
    received = []
    review = []
    held = []
    returned = []
    local_positions = []
    for ids, request in groups:
        received.extend(ids)
        require(
            request["inputs"]["claim_pairs"] == [rows[i] for i in ids], "Source row"
        )
        request["policy"].update(max_threads=1, max_mib=3072, max_seconds=60)
        response = await call(session, "analyze", {"request": request})
        cost = response["execution"]
        require(
            cost["steps_used"] == len(ids) and cost["generative_calls"] == 0, "Charge"
        )
        if len(ids) == 64:
            diag = cost["claim_preflight"]
            positions = diag["rejected_indices"]
            require(
                response["status"] == "error"
                and response["error"]["code"] == "token_limit"
                and not any(
                    response.get(key)
                    for key in ("operations", "evidence", "result", "result_evidence")
                )
                and word * 3 not in str(response)
                and cost["models_loaded"] == 0
                and diag["provider"] == MODEL
                and diag["revision"] == REV
                and all(type(i) is int for i in positions)
                and positions == [j for j, i in enumerate(ids) if i in LONG],
                "Overflow or disclosure",
            )
            local_positions.append(positions)
            review.extend(ids[j] for j in positions)
            held.extend(i for j, i in enumerate(ids) if j not in positions)
        else:
            require(response["status"] == "ok" and cost["models_loaded"] == 1, "Tail")
            returned.extend(ids[r["index"]] for r in response["result"]["relations"])
    require(
        sorted(received + invalid) == list(range(len(rows)))
        and review == LONG
        and returned == [133, 134]
        and sorted(invalid + review + held + returned) == list(range(len(rows))),
        "Dropped or reassigned rows",
    )
    return {
        "rows": len(rows),
        "structural": invalid,
        "local": local_positions,
        "over_limit": review,
        "held_without_prediction": len(held),
        "returned": returned,
        "reserved_steps": len(received),
        "loads": 1,
    }


async def main():
    verify()
    wheel = BASE / "pairlimit/1/dist" / WHEEL
    sha = read(SOURCE)["wheel"]
    require(
        network() == NETWORK and check_install(wheel, sha) == 56, "Installed package"
    )
    async with server() as (session, version):
        outcomes = {
            lang: await exercise(session, lang, word)
            for lang, (word, _) in LANG.items()
        }
    return {
        "wheel": sha,
        "adapter": digest(Path(__file__)),
        "fixture": digest(HERE / "pairlimit_check.py"),
        "consumer": digest(HERE.parent / "examples/claim_intake.py"),
        "protocol": version,
        "isolation": NETWORK,
        "synthetic": outcomes,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(main()), indent=2))
