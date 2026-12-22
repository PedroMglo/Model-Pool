"""Separate adding a long-history baseline from the value of pairing methods."""

import json
from collections import Counter
from pathlib import Path
from statistics import fmean, median

import climate_trial
import duo_score
import duo_trial
import eu26_trial
from check import HERE, LOCK, digest, require
from paired import paired

DESIGN = HERE / "calendar-design.json"
LONG = "calendar"
SINGLE, PAIR = duo_score.SINGLE, duo_score.PAIR
BASE = duo_score.NAMES
NAMES = (*BASE, LONG)
TRIALS = {"pt": duo_trial, "eu": eu26_trial, "us": climate_trial}


def read(path):
    return json.loads(path.read_text())


def series(key):
    run = TRIALS[key]
    pin = read(run.PLAN)
    result = (
        HERE
        / "results"
        / {"pt": "duo.json", "eu": "eu26.json", "us": "climate.json"}[key]
    )
    receipt = read(result)["receipt"]
    require(
        pin["lock"] == LOCK
        and receipt["plan"] == digest(run.PLAN)
        and receipt == read(run.WORK / "seal.json")
        and all(digest(HERE / file) == sha for file, sha in pin["helpers"].items()),
        "Receipt",
    )
    for source, item in pin["sources"].items():
        if key == "us":
            path = run.ROOT / source
            require(digest(path) == item["sha256"], "Climate")
            p = 12
            values = run.extract(path.read_text().splitlines(), item["element"])
        else:
            spec = duo_trial.SOURCES[source]
            path = run.ROOT / (source + ".json")
            require(
                digest(path) == (item if key == "eu" else item["sha256"]), "Economics"
            )
            p, _, values = run.extract(read(path), spec)
            if key == "pt":
                values = {item["primary"]: values[item["primary"]]}
        for name, seq in values.items():
            ident = f"{source}-{name}"
            forecast = run.WORK / (ident + ".json")
            require(digest(forecast) == receipt["hashes"][ident], "Forecast")
            yield source, str(name), p, seq, read(forecast)


def paths(prefix, p):
    h = p // 2
    require(len(prefix) >= 6 * p and len(prefix) % h == 0, "History")
    original = duo_score.proposals(prefix, p, len(prefix))
    n = len(prefix) // p
    original[LONG] = [median(prefix[len(prefix) - n * p + j :: p]) for j in range(h)]
    for name in BASE:
        original[name + "+" + LONG] = [
            (a + b) / 2 for a, b in zip(original[name], original[LONG], strict=True)
        ]
    return original


def choose(history, names):
    require(len(history) == 12, "Closed windows")
    costs = {k: fmean(r[k] for r in history) for k in history[0]}
    single = min(names, key=costs.get)
    best = single
    for i, a in enumerate(names):
        for b in names[i + 1 :]:
            tag = a + "+" + b
            if (
                costs[tag] < costs[best]
                and sum(r[tag] < r[single] for r in history) >= 7
            ):
                best = tag
    return single, best


def predict(prefix, p):
    h = p // 2
    require(len(prefix) == 18 * p, "Same input")
    history = []
    for j in range(12 * p, len(prefix), h):
        actual = prefix[j : j + h]
        history.append(
            {
                k: fmean(abs(a - b) for a, b in zip(actual, v, strict=True))
                for k, v in paths(prefix[:j], p).items()
            }
        )
    return paths(prefix, p), choose(history, BASE), choose(history, NAMES)


def evaluate(p, seq, rows):
    require(len(seq) == 26 * p and len(rows) == 16, "Coverage")
    losses = []
    choices = Counter()
    for i, row in enumerate(rows):
        t = 18 * p + i * (p // 2)
        require(t == row["t"], "Issue")
        forecasts, old, new = predict(seq[t - 18 * p : t], p)
        arms = row["results"]
        for mode, choice in zip((SINGLE, PAIR), old, strict=True):
            require(
                arms[mode]["point"] == forecasts[choice]
                and arms[mode]["selection"]["selected"] == choice.split("+"),
                "Original",
            )
        choices["new_single"] += new[0] == LONG
        choices["used_alone"] += new[1] == LONG
        choices["used_in_pair"] += ("+" + LONG) in new[1]
        choices["pair"] += "+" in new[1]
        choices["changed"] += new[1] != old[1]
        actual = seq[t : t + p // 2]
        candidates = {mode: arms[mode]["point"] for mode in ("rolling", SINGLE, PAIR)}
        candidates.update(
            calendar=forecasts[LONG],
            expanded_single=forecasts[new[0]],
            expanded_pair=forecasts[new[1]],
        )
        losses.append(
            {
                k: fmean(abs(a - b) for a, b in zip(actual, v, strict=True))
                for k, v in candidates.items()
            }
        )
    return {
        "mae": {k: fmean(x[k] for x in losses) for k in losses[0]},
        "counts": dict(choices),
    }


def summarize(rows):
    results = {}
    for control, candidate in [
        (PAIR, k) for k in ("rolling", SINGLE, LONG, "expanded_single", "expanded_pair")
    ] + [("expanded_single", "expanded_pair")]:
        values = []
        for name, record in rows.items():
            x, y = record["mae"][control], record["mae"][candidate]
            require(x > 0, "Relative denominator")
            values.append((name, y / x, 1))
        results[control + "->" + candidate] = paired(values)
    counts = Counter()
    for row in rows.values():
        counts.update(row["counts"])
    return {"series": len(rows), "counts": dict(counts), "relative_savings": results}


def score():
    groups = {}
    for key in TRIALS:
        for source, name, p, seq, rows in series(key):
            groups.setdefault(key + "." + source, {})[name] = evaluate(p, seq, rows)
    require(len(groups) == 8 and sum(map(len, groups.values())) == 86, "Population")
    summary = {tag: summarize(items) for tag, items in groups.items()}
    gains = {
        k: r["relative_savings"][PAIR + "->expanded_pair"] for k, r in summary.items()
    }
    return {
        "lock": LOCK,
        "script": digest(Path(__file__)),
        "design": digest(DESIGN),
        "sources": {k: digest(run.WORK / "seal.json") for k, run in TRIALS.items()},
        "groups": groups,
        "summary": summary,
        "gates": {
            "all_means": all(r["delta"] > 0 for r in gains.values()),
            "climate": all(
                r["interval"][0] > 0 for k, r in gains.items() if k.startswith("us.")
            ),
        },
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
