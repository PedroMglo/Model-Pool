"""Audit marginal effects on existing sealed predictions. No model calls."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from model_pool_mcp import marginal
from model_pool_mcp.qualification import read_record, seal

BASE = HERE.parent / "artifacts/benchmarks"
RESULTS = HERE / "results"


def science():
    import peer_passages_score as peer
    import sciq_score as score
    import sciq_trial as trial
    from additional_records import science_retrieval

    pin = read(trial.PLAN)
    report = read(RESULTS / "sciq.json")
    stamp = read(trial.WORK / "seal")
    require(
        digest(trial.WORK / "seal") == report["receipts"]
        and stamp["plan"] == digest(trial.PLAN) == report["plan"],
        "Receipt",
    )
    items = trial.tasks()
    require(
        seal(items) == pin["partition"] and len(items) == len(stamp["files"]) == 1000,
        "Population",
    )
    labels = {seal(q): t for q, t in zip(*trial.source(), strict=True)}
    observations = []
    for i, (key, x, leader) in enumerate(items):
        path = trial.WORK / f"{i:04}.json"
        require(digest(path) == stamp["files"][path.name], "Packet")
        row = read(path)
        require(key == row["key"] and seal(x) == row["input"], "Case")
        _, _, guesses = score.verify_row(row, x, leader, pin)
        truth = labels[key]
        if truth:
            gold = x["passages"].index(truth) if truth in x["passages"] else None
            observations.append(
                (key, {name: peer.decision(v, gold) for name, v in guesses.items()})
            )
    require(
        peer.summarize(observations) == report["known"]["methods"], "Reconciliation"
    )
    return list(science_retrieval()), observations


def audit(rows, observations, folder):
    network()
    verify()
    records = {row.configuration: row for row in rows}
    local = records["local"]
    comparisons = {}
    folder.mkdir(exist_ok=True)
    for name in ("adaptive", "index", "e5-small", "paraphrase-minilm", "withhold"):
        control = records[name]
        table = marginal.Transitions.aggregate(
            control,
            local,
            ((key, answers[name], answers["local"]) for key, answers in observations),
        )
        path = folder / (table.key + ".json")
        if not path.exists():
            save(path, table.model_dump(mode="json"))
        files = [BASE / "experiments" / (row.key + ".json") for row in (control, local)]
        require(
            all(
                read_record(p) == r
                for p, r in zip(files, (control, local), strict=True)
            ),
            "Ledger",
        )
        command = [
            sys.executable,
            "-m",
            "model_pool_mcp.cli",
            "qualification",
            "--marginal",
            "10",
            *files,
            path,
        ]
        result = json.loads(subprocess.check_output(command, timeout=60))
        require(
            result == marginal.marginal(control, local, 10, table)
            and result["mode"] == "offline_only"
            and "ready_for_review" not in result,
            "CLI parity",
        )
        comparisons[name] = {
            "control": control.key,
            "transitions": result["transitions"],
            "cost": result["cost"],
            "movements": result["movements"],
        }
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "implementation": digest(Path(marginal.__file__)),
        "evidence": local.evidence,
        "candidate": local.key,
        "cases": len(observations),
        "comparisons": comparisons,
        "scope": "Prior paired outcomes only. Omitted questions without a reference never enter the matrix. Descriptive, no promotion.",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("study", choices=["sciq"])
    args = parser.parse_args()
    network()
    rows, observations = science()
    result = audit(rows, observations, BASE / "v1" / args.study / "transitions")
    print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
