"""Evaluate the pinned help viewer on original topics and an incomplete catalogue."""

import json
from collections import Counter
from math import ceil
from pathlib import Path
from statistics import median

import desk_help as trial
import paired
from check import HERE, LOCK, digest, require, verify
from passage_score import leaders
from squad_context import read

from model_pool_mcp.qualification import seal

A = trial.routes.A
METHODS = (*trial.ARMS, "e5", "reuse", "withhold")


def unique(top):
    return top[0] if len(top) == 1 else None


def resolve(replies):
    """Reconstruct the native, individual and fused winners from rank columns."""
    first, mixed, gate = (replies[k] for k in trial.ARMS)
    votes = mixed["votes"]
    require(
        len(votes) == 8
        and all(
            A in v and set(v) <= {A, "bm25"} and all(1 <= n <= 8 for n in v.values())
            for v in votes
        ),
        "Incomplete ranks",
    )
    lex = leaders(votes, ["bm25"])
    fused = leaders(votes, ["bm25", A])
    raw = leaders(votes, [A])
    require(
        sorted(first["top"]) == lex
        and sorted(mixed["top"]) == fused
        and first["votes"]
        == (
            [{k: n for k, n in v.items() if k == "bm25"} for v in votes] if lex else []
        ),
        "Control disagreement",
    )
    base, combined, encoder = map(unique, (lex, fused, raw))
    confirmed = base if base == encoder else None
    require(
        first["loads"] == 0
        and mixed["loads"] == 1
        and gate["loads"] == int(base is not None),
        "Model use",
    )
    require(
        gate["top"] == confirmed
        and (gate["decision"] == "bm25") == (confirmed is not None),
        "Confirmation",
    )
    return {
        "native": base,
        "fusion": combined,
        "e5": encoder,
        "separate": confirmed,
        "reuse": base if base == combined else None,
        "withhold": None,
    }


def decision(choice, gold, present):
    if choice is None:
        return "withheld", int(present)
    if present and choice == gold:
        return "correct", 0
    return "wrong", 10


def measure(cases, name):
    outcomes = Counter(r["outcomes"][name][0] for r in cases)
    n = len(cases)
    accepted = n - outcomes["withheld"]
    result = {
        "cases": n,
        "correct": outcomes["correct"],
        "wrong": outcomes["wrong"],
        "accepted": accepted,
        "withheld": n - accepted,
        "precision": outcomes["correct"] / accepted if accepted else None,
        "coverage": accepted / n,
        "loss": sum(r["outcomes"][name][1] for r in cases),
    }
    if name in trial.ARMS:
        observations = [r["replies"][name] for r in cases]
        ms = sorted(
            1000 * (r["build"] + x["seconds"])
            for r, x in zip(cases, observations, strict=True)
        )
        result["cost"] = {
            "total_ms": sum(ms),
            "p50_ms": median(ms),
            "p95_ms": ms[ceil(0.95 * n) - 1],
            "max_ms": max(ms),
            "max_rss_kib": max(x["peak"] for x in observations),
            "loads": sum(x["loads"] for x in observations),
            "parity": sum(x["checked"] for x in observations),
        }
    return result


def compare(rows):
    results = {}
    for track, batch in rows.items():
        methods = {k: measure(batch, k) for k in METHODS}
        results[track] = {
            "shortlist_hits": sum(r["hit"] for r in batch),
            "methods": methods,
            "savings": {
                name: paired.paired(
                    [
                        (
                            r["page"],
                            -r["outcomes"][name][1],
                            -r["outcomes"]["separate"][1],
                        )
                        for r in batch
                    ]
                )
                for name in METHODS
                if name != "separate"
            },
        }
    base = results["present"]["methods"]
    absent = results["removed"]["methods"]
    missing = absent["separate"]["accepted"]
    primary = base["separate"]
    blockers = []
    if (primary["precision"] or 0) < 0.98:
        blockers.append("precision")
    if primary["coverage"] < 0.5:
        blockers.append("coverage")
    if missing:
        blockers.append("false_on_missing")
    combined = {name: base[name]["loss"] + absent[name]["loss"] for name in METHODS}
    if any(v <= combined["separate"] for k, v in combined.items() if k != "separate"):
        blockers.append("paired_loss")
    joint = {}
    for name in METHODS:
        if name == "separate":
            continue
        deltas = []
        for a, b in zip(rows["present"], rows["removed"], strict=True):
            require(a["page"] == b["page"], "Pairing")
            deltas.append(
                (
                    a["page"],
                    -a["outcomes"][name][1] - b["outcomes"][name][1],
                    -a["outcomes"]["separate"][1] - b["outcomes"]["separate"][1],
                )
            )
        joint[name] = paired.paired(deltas)
    return {
        **results,
        "combined_loss": combined,
        "paired_savings": joint,
        "blockers": blockers,
    }


def load():
    verify()
    pin = read(trial.PLAN)
    stamp = read(trial.WORK / "seal")
    require(
        stamp["plan"] == digest(trial.PLAN)
        and pin["protocol"] == LOCK
        and pin["delivery"] == digest(trial.DELIVERY)
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Pinned study",
    )
    data = read(trial.WORK / "pages.json")
    ids, chosen, eligible = trial.sample(data)
    require(
        seal(data) == pin["dataset"]
        and seal(chosen) == pin["partition"]
        and len(chosen) == pin["pairs"]
        and eligible == pin["eligible"],
        "Population",
    )
    require(len(stamp["shards"]) == trial.JOBS, "Shards")
    rows = {lang: {t: [] for t in trial.TRACKS} for lang in trial.LANG}
    events = Counter()
    for j, shard in enumerate(stamp["shards"]):
        folder = trial.WORK / f"part-{j}"
        expected = Counter({"started": 1, "server": 1})
        files = set()
        for i in range(j, len(chosen), trial.JOBS):
            key = chosen[i]
            for lang in trial.LANG:
                for track in trial.TRACKS:
                    path = folder / f"{i:02}-{lang}-{track}.json"
                    files.add(path.name)
                    require(digest(path) == shard["files"][path.name], "Packet")
                    row = read(path)
                    present = track == "present"
                    viewer = trial.viewer(data[lang], ids if present else ids - {key})
                    title = data[lang][key][0]
                    candidates = viewer.candidates(title)
                    locations = [viewer.ids[k] for k in candidates]
                    require(
                        row["page"] == seal(key)
                        and (present or row["page"] not in locations),
                        "Label",
                    )
                    gold = (
                        locations.index(row["page"])
                        if row["page"] in locations
                        else None
                    )
                    req = viewer.request(title, candidates, lang, trial.POLICY)
                    replies = row["replies"]
                    require(
                        set(replies) == set(trial.ARMS)
                        and row["build"] > 0
                        and row["build"] + sum(r["seconds"] for r in replies.values())
                        <= row["wall"]
                        <= pin["case_seconds"],
                        "Case budget",
                    )
                    for name, obs in replies.items():
                        inputs = req["inputs"].copy()
                        if name != "separate":
                            inputs.pop("retrieval_support_limit")
                        require(
                            obs["input"] == seal(inputs)
                            and obs["checked"] is (i == j)
                            and 0
                            < obs["seconds"] + row["build"]
                            <= trial.POLICY["max_seconds"]
                            and (
                                0 < obs["peak"] <= trial.POLICY["max_mib"] * 1024
                                if obs["loads"]
                                else obs["peak"] == 0
                            ),
                            "Input or cost",
                        )
                        expected["worker"] += obs["loads"] * (
                            3 if obs["checked"] else 1
                        )
                        expected["cli"] += int(obs["checked"])
                    choices = resolve(replies)
                    row["outcomes"] = {
                        k: decision(choice, gold, present)
                        for k, choice in choices.items()
                    }
                    row["hit"] = gold is not None
                    rows[lang][track].append(row)
        expected["started"] += expected["worker"] + expected["cli"]
        require(
            set(shard["files"]) == files
            and shard["events"]
            == expected
            == Counter((folder / "events").read_text().splitlines()),
            "Events",
        )
        events.update(expected)
    return rows, events


def score():
    data, events = load()
    return {
        "protocol": LOCK,
        "plan": digest(trial.PLAN),
        "predictions": digest(trial.WORK / "seal"),
        "adapter": digest(Path(__file__)),
        "paired": digest(HERE / "paired.py"),
        "ranks": digest(HERE / "passage_score.py"),
        "events": events,
        "results": {lang: compare(rows) for lang, rows in data.items()},
        "scope": "Exact page identity on titled desktop help topics. Languages share pages. E5 alone and confirmation by fusion replay ranks. Measured calls include index creation, lookup, preview, response and local mapping. Peak memory is the inference worker tree only. No model promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
