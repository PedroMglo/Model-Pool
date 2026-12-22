"""Compare CSV and TSV order on two installed wheels and verify the new package."""

import argparse
import asyncio
import json
import tempfile
from collections import Counter
from pathlib import Path

from check import HERE, call, digest, require, server, verify
from delivery import read
from disconnected_trial import network
from offline_trial import WHEEL
from textscan_check import NETWORK, RESULTS, verify_package

MATRIX = RESULTS / "reuse-roworder.json"
SOURCE = RESULTS / "source-roworder.json"
PREVIOUS = RESULTS / "source-textscan.json"
BASE = HERE.parent / "artifacts/benchmarks/v1"
TRIALS = {name: RESULTS / f"sort-{name}.json" for name in ("textscan", "roworder")}
CASES = {
    "expanded": [
        "Sort rows by price",
        "Sort the rows by price",
        "Ordena linhas por preço",
        "Ordena as linhas por preço",
    ],
    "short": ["Sort by price", "Ordena por preço"],
    "literal": ["Sort by rows", "Ordena por linhas"],
    "missing": ["Sort rows by unknown", "Ordena linhas por falta"],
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
    counts = {k: Counter() for k in CASES}
    async with server() as (session, version):
        with tempfile.TemporaryDirectory() as tmp:
            for ext, sep in (("csv", ","), ("tsv", "\t")):
                for collision in (False, True):
                    source = Path(tmp) / ("sort." + ext)
                    headers = ["price", "preço"] + (
                        ["rows", "linhas"] if collision else []
                    )
                    records = [(12, 12, 1, 1), (2, 2, 2, 2), (7, 7, 3, 3), (2, 2, 4, 4)]
                    lines = [sep.join(headers)] + [
                        sep.join(map(str, r[: len(headers)])) for r in records
                    ]
                    source.write_text("\r\n".join(lines), encoding="utf-8")
                    token = grant(source)["file_ref"]
                    try:
                        for family, prompts in CASES.items():
                            if family == "literal" and not collision:
                                continue
                            for prompt in prompts:
                                en = prompt.startswith("Sort")
                                for reverse in (False, True):
                                    suffix = (
                                        (" descending" if en else " decrescente")
                                        if reverse
                                        else ""
                                    )
                                    args = {
                                        "request": {
                                            "prompt": prompt + suffix,
                                            "capabilities": ["rows"],
                                            "file_ref": token,
                                            "inputs": {},
                                            "policy": {
                                                "max_steps": 1,
                                                "max_threads": 1,
                                                "max_seconds": 10,
                                            },
                                        }
                                    }
                                    preview = await call(session, "preview", args)
                                    require(
                                        preview["status"] == "preview"
                                        and not preview["execution"]["steps"],
                                        "Preview",
                                    )
                                    out = await call(session, "analyze", args)
                                    ex = out["execution"]
                                    require(
                                        not ex["models_loaded"]
                                        and not ex["generative_calls"]
                                        and token not in json.dumps(out),
                                        "Exposure",
                                    )
                                    if out["status"] == "error":
                                        require(
                                            out["error"]["code"] == "column"
                                            and "result" not in out,
                                            "Unexpected refusal",
                                        )
                                        key = "refused"
                                    else:
                                        require(
                                            out["status"] == "ok"
                                            and out["result_evidence"],
                                            "Answer",
                                        )
                                        expected = sorted(
                                            range(1, 5),
                                            key=lambda i: records[i - 1][
                                                2 if family == "literal" else 0
                                            ],
                                            reverse=reverse,
                                        )
                                        payload = out["result"]
                                        correct = (
                                            family != "missing"
                                            and payload["records"] == expected
                                            and payload["rows"]
                                            == [
                                                dict(
                                                    zip(
                                                        headers,
                                                        map(str, records[i - 1]),
                                                    )
                                                )
                                                for i in expected
                                            ]
                                        )
                                        key = "correct" if correct else "wrong"
                                    counts[family][key] += 1
                    finally:
                        revoke(token)
    return {
        "wheel": sha,
        "adapter": digest(Path(__file__)),
        "protocol": version,
        "isolation": network(),
        "outcomes": counts,
    }


def check(wheel=None):
    verify()
    old, new = map(read, TRIALS.values())
    for trial, receipt in ((old, read(PREVIOUS)), (new, read(MATRIX))):
        require(
            trial["adapter"] == digest(Path(__file__))
            and trial["isolation"] == NETWORK
            and trial["wheel"] == receipt["wheel"]
            and trial["protocol"] == new["protocol"],
            "Sort trial identity",
        )
    for trial in (old, new):
        require(
            trial["outcomes"]["short"] == {"correct": 16}
            and trial["outcomes"]["literal"] == {"correct": 8},
            "Header regression",
        )
    require(
        new["outcomes"]["expanded"] == {"correct": 32}
        and new["outcomes"]["missing"] == {"refused": 16},
        "Wrong sorted rows",
    )
    require(
        old["outcomes"]["expanded"] == {"wrong": 8, "refused": 24}
        and old["outcomes"]["missing"] == {"wrong": 8, "refused": 8},
        "Baseline ordering",
    )
    return verify_package(
        wheel, MATRIX, PREVIOUS, new["protocol"], 637, ["native.py"]
    ) | {
        "sort_adapter": digest(Path(__file__)),
        "trials": {k: digest(v) for k, v in TRIALS.items()},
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
