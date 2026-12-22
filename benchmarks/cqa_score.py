"""Audit every ballot and refusal, then unseal duplicate question judgments."""

import csv
import json
from collections import Counter, defaultdict

import paired
import passage_score
import peer_passages_score as peer
from check import digest, require
from cqa_trial import ARMS, FILES, PLAN, ROOT, WORK, N, plan, read, tasks
from faquad_score import times
from passage_trial import ARMS as CONTROLS
from passage_trial import A, B

from model_pool_mcp.qualification import seal


def clusters(labels):
    """Queries with a shared positive, directly or transitively, form one unit."""
    parent = {q: q for q in labels}

    def root(q):
        while parent[q] != q:
            parent[q] = parent[parent[q]]
            q = parent[q]
        return q

    owners = {}
    for q in sorted(labels):
        for d in sorted(labels[q]):
            a, b = root(q), root(owners.setdefault(d, q))
            parent[max(a, b)] = min(a, b)
    return {q: root(q) for q in labels}


def judgments(path, queries, documents):
    labels = defaultdict(set)
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = csv.reader(stream, delimiter="\t")
        require(next(rows) == ["query-id", "corpus-id", "score"], "Schema")
        for q, d, score in rows:
            require(q in queries and d in documents and float(score) == 1, "Judgment")
            labels[q].add(d)
    require(set(labels) == queries, "Missing query judgments")
    return labels


def choices(x, replies, index):
    require(set(replies) == set(ARMS), "Arms")
    local = replies["local"]
    out = local["output"]
    controls = {k: replies[k] for k in CONTROLS}
    exact = [i for i, p in enumerate(x["passages"]) if p == x["query"]]
    if exact:
        for r in controls.values():
            require(
                not r["models"]
                and r["steps"] == 1
                and sorted(r["top"]) == exact
                and r["status"] == "ok"
                and not r["preview"]["encoder_order"],
                "Literal bypass",
            )
        leaders = dict.fromkeys([*CONTROLS, *passage_score.REPLAYS], exact)
        expected = exact[0] if len(exact) == 1 else None
        reason = "exact" if expected is not None else "ambiguous_exact"
        loads = 0
    else:
        stop, leaders = passage_score.reconcile(controls)
        expected = leaders[A][0] if stop else None
        loads = int(len(leaders["native"]) == 1)
        reason = (
            "bm25"
            if stop
            else (
                "no_lexical_support"
                if not loads
                else "ambiguous_primary"
                if len(leaders[A]) != 1
                else "outside_limit"
            )
        )
    require(
        out["loads"] == loads
        and out["decision"] == reason
        and out["top"] == expected
        and local["preview"]["encoder_order"] == ([A] if loads else []),
        "Limit decision",
    )
    result = {k: v[0] if len(v) == 1 else None for k, v in leaders.items()}
    return {**result, "local": out["top"], "index": index, "withhold": None}, bool(
        exact
    )


def audit(items, stamp, pin):
    costs = defaultdict(list)
    observations = []
    reasons = Counter()
    longest = 0
    for i, (query, x, ids, index) in enumerate(items):
        row = read(WORK / f"{i:04}.json")
        require(row["input"] == seal([query, x, ids, index]), "Case identity")
        replies = row["replies"]
        guesses, exact = choices(x, replies, index)
        local = replies["local"]
        reasons[local["output"]["decision"]] += 1
        require(
            set(local["checks"]) == {"analyze", "pt", "en", "cli"}
            and all(
                r["receipt"] == seal(local["output"])
                and r["loads"] == local["output"]["loads"]
                for r in local["checks"].values()
            ),
            "Parity",
        )
        streams = {**{k: replies[k] for k in CONTROLS}, **local["checks"]}
        require(
            sum(r["seconds"] for r in streams.values()) <= row["seconds"]
            and row["seconds"] + stamp["preparation"] <= pin["case_seconds"],
            "Deadline",
        )
        longest = max(longest, row["seconds"])
        for k, r in streams.items():
            n = r["loads"] if "loads" in r else len(r["models"])
            require(
                0 < r["seconds"] <= pin["policy"]["max_seconds"]
                and 0 <= (r["peak"] or 0) <= pin["policy"]["max_mib"] * 1024
                and (not n or r["peak"]),
                "Cost",
            )
            costs[k].append(r)
        observations.append((query, ids, guesses, exact))
    return observations, dict(reasons), {k: times(v) for k, v in costs.items()}, longest


def measure(rows, labels):
    units = clusters(labels)
    samples = []
    groups = defaultdict(list)
    differences = Counter()
    for q, ids, guesses, exact in rows:
        relevant = labels[q]
        outcomes = {
            k: (
                "withheld"
                if v is None
                else "correct"
                if ids[v] in relevant
                else "wrong"
            )
            for k, v in guesses.items()
        }
        sample = (units[q], outcomes)
        samples.append(sample)
        groups["present" if relevant.intersection(ids) else "absent"].append(sample)
        groups["literal" if exact else "semantic"].append(sample)
        groups["offered" if guesses["local"] is not None else "refused"].append(sample)
        for k in ("adaptive", "full", "local"):
            correct = outcomes[k] == "correct"
            both = [outcomes[which] == "correct" for which in (A, B)]
            differences[k + ".only_team"] += int(correct and not any(both))
            differences[k + ".lost_both"] += int(not correct and all(both))
    savings = {
        k: paired.paired(
            [
                (unit, peer.loss(r[k], 10), peer.loss(r["local"], 10))
                for unit, r in samples
            ]
        )
        for k in ("adaptive", "index", A, B, "withhold")
    }
    methods = peer.summarize(samples)
    for k, v in savings.items():
        require(
            v["delta"]
            == (methods[k]["cost"]["10"] - methods["local"]["cost"]["10"])
            / len(samples),
            "Loss direction",
        )
    return {
        "methods": methods,
        "savings": savings,
        "exclusive": dict(differences),
        "queries": len(samples),
        "units": len(set(units.values())),
        "positives": sum(map(len, labels.values())),
        "groups": {
            k: {"n": len(v), "methods": peer.summarize(v)} for k, v in groups.items()
        },
    }


def score():
    stamp = read(WORK / "seal")
    pin = read(PLAN)
    require(
        (ROOT / "stamp").read_text().strip() == digest(WORK / "seal")
        and stamp["plan"] == digest(PLAN)
        and {p.name for p in WORK.glob("*.json")}
        == set(stamp["files"])
        == {f"{i:04}.json" for i in range(N)}
        and all(digest(WORK / name) == sha for name, sha in stamp["files"].items()),
        "Seal",
    )
    items, documents = tasks()
    require(pin == plan(items), "Drift")
    rows, reasons, costs, longest = audit(items, stamp, pin)
    key = "qrels/english/test.tsv"
    require(digest(ROOT / key) == FILES[key], "Reference")
    labels = judgments(ROOT / key, {item[0] for item in items}, documents)
    result = measure(rows, labels)
    return {
        "plan": digest(PLAN),
        "receipts": digest(WORK / "seal"),
        "costs": costs,
        "wall": stamp["wall"],
        "preparation": stamp["preparation"],
        "case_max": longest,
        "checks": {
            "precision": (result["methods"]["local"]["precision"] or 0) >= 0.98,
            "loss": result["savings"]["adaptive"]["interval"][0] > 0,
            "loads": costs["analyze"]["loads"] <= costs["adaptive"]["loads"],
        },
        "decisions": reasons,
        "parity": len(rows),
        "promotion": False,
        **result,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, allow_nan=False, indent=2))
