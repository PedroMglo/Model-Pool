"""Check preflight only. Never replay a failed inference or read its answer."""

import asyncio
import json
from pathlib import Path

from check import HERE, call, digest, require, server, verify
from context_migration import check_install
from delivery import read
from disconnected_trial import network
from offline_trial import WHEEL
from textscan_check import NETWORK

from examples.claim_intake import prepare_claim_batches

BASE = HERE.parent / "artifacts/benchmarks/v1"
REPORT = HERE / "results/claim-intake.json"


def controls():
    small = {"claim": "C", "evidence": "E"}
    large = {"claim": "C" * 12000, "evidence": "E" * 12000}
    for size, limit, counts in ((65, 64, [64, 1]), (7, 3, [3, 3, 1]), (0, 4, [])):
        batches, invalid = prepare_claim_batches([small] * size, "en", max_steps=limit)
        require(
            not invalid and [len(ids) for ids, _ in batches] == counts, "Step partition"
        )
    batches, invalid = prepare_claim_batches([large] * 6, "pt")
    require(
        not invalid and [len(ids) for ids, _ in batches] == [5, 1],
        "Character partition",
    )
    bad = [
        {},
        None,
        small | {"claim": " "},
        small | {"evidence": 3},
        small | {"claim": "x" * 12001},
        small | {"label": "x"},
    ]
    require(
        prepare_claim_batches(bad, "pt") == ([], list(range(len(bad)))), "All invalid"
    )
    return {"mixed_rejections": len(bad), "step_boundaries": 3, "character_boundary": 1}


async def audit():
    verify()
    wheel = BASE / "pairnli/1/dist" / WHEEL
    sha = read(HERE / "results/source-pairnli.json")["wheel"]
    require(
        network() == NETWORK and check_install(wheel, sha) == 56, "Installed package"
    )
    spec = read(HERE / "inference-matched-sources.json")["pt"]
    source = BASE / "inference-matched/pt" / spec["file"]
    require(digest(source) == spec["sha256"], "Source identity")
    records = []
    with source.open() as stream:
        for line in stream:
            row = json.loads(line)
            records.append({"claim": row["hypothesis"], "evidence": row["premise"]})
    requests, rejected = prepare_claim_batches(records, "pt")
    require(
        len(records) == 9815 and rejected == [14, 1065, 4300, 5596, 7459],
        "Fault inventory",
    )
    indices = []
    async with server() as (session, version):
        for ids, request in requests:
            require(
                request["inputs"]["claim_pairs"] == [records[i] for i in ids],
                "Source map",
            )
            result = await call(session, "preview", {"request": request})
            ex = result["execution"]
            require(
                result["status"] == "preview"
                and not ex["steps_used"]
                and not ex["models_loaded"]
                and not ex["generative_calls"]
                and result["planning"]["cost_review"]["required_steps"] == len(ids)
                and result["planning"]["claim_pair_count"] == len(ids),
                "Preview",
            )
            indices.extend(ids)
    require(
        indices == [i for i in range(len(records)) if i not in rejected], "Identity"
    )
    return {
        "wheel": sha,
        "adapter": digest(Path(__file__)),
        "consumer": digest(HERE.parent / "examples/claim_intake.py"),
        "protocol": version,
        "network": NETWORK,
        "source": digest(source),
        "total": len(records),
        "invalid": len(rejected),
        "eligible": len(indices),
        "previews": len(requests),
        "controls": controls(),
        "scope": "Separate empty-store preflight only. No inference, token-length guarantee, corrected verdicts or change to the frozen denominator.",
    }


if __name__ == "__main__":
    result = asyncio.run(audit())
    if REPORT.exists():
        require(result == read(REPORT), "Receipt changed")
    else:
        with REPORT.open("x") as stream:
            print(json.dumps(result, indent=2), file=stream)
    print(result["eligible"], result["invalid"], result["previews"])
