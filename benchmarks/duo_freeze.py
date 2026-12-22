"""Descriptive decomposition of pair utility and changes after the first choice."""

import json
from pathlib import Path
from statistics import fmean

import duo_score as score
import duo_trial as trial
from check import digest, require
from paired import paired


def compare(seq, p, records):
    h = p // 2
    development = []
    for t in range(12 * p, 18 * p, h):
        paths = score.proposals(seq, p, t)
        development.append(
            {
                k: fmean(abs(x - y) for x, y in zip(path, seq[t : t + h], strict=True))
                for k, path in paths.items()
            }
        )
    first = score.choose(development)[0]
    best = score.choose(development, pair=False)[0]
    require(
        first == records[0]["selection"] and best == records[0]["single"],
        "Initial choice",
    )
    errors = []
    for t, r in zip(range(18 * p, 26 * p, h), records, strict=True):
        paths = score.proposals(seq, p, t)
        loss = {
            k: fmean(abs(x - y) for x, y in zip(path, seq[t : t + h], strict=True))
            for k, path in paths.items()
        }
        require(
            loss[r["selection"]] == r["mae"][score.PAIR]
            and loss[r["single"]] == r["mae"][score.SINGLE],
            "Decision",
        )
        errors.append(loss)

    def delta(k):
        return paired(
            [
                (r["year"], r["mae"][score.PAIR], e[k])
                for r, e in zip(records, errors, strict=True)
            ]
        )

    means = {k: fmean(e[k] for e in errors) for k in paths}
    return {
        "first": first,
        "first_single": best,
        "changes_from_first": sum(r["selection"] != first for r in records),
        "best_observed_pair": min((k for k in paths if "+" in k), key=means.get),
        "mae": means,
        "saved_vs_frozen": delta(first),
        "saved_vs_frozen_single": delta(best),
    }


def audit():
    data = score.score()
    require(data == json.loads(score.RESULT.read_text()), "Reproduction")
    grid, _ = trial.pin()
    results = {}
    for name, (p, seq) in grid.items():
        rows = json.loads((trial.WORK / f"{name}.json").read_text())
        results[name] = compare(seq, p, score.replay(seq, p, rows))
    return {
        "scope": "Post-hoc control. Freeze each rule chosen before 2018 and replay it over all 16 cases. Report best fixed pair with hindsight separately. No independent evaluation.",
        "adapter": digest(Path(__file__)),
        "input": digest(score.RESULT),
        "results": results,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2, allow_nan=False))
