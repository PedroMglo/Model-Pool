"""Exercise isolation of rejected alignments through the installed CLI and MCP."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch

import audited_pairs as observer
import bitext
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from isolation_probe import connect

BASE = HERE.parent / "artifacts/benchmarks/v1"
WHEEL = BASE / "alignguard/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
MARKER = "input_probe_419"
SPECS = {
    "budget": ("error", "step_budget", 0),
    "support": ("abstain", "insufficient_alignment_support", 0),
    "overflow": ("error", "token_limit", 2),
    "mixed": ("partial", "token_limit", 2),
    "recovered": ("ok", None, 2),
}


def inspect(row, case):
    status, code, loads = SPECS[case]
    execution = row["execution"]
    trace = row.get("failure_trace", {})
    require(
        row["status"] == status
        and trace.get("code") == code
        and execution["generative_calls"] == 0
        and execution["models_loaded"] == loads,
        "Outcome",
    )
    steps = 1 + loads + int(case == "mixed")
    require(execution["steps_used"] == steps, "Charge")
    if code:
        require(
            trace["phase"] == "execution"
            and trace["worker_attempts"] == loads
            and len(trace["charged_steps"]) == steps
            and trace["worker_errors"]
            == ([{"capability": "embed", "code": "token_limit"}] if loads else []),
            "Trace",
        )
        require("vectors" not in json.dumps(row), "Rejected vectors")
        if case == "mixed":
            ids = {e["id"] for e in row["evidence"]}
            require(
                len(ids) == 3
                and row["result"]["count"] > 0
                and set(row["result_evidence"]) == {"compare"}
                and all(
                    e["capability"] != "embed" and set(e["depends_on"]) <= ids
                    for e in row["evidence"]
                )
                and [o["capability"] for o in row["operations"]] == ["compare"],
                "Partial projection",
            )
        else:
            require(
                row["error"]["code"] == code
                and not row["error"]["retryable"]
                and not any(
                    row.get(k)
                    for k in ("operations", "evidence", "result_evidence", "result")
                )
                and MARKER not in json.dumps(row),
                "Rejected work",
            )
        if loads:
            require(
                len(execution["rejected_encoders"]) == 1
                and execution["rejected_encoders"][0]["model"] == "paraphrase-minilm"
                and execution["peak_tree_rss_kib"] > 0,
                "Unknown cost",
            )
    else:
        hits = row["result"]["alignments"]
        require(
            len(hits) == 10
            and all(h["source"]["line"] == 11 - h["target"]["line"] for h in hits)
            and row["result_evidence"]["align"][-1] == row["evidence"][-1]["id"],
            "Fresh operation",
        )
    return {"status": status, "code": code, "steps": steps, "loads": loads}


def cli(req, settings, private):
    p = subprocess.run(
        [sys.executable, "-m", "model_pool_mcp.cli", "analyze"],
        env={**os.environ, **settings},
        input=json.dumps(req),
        capture_output=True,
        text=True,
        check=False,
        timeout=125,
    )
    observer.private_check(p.stdout + p.stderr, private)
    row = json.loads(p.stdout)
    require(p.returncode == int(row["status"] in ("error", "abstain")), "CLI status")
    return row


async def probe(home, folder):
    left = [
        f"{MARKER} {s}"
        for s in (
            "blue wallet",
            "law court",
            "church door",
            "funny cat",
            "five starts",
            "tall building",
            "unknown email",
            "access denied",
            "red hair",
            "training set",
        )
    ]
    right = left[::-1]
    refs = []
    for i, lines in enumerate(
        (left, right, right[:3], [*right[:4], "q!" * 425, *right[5:]])
    ):
        path = home / f"private_probe_{i}.txt"
        path.write_text("\n".join(lines))
        refs.append(bitext.grant(path, ttl=1200)["file_ref"])
    log = folder / "events"
    settings = {"PYTHONPATH": str(observer.OBS), "MODEL_POOL_TEST_EVENTS": str(log)}
    private = [*refs, str(home), str(Path.cwd()), "private_probe_"]
    outputs = {}
    try:
        async with connect(settings, private) as client:
            for case in SPECS:
                mixed = case == "mixed"
                index = {"support": 2, "overflow": 3, "mixed": 3}.get(case, 1)
                args = {
                    "file_refs": [refs[0], refs[index]],
                    "inputs": {"alignment_mode": "centered", "alignment_unit": "line"}
                    if case == "support"
                    else {},
                    "policy": {
                        **bitext.POLICY,
                        "include_intermediate": True,
                        "exclude_models": ["e5-small"],
                        "max_steps": 1 if case == "budget" else 36,
                    },
                }
                req = {
                    **args,
                    "capabilities": ["align", "compare"] if mixed else ["align"],
                    "allow_partial": True,
                }
                rows = {
                    "analyze": await client.tool("analyze", request=req),
                    "cli": await asyncio.to_thread(cli, req, settings, private),
                }
                if not mixed:
                    for label, prompt in zip(("pt", "en"), bitext.PROMPTS, strict=True):
                        rows[label] = await client.tool(
                            "ask", instruction=prompt, presentation="diagnostic", **args
                        )
                values = {k: inspect(o, case) for k, o in rows.items()}
                for o in rows.values():
                    require(
                        all(
                            o.get(k) == rows["analyze"].get(k)
                            for k in (
                                "status",
                                "error",
                                "result",
                                "failure_trace",
                                "result_evidence",
                            )
                        ),
                        "Interface parity",
                    )
                outputs[case] = values
                print(case, "ok", file=sys.stderr, flush=True)
        require(client.process.returncode == 0, "Server exit")
    finally:
        for ref in refs:
            bitext.revoke(ref)
    workers = sum(r["loads"] for channel in outputs.values() for r in channel.values())
    return {
        "cases": outputs,
        "observed": observer.events(log, 1, len(outputs), workers),
    }


def main():
    verify()
    isolation = network()
    wheel = digest(WHEEL)
    check_install(WHEEL, wheel)
    with (
        bitext.store(bitext.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
    ):
        for k in bitext.ENCODERS:
            item = bitext.verify_artifacts(k)
            require(
                item["status"] == "ok" and item["revision"] == bitext.PINS[k], "Model"
            )
        result = asyncio.run(probe(home, Path(os.environ["TMPDIR"])))
        require(network() == isolation, "Network changed")
        return {
            **result,
            "wheel": wheel,
            "protocol": LOCK,
            "network": isolation,
            "engine": bitext.fingerprint(),
            "helpers": {
                k: digest(HERE / k)
                for k in (
                    "alignment_failure.py",
                    "audited_pairs.py",
                    "bitext.py",
                    "isolation_probe.py",
                    "observation/sitecustomize.py",
                    "context_migration.py",
                    "disconnected_trial.py",
                    "check.py",
                )
            },
            "scope": "Synthetic failure and recovery, local weights. No promotion or accuracy claim.",
        }


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, sort_keys=True))
