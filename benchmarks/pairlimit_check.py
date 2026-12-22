"""Paired tokenizer limits on installed packages, strict, partial, diagnostic and CLI."""

import argparse
import asyncio
import json
import subprocess
import sys
from pathlib import Path
from statistics import median

from check import HERE, call, digest, require, server, verify
from delivery import read
from disconnected_trial import network
from offline_trial import WHEEL
from textscan_check import NETWORK, RESULTS, verify_package

BASE = HERE.parent / "artifacts/benchmarks/v1"
MATRIX = RESULTS / "reuse-pairlimit.json"
SOURCE = RESULTS / "source-pairlimit.json"
PREVIOUS = RESULTS / "source-pairnli.json"
TRIALS = {name: RESULTS / f"limits-{name}.json" for name in ("pairnli", "pairlimit")}
PILOT = HERE / "archive/pairlimit_pilot.py.txt"
REPEAT = {name: RESULTS / f"reverse-{name}.json" for name in TRIALS}
REPORT = REPEAT["pairlimit"]
CASES = {
    "edges": [511, 512, 512],
    "first": [513, 511, 512],
    "partial": [511, 513, 512],
    "ask": [511, 512, 513],
    "cli": [513, 512, 514],
    "many": [511, 513, 514, 512, 513],
}
LANG = {
    "en": ("boat ", "Verify these claims"),
    "pt": ("carro ", "Verifica estas afirmações"),
}
MODEL = "nli-minilm"
REV = "0a71e92a985b6e1ad1828cf67ce9c459639c1dca"


def cli(q):
    p = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        text=True,
        input=json.dumps(q),
        capture_output=True,
        check=False,
        timeout=60,
    )
    require(p.returncode == 1, "Expected CLI refusal")
    return json.loads(p.stdout)


async def trial(name):
    from context_migration import check_install
    from tokenizers import Tokenizer

    from model_pool_mcp.catalog import root
    from model_pool_mcp.provision import verify_artifacts
    from model_pool_mcp.qualification import seal

    verify()
    archive = BASE / name / "1/dist" / WHEEL
    sha = digest(archive)
    require(
        check_install(archive, sha) == 56 and network() == NETWORK, "Installed package"
    )
    model = verify_artifacts(MODEL)
    require(model["status"] == "ok" and model["revision"] == REV, "Claim provider")
    tokenizer = Tokenizer.from_file(
        str(root() / "models" / MODEL / "snapshot/onnx/tokenizer.json")
    )
    tokenizer.no_padding()
    tokenizer.no_truncation()
    outcomes = {}
    async with server() as (session, version):
        for lang, (word, prompt) in LANG.items():
            for case, lengths in CASES.items():
                pairs = [{"claim": "X", "evidence": word * (k - 5)} for k in lengths]
                require(
                    [
                        len(tokenizer.encode(p["evidence"], p["claim"]).ids)
                        for p in pairs
                    ]
                    == lengths,
                    "Token boundary",
                )
                req = {
                    "inputs": {"claim_pairs": pairs},
                    "language": lang,
                    "capabilities": ["verify_claim"],
                    "allow_partial": case == "partial",
                    "policy": {
                        "max_steps": len(pairs),
                        "max_threads": 1,
                        "max_seconds": 60,
                        "max_mib": 3072,
                        "include_intermediate": True,
                    },
                }
                preview = await call(session, "preview", {"request": req})
                require(
                    preview["status"] == "preview"
                    and preview["planning"]["cost_review"]["required_steps"]
                    == len(pairs)
                    and preview["execution"]["steps_used"] == 0
                    and preview["execution"]["models_loaded"] == 0,
                    "Preview",
                )
                if case == "ask":
                    out = await call(
                        session,
                        "ask",
                        {
                            "instruction": prompt,
                            "inputs": req["inputs"],
                            "policy": req["policy"],
                            "presentation": "diagnostic",
                        },
                    )
                elif case == "cli":
                    out = cli(req)
                else:
                    out = await call(session, "analyze", {"request": req})
                ex = out["execution"]
                require(
                    not ex["generative_calls"] and word * 3 not in str(out),
                    "Unsafe output",
                )
                if case == "edges":
                    relations = out["result"]["relations"]
                    require(
                        [r["index"] for r in relations] == [0, 1, 2]
                        and relations[1]["scores"] == relations[2]["scores"]
                        and out["evidence"][0]["location"]
                        == {"pair_indices": [0, 1, 2]},
                        "Order or duplicate result",
                    )
                    signature = seal(relations)
                else:
                    require(
                        not any(
                            out.get(k)
                            for k in (
                                "operations",
                                "evidence",
                                "result",
                                "result_evidence",
                            )
                        )
                        and out["failure_trace"]["worker_attempts"] == 1
                        and out["failure_trace"]["charged_steps"]
                        == ["verify_claim"] * len(pairs),
                        "Partial result",
                    )
                    signature = None
                outcomes[f"{lang}-{case}"] = {
                    "status": out["status"],
                    "error": out.get("error", {}).get("code"),
                    "predictions": signature,
                    "loads": ex["models_loaded"],
                    "steps": ex["steps_used"],
                    "ms": ex["elapsed_ms"],
                    "peak_kib": ex.get("peak_tree_rss_kib"),
                    "claim_preflight": ex.get("claim_preflight"),
                }
    return {
        "wheel": sha,
        "adapter": digest(Path(__file__)),
        "protocol": version,
        "isolation": network(),
        "model": MODEL,
        "revision": REV,
        "outcomes": outcomes,
    }


def validate(record, old):
    rows = record["outcomes"]
    require(
        set(rows) == {f"{lang}-{case}" for lang in LANG for case in CASES},
        "Trial population",
    )
    for lang in LANG:
        for case, lengths in CASES.items():
            r = rows[lang + "-" + case]
            require(
                set(r)
                == {
                    "loads",
                    "ms",
                    "peak_kib",
                    "predictions",
                    "claim_preflight",
                    "status",
                    "error",
                    "steps",
                },
                "Response keys",
            )
            require(r["steps"] == len(lengths) and 0 < r["ms"] <= 65000, "Budget")
            if case == "edges":
                require(
                    r["status"] == "ok"
                    and not r["error"]
                    and len(r["predictions"]) == 64
                    and r["loads"] == 1
                    and r["peak_kib"] > 0
                    and r["claim_preflight"] is None,
                    "Lost valid pairs",
                )
                continue
            require(
                r["status"] == ("abstain" if case == "ask" else "error")
                and r["error"] == "token_limit"
                and r["predictions"] is None,
                "Refusal",
            )
            detail = r["claim_preflight"]
            if old:
                require(r["loads"] is None and not detail, "Previous accounting")
            else:
                require(
                    r["loads"] == 0
                    and 0 < r["peak_kib"] <= 3072 * 1024
                    and isinstance(detail, dict)
                    and set(detail)
                    == {"provider", "revision", "elapsed_ms", "rejected_indices"}
                    and detail["provider"] == MODEL
                    and detail["revision"] == REV
                    and 0 <= detail["elapsed_ms"] <= r["ms"]
                    and detail["rejected_indices"]
                    == [i for i, n in enumerate(lengths) if n > 512],
                    "Token limit accounting",
                )
    return median(r["ms"] for r in rows.values() if r["error"])


def check(wheel=None):
    verify()
    medians = {}
    predictions = {}
    for label, paths, adapter in (
        ("pilot", TRIALS, PILOT),
        ("reverse", REPEAT, Path(__file__)),
    ):
        old, new = map(read, paths.values())
        for report, source in ((old, read(PREVIOUS)), (new, read(MATRIX))):
            require(
                report["adapter"] == digest(adapter)
                and report["isolation"] == NETWORK
                and report["wheel"] == source["wheel"]
                and report["model"] == MODEL
                and report["revision"] == REV
                and report["protocol"] == "2025-11-25",
                "Trial identity",
            )
        medians[label] = [validate(old, True), validate(new, False)]
        for lang in LANG:
            key = lang + "-edges"
            require(
                predictions.setdefault(lang, old["outcomes"][key]["predictions"])
                == old["outcomes"][key]["predictions"]
                == new["outcomes"][key]["predictions"],
                "Changed predictions",
            )
    return verify_package(
        wheel,
        MATRIX,
        PREVIOUS,
        new["protocol"],
        657,
        [
            "daily.py",
            "errors.py",
            "graph.py",
            "onnx_adapter.py",
            "service.py",
            "worker.py",
        ],
    ) | {
        "trials": {p.stem: digest(p) for p in (*TRIALS.values(), *REPEAT.values())},
        "pilot": digest(PILOT),
        "token_check": digest(Path(__file__)),
        "median_refusal_ms": medians,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audit", choices=TRIALS)
    parser.add_argument("--create", action="store_true")
    parser.add_argument("--wheel", type=Path)
    args = parser.parse_args()
    if args.audit:
        result = asyncio.run(trial(args.audit))
        validate(result, args.audit == "pairnli")
        print(json.dumps(result, indent=2))
    else:
        require(not args.create or args.wheel, "Expected candidate wheel")
        receipt = check(args.wheel)
        if args.create:
            print(json.dumps(receipt, indent=2))
        else:
            require(receipt == read(SOURCE), "Receipt changed")
            print("Verified", receipt["wheel"])
