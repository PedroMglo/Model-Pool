"""Audit every recursive input, then open the full two-year horizon."""

import json
from itertools import pairwise
from statistics import fmean, median
from zipfile import ZipFile

import duo_score
import tourism_long as trial
from check import digest, require
from paired import paired
from tourism_audit import error

from model_pool_mcp.qualification import seal
from model_pool_mcp.statistics import forecast


def audit(x, p, row, first):
    arms = row["results"]
    require(
        set(arms) == set(trial.MODES) and 0 < row["seconds"] <= trial.SECONDS,
        "Missing arm or budget",
    )
    for mode, calls in arms.items():
        require(len(calls) == (1 if mode == trial.DIRECT else 4), "Segments")
        path = []
        for i, r in enumerate(calls):
            history = (x + path)[-18 * p :]
            inputs = trial.request(history, mode, p, max(x))
            require(
                r["input"] == seal(inputs)
                and r["parity"] == [True] * (3 if first and i == 0 else 2)
                and 0 < r["seconds"] <= trial.POLICY["max_seconds"]
                and 0 < r["peak"] <= 1024 * trial.POLICY["max_mib"],
                "Inputs or budget",
            )
            replay = forecast(inputs)
            require(
                replay["forecast"] == r["point"]
                and replay["empirical_band"] == r["band"]
                and replay["method"] == r["method"]
                and r["alert"] == (max(r["point"]) > max(x)),
                "Reconstruction",
            )
            if mode in (duo_score.PAIR, duo_score.SINGLE):
                h = p // 2
                losses = []
                for t in range(12 * p, len(history), h):
                    paths = duo_score.proposals(history, p, t)
                    losses.append(
                        {
                            k: fmean(
                                abs(a - b)
                                for a, b in zip(history[t : t + h], v, strict=True)
                            )
                            for k, v in paths.items()
                        }
                    )
                winner = duo_score.choose(losses, pair=mode == duo_score.PAIR)[0]
                require(
                    winner.split("+") == r["selected"]
                    and duo_score.proposals(history, p, len(history))[winner]
                    == r["point"],
                    "Independent choice",
                )
            if mode in trial.old.FIXED:
                fixed = (
                    [median(history[j::p]) for j in range(p // 2)]
                    if mode == "history_median"
                    else duo_score.proposals(history, p, len(history))[mode]
                )
                require(r["selected"] == [mode] and r["point"] == fixed, "Fixed points")
            path.extend(r["point"])
        require(len(path) == 2 * p, "Length")


def targets(freq, p, histories):
    with ZipFile(trial.old.ROOT / f"{freq}.zip") as z:
        lines = z.read(f"tourism_{freq}_dataset.tsf").decode("latin-1").splitlines()
    require(f"@horizon {2 * p}" in lines, "Official horizon")
    out = {}
    for line in lines[lines.index("@data") + 1 :]:
        key, _, seq = line.split(":")
        if key in histories:
            series = list(map(float, seq.split(",")))
            require(
                histories[key] == series[-20 * p : -2 * p] and key not in out, "Split"
            )
            out[key] = series[-2 * p :]
    require(out.keys() == histories.keys(), "Membership")
    return out


def summarize(rows, truth, p):
    h = p // 2
    table = {}
    losses = {}
    for m in trial.MODES:
        calls = {k: row["results"][m] for k, row in rows.items()}
        paths = {k: [x for r in v for x in r["point"]] for k, v in calls.items()}
        losses[m] = {k: error(truth[k][h:], v[h:])[1] for k, v in paths.items()}
        table[m] = {
            "smape_unseen": fmean(losses[m].values()),
            "smape_all": fmean(error(truth[k], v)[1] for k, v in paths.items()),
            "smape_half_year": [
                fmean(
                    error(truth[k][j : j + h], v[j : j + h])[1]
                    for k, v in paths.items()
                )
                for j in range(0, 2 * p, h)
            ],
            "analyze_seconds": sum(r["seconds"] for v in calls.values() for r in v),
            "calls": sum(map(len, calls.values())),
        }
        if m in (duo_score.PAIR, duo_score.SINGLE):
            table[m]["switches"] = sum(
                a["selected"] != b["selected"]
                for v in calls.values()
                for a, b in pairwise(v)
            )
            table[m]["two_rules"] = sum(
                len(r["selected"]) == 2 for v in calls.values() for r in v
            )
    return {
        "series": len(rows),
        "methods": table,
        "pair_error_reduction": {
            m: paired([(k, losses[duo_score.PAIR][k], losses[m][k]) for k in rows])
            for m in trial.MODES
            if m != duo_score.PAIR
        },
        "max_case_seconds": max(row["seconds"] for row in rows.values()),
    }


def score():
    plan = trial.pin()
    receipt = json.loads(trial.DONE.read_bytes())
    require(
        plan == json.loads(trial.PLAN.read_bytes())
        and receipt["plan"] == digest(trial.PLAN),
        "Plan",
    )
    rows = {}
    histories = {}
    hashes = {}
    for freq, keys in plan["subset"].items():
        p = plan["sources"][freq]["period"]
        histories[freq] = {k: x for k, x, _ in trial.old.records(freq) if k in keys}
        rows[freq] = {}
        for j, k in enumerate(keys):
            path = trial.ROOT / f"{freq}-{k}.json"
            hashes[path.name] = digest(path)
            row = json.loads(path.read_bytes())
            audit(histories[freq][k], p, row, j == 0)
            rows[freq][k] = row
    require(hashes == receipt["hashes"], "Sealed outputs")
    result = {}
    for freq, body in rows.items():
        p = plan["sources"][freq]["period"]
        result[freq] = summarize(body, targets(freq, p, histories[freq]), p)
    return {
        "plan": receipt["plan"],
        "receipt": digest(trial.DONE),
        "results": result,
        "scope": "Known series. Unseen means final 18 months omitted from earlier scoring. Positive paired deltas favor allowing pairs. Descriptive only.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
