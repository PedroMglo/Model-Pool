"""Open the local join key only after locking predictions for both tracks."""

import math
from collections import Counter

import orphan_trial as trial
from check import HERE, digest, require
from horizon_trial import save

from model_pool_mcp.qualification import seal

ALL = [*trial.ARMS, "average", "adaptive"]
CONTROLS = trial.ARMS[:-1]


def evaluate(gold, visible, proposals):
    require(
        sorted(gold) == list(range(len(gold)))
        and len(set(visible)) == len(visible)
        and set(visible) <= set(gold),
        "Invalid population",
    )
    links = {}
    for i, j in proposals:
        require(
            type(i) is int
            and type(j) is int
            and 0 <= i < len(gold)
            and 0 <= j < len(visible)
            and i not in links
            and visible[j] not in links.values(),
            "Ambiguous or out of range proposal",
        )
        links[i] = visible[j]
    hits = {i for i, j in links.items() if gold[i] == j}
    wrong = set(links) - hits
    missing = {i for i, j in enumerate(gold) if j not in visible}
    return (
        links,
        hits,
        wrong,
        {
            "queries": len(gold),
            "present": len(visible),
            "accepted": len(links),
            "correct": len(hits),
            "wrong": len(wrong),
            "wrong_on_missing": len(wrong & missing),
            "review": len(gold) - len(links),
            "utility": len(hits) - 10 * len(wrong),
        },
    )


def totals(groups):
    combined = {k: sum(g[k] for g in groups) for k in groups[0]}
    n = combined["accepted"]
    return {
        **combined,
        "precision": combined["correct"] / n if n else None,
        "coverage": n / combined["queries"],
    }


def difference(team, reference):
    links, hits, wrong, _ = team
    other, right, errors, _ = reference
    return {
        "gained": len(hits - right),
        "lost": len(right - hits),
        "new_errors": len(wrong - errors),
        "avoided": len(errors - wrong),
        "shared_errors": len(wrong & errors),
        "same_wrong_target": sum(links[i] == other[i] for i in wrong & errors),
    }


def sign_test(deltas):
    wins = sum(d > 0 for d in deltas)
    losses = sum(d < 0 for d in deltas)
    n = wins + losses
    probability = (
        min(1, 2 * sum(math.comb(n, i) for i in range(min(wins, losses) + 1)) / 2**n)
        if n
        else None
    )
    return {"wins": wins, "losses": losses, "tied": len(deltas) - n, "p": probability}


def recount(item, answers, visible):
    require(
        set(item["links"]) == set(ALL) and set(item["runs"]) == set(trial.ARMS), "Arms"
    )
    data = {
        name: evaluate(answers, visible, rows) for name, rows in item["links"].items()
    }
    e5, jina = (data[k][0] for k in ("embed", "embed_code"))
    expected = {i: j for i, j in e5.items() if jina.get(i) == j}
    require(
        expected == data["consensus"][0]
        and data["adaptive"][0] == (jina if len(jina) >= 36 else expected)
        and item["conflicts"]
        == sorted(i for i, j in e5.items() if i in jina and jina[i] != j),
        "Fusion",
    )
    return {
        "elapsed": item["elapsed"],
        "runs": item["runs"],
        "quality": {k: r[3] for k, r in data.items()},
        "against": {k: difference(data["consensus"], data[k]) for k in CONTROLS},
        "conflicts": len(item["conflicts"]),
        "escalated": len(jina) < 36,
    }


def summarize(rows):
    groups = list(rows.values())
    quality = {k: totals([r["quality"][k] for r in groups]) for k in ALL}
    comparisons = {}
    for k in CONTROLS:
        counts = Counter()
        for row in groups:
            counts.update(row["against"][k])
        changes = [
            r["quality"]["consensus"]["utility"] - r["quality"][k]["utility"]
            for r in groups
        ]
        comparisons[k] = {
            **counts,
            "utility_delta": sum(changes),
            "sign": sign_test(changes),
        }
    cost = {}
    for k in trial.ARMS:
        runs = [r["runs"][k] for r in groups]
        slots = [b for run in runs for b in run["encoders"].values()]
        elapsed = sum(run["wall"] for run in runs)
        cost[k] = {
            "seconds": elapsed,
            "calls": sum(b["calls"] for b in slots),
            "max_worker_or_server_kib": max(
                (b["peak_kib"] for b in slots), default=None
            ),
            "ms_per_correct": 1000 * elapsed / quality[k]["correct"]
            if quality[k]["correct"]
            else None,
        }
    return {
        "quality": quality,
        "against": comparisons,
        "cost": cost,
        "conflicts": sum(r["conflicts"] for r in groups),
        "escalations": sum(r["escalated"] for r in groups),
    }


def score():
    lock = trial.read(trial.ROOT / "commit.json")
    require(
        lock["plan"] == digest(trial.PLAN)
        and set(lock["files"])
        == {name + "-" + track for name in trial.PACKAGES for track in trial.TRACKS}
        and all(
            digest(trial.ROOT / (name + ".json")) == v
            for name, v in lock["files"].items()
        ),
        "Prediction seal",
    )
    manifest, _, key = trial.inventory()
    pin = trial.read(trial.PLAN)
    require(
        pin == trial.plan(manifest, key) and pin["key_commitment"] == seal(key),
        "Input drift",
    )
    tracks = {}
    for track in trial.TRACKS:
        groups = {
            name: recount(
                trial.read(trial.ROOT / (name + "-" + track + ".json")),
                answers,
                trial.visible(track),
            )
            for name, answers in key.items()
        }
        tracks[track] = {"groups": groups, "summary": summarize(groups)}
    save(
        trial.REPORT,
        {
            "lock": lock,
            "adapter": digest(HERE / "orphan_score.py"),
            "tracks": tracks,
            "promotion": False,
        },
    )


if __name__ == "__main__":
    score()
