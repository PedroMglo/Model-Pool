"""Private development capture from the two completed adaptive trials."""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import adaptive_trial as first
import distractors_trial as second
from assignment_dev import capture
from cascade_effect import predictions, read
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network

from model_pool_mcp.alignment_policy import select_pairs
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = first.ROOT.parent / "abstention-dev"
TRIALS = {"adaptive": first, "distractors": second}


def paired(matrices, policy):
    a, b = (matrices[k] for k, _ in policy["encoders"])
    mean = [
        [(i + j) / 2 for i, j in zip(x, y, strict=True)]
        for x, y in zip(a, b, strict=True)
    ]
    return select_pairs(a, b, mean, policy, lambda: None)


def inventory(trial):
    if trial is first:
        return first.inventory()
    with patch.multiple(first, ROOT=trial.ROOT, NAMES=trial.NAMES, PRIOR=trial.PRIOR):
        return trial.inventory()


def run(home, name):
    verify()
    network()
    trial = next(t for t in TRIALS.values() if name in t.NAMES)
    title = trial.PLAN.name.removesuffix("-plan.json")
    path = HERE / "results" / f"{title}.json"
    report = read(path)
    pin = read(trial.PLAN)
    specs, items = inventory(trial)
    require(
        report["receipt"] == pin
        and pin["protocol"] == LOCK
        and pin["sources"] == specs
        and report["seal"] == seal({k: digest(trial.WORK / k / "seal") for k in items})
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and fingerprint() == pin["engines"]["adaptive"],
        "Archived study required",
    )
    old = trial.WORK / name
    predictions(old, trial.PLAN)
    folder = ROOT / name
    folder.mkdir()
    rows = items[name]
    groups = first.runner.groups if trial is first else second.groups
    files = {}
    for tag, i, left, right in groups(rows):
        prefix = old / f"{name}-{tag}-{i}"
        expected = read(Path(f"{prefix}-adaptive.json"))
        baseline = read(Path(f"{prefix}-cascade.json"))
        matrices = capture(
            home, [rows[k][0] for k in left], [rows[k][1] for k in right], baseline
        )
        chosen, _, stats = paired(matrices, pin["selection"])
        require(
            sorted(chosen) == sorted(map(tuple, expected["links"]))
            and stats["conflicts"] == expected["conflicts"]
            and all(
                chosen[tuple(edge)] == key
                for key, edges in expected["groups"].items()
                for edge in edges
            ),
            "Adaptive mismatch",
        )
        output = folder / f"{tag}.json"
        with output.open("x") as stream:
            json.dump(
                {
                    "matrices": matrices,
                    "answers": [right.index(k) if k in right else None for k in left],
                },
                stream,
                allow_nan=False,
            )
        files[output.name] = digest(output)
    require(fingerprint() == pin["engines"]["adaptive"], "Drift")
    network()
    with (folder / "seal").open("x") as stream:
        json.dump(
            {
                "adapter": digest(Path(__file__)),
                "capture": digest(HERE / "assignment_dev.py"),
                "engine": fingerprint(),
                "report": digest(path),
                "files": files,
            },
            stream,
            sort_keys=True,
        )


if __name__ == "__main__":
    with (
        first.bitext.store(first.bitext.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
    ):
        run(home, sys.argv[1])
