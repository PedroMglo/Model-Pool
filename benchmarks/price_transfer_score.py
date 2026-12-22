"""Join the official catalog pairs only after checking all prediction seals."""

import json
from pathlib import Path

import price_transfer as p
from belebele_score import classify, ratio
from check import HERE, LOCK, digest, require, verify

TEAM = "assignment"


def grade(a, b, arm, row):
    scores, hits, errors = classify(a, b, row["links"])
    failure = row.get("error")
    lexical = arm == "lexical"
    if failure:
        scores["loss"] = None
    require(0 <= row["seconds"] and (lexical or row["controls"] == 1), "Control")
    record = {
        **scores,
        "loss_1": None if failure else len(errors) + scores["missed"],
        "precision": ratio(len(hits), scores["accepted"]),
        "coverage": ratio(scores["accepted"], len(a)),
        "seconds": row["seconds"],
        "controls": row.get("controls", 0),
        "steps": 0 if lexical else row.get("steps"),
        "loads": 0 if lexical else row.get("loads"),
        "peak_kib": None if lexical else row.get("peak"),
        "error": failure,
        "abstention": row.get("abstention"),
        "parity": row.get("parity", []),
    }
    if arm == TEAM and "added" in row:
        extra = {(a[i], b[j]) for i, j in row["added"]}
        require(extra <= {(k, k) for k in hits} | errors, "Unreported additions")
        record["review"] = {
            "new": len(extra),
            "wrong": len(extra & errors),
            "conflicts": row["review"]["conflicts"],
        }
    return record, hits, errors


def passes(row):
    return (
        not row["error"]
        and (row["precision"] or 0) >= 0.98
        and row["coverage"] >= 0.5
        and row["loss"] <= 0.5 * row["sources"]
    )


def comparison(a, b, rows):
    require(set(rows) == set(p.ARMS), "Alternatives")
    methods = {}
    hits = {}
    errors = {}
    for arm, row in rows.items():
        methods[arm], hits[arm], errors[arm] = grade(a, b, arm, row)
    baselines = [k for k in p.ARMS if k != TEAM]
    changes = {
        k: {
            "recovered": len(hits[TEAM] - hits[k]),
            "lost": len(hits[k] - hits[TEAM]),
            "new_errors": len(errors[TEAM] - errors[k]),
            "removed_errors": len(errors[k] - errors[TEAM]),
            "shared_errors": len(errors[TEAM] & errors[k]),
        }
        for k in baselines
    }
    unique = hits[TEAM].difference(*(hits[k] for k in p.b.bitext.ENCODERS))
    defer = len(set(a) & set(b))
    winner = all(not r["error"] for r in methods.values()) and methods[TEAM][
        "loss"
    ] < min([defer] + [methods[k]["loss"] for k in baselines])
    return {
        "methods": methods,
        "vs": changes,
        "unique_vs_singles": len(unique),
        "defer": defer,
        "beats_all": winner,
    }


def gates(results):
    return {
        "beats_controls": all(v["partial"]["beats_all"] for v in results.values()),
        "sufficient": all(
            passes(v[key]["methods"][TEAM])
            for v in results.values()
            for key in ("partial", "complete")
        ),
        "no_disjoint_links": all(
            v["disjoint"]["methods"][TEAM]["accepted"] == 0 for v in results.values()
        ),
        "parity": all(
            v["partial"]["methods"][TEAM]["parity"] == [True] * 3
            for v in results.values()
        ),
        "no_failures": all(
            not row["error"]
            for v in results.values()
            for key in p.VIEWS
            for row in v[key]["methods"].values()
        ),
    }


def score():
    verify()
    plan = p.b.read(p.PLAN)
    require(
        plan["protocol"] == LOCK
        and p.receipt() == p.b.read(p.WORK / "seal")
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items()),
        "Integrity",
    )
    spec, _, groups = p.inventory()
    require(
        spec == plan["sources"]
        and plan["arms"] == p.ARMS
        and plan["views"] == list(p.VIEWS),
        "Partition",
    )
    results = {}
    timing = {}
    for name in p.NAMES:
        report = p.b.read(p.WORK / name)
        require(
            0 < report["elapsed"] < p.LIMIT and set(report["cases"]) == set(p.VIEWS),
            "Scope",
        )
        timing[name] = report["elapsed"]
        results[name] = {
            key: comparison(*groups[name][key], report["cases"][key]) for key in p.VIEWS
        }
    return {
        "plan": digest(p.PLAN),
        "scorer": digest(Path(__file__)),
        "seal": digest(p.WORK / "seal"),
        "gates": gates(results),
        "elapsed": timing,
        "results": results,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
