"""Cross-check cascade transitions against the ledger and the installed CLI."""

import json
import subprocess
import sys
from pathlib import Path

import banking_trial as trial
from additional_records import RESULTS, example_search, missing_support
from banking_missing import FILE, STAMP, removed
from banking_score import outcome
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read
from title_rank import checked

from model_pool_mcp import marginal
from model_pool_mcp.qualification import read_record

BASE = HERE.parent / "artifacts/benchmarks"


def compare(rows, records):
    candidates = {
        x.configuration: x
        for x in records
        if x.scope.channel == "joint" and x.cases == len(rows) and x.decisions
    }
    target = candidates["cascade"]
    folder = trial.build.ROOT / "transitions"
    folder.mkdir(exist_ok=True)
    results = {}
    for name in (
        "e5-small.unanimous",
        "paraphrase-minilm.unanimous",
        "reserved.unanimous",
        "consensus",
    ):
        control = candidates[name]
        table = marginal.Transitions.aggregate(
            control,
            target,
            ((r["id"], outcome(r, name), outcome(r, "cascade")) for r in rows),
        )
        path = folder / (table.key + ".json")
        if not path.exists():
            save(path, table.model_dump(mode="json"))
        files = [BASE / "experiments" / (x.key + ".json") for x in (control, target)]
        require(
            all(
                read_record(p) == x
                for p, x in zip(files, (control, target), strict=True)
            ),
            "Ledger",
        )
        result = json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-m",
                    "model_pool_mcp.cli",
                    "qualification",
                    "--marginal",
                    "10",
                    *files,
                    path,
                ],
                timeout=60,
            )
        )
        require(result == marginal.marginal(control, target, 10, table), "CLI")
        results[name] = {
            "control": control.key,
            **{k: result[k] for k in ("cost", "movements", "transitions")},
        }
    return {"candidate": target.key, "cases": len(rows), "comparisons": results}


def report():
    rows, receipt = trial.observations(trial.verify())
    full = read(RESULTS / "banking.json")
    reduced = read(RESULTS / "banking-missing.json")
    require(
        full["decisions"] == reduced["full"] == receipt["decisions"]
        and read(STAMP)["sha256"] == reduced["seal"],
        "Identity",
    )
    guesses = checked(FILE, reduced["seal"])["guesses"]
    unavailable = set(removed())
    supported = [
        {**r, "labels": g["labels"]}
        for r, g in zip(rows, guesses, strict=True)
        if r["intent"] not in unavailable
    ]
    return {
        "adapter": digest(Path(__file__)),
        "implementation": digest(Path(marginal.__file__)),
        "full": compare(rows, example_search()),
        "supported": compare(supported, missing_support()),
        "scope": "Paired in-scope proposals. Unsupported requests assessed separately. No retraining or promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, allow_nan=False, indent=2))
