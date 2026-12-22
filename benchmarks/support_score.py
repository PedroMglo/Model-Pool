"""Recompute routing from the ordinary ballots before scoring source suggestions."""

import json
from collections import Counter

import paired
import peer_passages_score as peer
import support_trial as study
from check import HERE, digest, require
from faquad_score import times
from passage_score import LEX, A, B, leaders
from support_trial import PLAN, WORK

from model_pool_mcp.qualification import seal


def unique(votes, name):
    top = leaders(votes, [name])
    return top[0] if len(top) == 1 else None


def predict(votes, limit):
    """Test a tie by counting all candidates ahead or level, not by mean rank."""
    lex = {i: v[LEX] for i, v in enumerate(votes) if LEX in v}
    eligible = {i for i, r in lex.items() if sum(t <= r for t in lex.values()) <= limit}
    first = unique(votes, A)
    lexical = unique(votes, LEX)
    if not eligible:
        return None, 0, "no_lexical_support", 0
    possible = 1 + int(len(eligible) > 1)
    if first is None:
        return None, 1, "ambiguous_primary", possible
    if first not in eligible:
        return None, 1, "outside_limit", possible
    if first == lexical:
        return first, 1, LEX, possible
    require(all(B in v for v in votes), "Unobserved second vote")
    if first == unique(votes, B):
        return first, 2, B, possible
    return None, 2, "unconfirmed", possible


def verify_row(row, pin):
    sample = {**row["adaptive"], "seconds": row["seconds"]}
    peer.verify_observation(sample, pin)
    votes = sample["output"]["votes"]
    selected, loads, reason, possible = predict(votes, pin["limit"])
    review = row["bounded"]
    out = review["output"]
    preview = review["preview"]
    require(
        (out["top"], out["loads"], out["decision"]) == (selected, loads, reason)
        and out["votes"] == (votes if selected is not None else [])
        and preview["encoder_order"] == [A, B][:possible]
        and preview["insufficient_evidence"] == (possible == 0)
        and preview["may_stop_on_consensus"]
        == (possible == 2 and unique(votes, LEX) is not None),
        "Route mismatch",
    )
    expected = (
        {A: reason, B: reason}
        if not loads
        else {B: "consensus" if reason == LEX else reason}
        if loads == 1
        else {}
    )
    require(out["skipped"] == expected, "Unexpected skip")
    checks = review["checks"]
    require(
        set(checks) == {"analyze", "pt", "en", "cli"}
        and all(
            v["receipt"] == seal(out)
            and v["loads"] == loads
            and 0 < v["seconds"] <= pin["policy"]["max_seconds"]
            and 0 <= v["peak"] <= pin["policy"]["max_mib"] * 1024
            and bool(v["peak"]) == bool(loads)
            for v in checks.values()
        ),
        "Transport or budget drift",
    )
    return {**sample["suggestions"], "bm25": unique(votes, LEX), "bounded": selected}


def compare(rows):
    stats = peer.summarize(rows)
    return {
        "n": len(rows),
        "methods": stats,
        "saved_loss": {
            name: paired.paired(
                [
                    (key, peer.loss(r["bounded"], 10), peer.loss(r[name], 10))
                    for key, r in rows
                ]
            )
            for name in (peer.BASE, peer.CANDIDATE, "preferred", "withhold")
        },
    }


def score():
    stamp = json.loads((WORK / "seal").read_text())
    pin = json.loads(PLAN.read_text())
    require(pin == study.plan() and stamp["plan"] == digest(PLAN), "Plan drift")
    require(
        {p.name for p in WORK.glob("*.json")}
        == set(stamp["files"])
        == {f"{i:02}.json" for i in range(pin["n"])}
        and all(digest(WORK / p) == v for p, v in stamp["files"].items()),
        "Receipt drift",
    )
    truth = {
        seal(q["id"]): (seal(doc["title"]), p["context"].strip())
        for doc in study.corpus.read(study.corpus.BASE / "dev.json")["data"]
        for p in doc["paragraphs"]
        for q in p["qas"]
    }
    rows = []
    reasons = Counter()
    streams = {k: [] for k in ("adaptive", "analyze", "pt", "en", "cli")}
    groups = {"present": [], "absent": [], "reviewed": [], "saved": []}
    cases = []
    for i, (key, x) in enumerate(study.tasks()):
        row = json.loads((WORK / f"{i:02}.json").read_text())
        require(row["key"] == key and row["input"] == seal(x), "Input drift")
        guesses = verify_row(row, pin)
        ordinary = row["adaptive"]["output"]
        controlled = row["bounded"]["output"]
        reasons[controlled["decision"]] += 1
        doc, text = truth[key]
        gold = x["passages"].index(text) if text in x["passages"] else None
        sample = doc, {k: peer.decision(v, gold) for k, v in guesses.items()}
        rows.append(sample)
        groups["present" if gold is not None else "absent"].append(sample)
        if controlled["loads"] == 2:
            groups["reviewed"].append(sample)
        if controlled["loads"] < len(ordinary["models"]):
            groups["saved"].append(sample)
        cases.append(row["seconds"])
        streams["adaptive"].append(ordinary)
        for k, r in row["bounded"]["checks"].items():
            streams[k].append(r)
    require(
        len({k for k, _ in rows}) == pin["n"] and max(cases) <= pin["case_seconds"],
        "Population",
    )
    summary = compare(rows)
    costs = {k: times(v) for k, v in streams.items()}
    bounded = summary["methods"]["bounded"]
    checks = {
        "precision": (bounded["precision"] or 0) >= 0.98,
        "lower_loss": bounded["cost"]["10"]
        < summary["methods"][peer.CANDIDATE]["cost"]["10"],
        "fewer_loads": costs["analyze"]["loads"] < costs["adaptive"]["loads"],
    }
    return {
        "plan": digest(PLAN),
        "scorer": digest(HERE / "support_score.py"),
        "cost_helper": digest(HERE / "faquad_score.py"),
        "receipts": digest(WORK / "seal"),
        "wall": stamp["wall"],
        "case_max": max(cases),
        "costs": costs,
        "reasons": dict(reasons),
        "all": summary,
        "subsets": {k: compare(v) if v else {"n": 0} for k, v in groups.items()},
        "checks": checks,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
