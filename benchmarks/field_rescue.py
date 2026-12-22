"""Replay a second field verifier on questions the original verifier could not match."""

import json
from collections import Counter
from pathlib import Path

import whole_score as original
from belebele_score import classify, ratio
from check import HERE, LOCK, digest, require
from paired import interval

t, b = original.t, original.b
REFERENCE = HERE / "results/whole.json"
DESIGN = HERE / "field-rescue-design.json"
PRIMARY = t.BASE + "/rescue"


def rescue(proposals, first, second):
    # The proposal set is a partial one-to-one mapping. Only its unused
    # entries are eligible, even if a verifier suggests a different match.
    require(
        len(proposals)
        == len({i for i, _ in proposals})
        == len({j for _, j in proposals}),
        "Distinct questions",
    )
    accepted = proposals & first
    pending = proposals - accepted
    return accepted | (pending & second), bool(pending)


def measure(keys, rows, baseline):
    results = {}
    for primary, peer in ((t.BASE, t.PEER), (t.PEER, t.BASE)):
        q = rows[t.name("question", primary, 0)]
        a = rows[t.name("fields", primary, 0)]
        z = rows[t.name("fields", peer, 0)]
        proposals, first, second = [set(map(tuple, r["links"])) for r in (q, a, z)]
        selected, called = rescue(proposals, first, second)
        for mode, links, inputs in (
            ("single", proposals & first, [q, a]),
            ("other", proposals & second, [q, z]),
            ("rescue", selected, [q, a, z] if called else [q, a]),
            (
                "agreement",
                proposals & first & second,
                [q, a, z] if proposals & first else [q, a],
            ),
        ):
            info, good, bad = classify(*keys, links)
            info.update(
                {k: sum(r[k] for r in inputs) for k in ("seconds", "steps", "loads")}
            )
            require(
                0 < info["steps"] <= t.LIMIT and 0 < info["seconds"] < t.SECONDS,
                "Budget",
            )
            if mode in ("single", "other"):
                verifier = primary if mode == "single" else peer
                require(info == baseline[primary + "/" + verifier], "Control mismatch")
            results[primary + "/" + mode] = info, good, bad
    return {
        "methods": {k: x[0] for k, x in results.items()},
        "deltas": {
            k: original.difference(results, k, PRIMARY) for k in results if k != PRIMARY
        },
    }


def summarize(blocks):
    combined = {}
    for k in blocks[0]["methods"]:
        data = [r["methods"][k] for r in blocks]
        totals = Counter()
        for row in data:
            totals.update(row)
        combined[k] = {
            **totals,
            "coverage": totals["accepted"] / totals["sources"],
            "precision": ratio(totals["correct"], totals["accepted"]),
            "max_steps": max(x["steps"] for x in data),
            "passing": sum(
                x["accepted"] > 0 and x["correct"] * 100 >= x["accepted"] * 98
                for x in data
            ),
        }
    changes = {}
    for k in blocks[0]["deltas"]:
        totals = Counter()
        units = []
        for i, row in enumerate(blocks):
            delta = row["deltas"][k]
            totals.update(delta)
            units.append((i, delta["saved"], row["methods"][k]["sources"]))
        changes[k] = {**totals, "interval": interval(units)}
    return {"methods": combined, "changes": changes}


def gates(results):
    partial = results["partial"]
    r = partial["methods"][PRIMARY]
    solos = [k + "/single" for k in (t.BASE, t.PEER)]
    return {
        "precision": r["passing"] == b.BLOCKS,
        "loss": r["loss"]
        < min([r["available"]] + [partial["methods"][k]["loss"] for k in solos]),
        "intervals": all(partial["changes"][k]["interval"][0] > 0 for k in solos),
        "disjoint": results["disjoint"]["methods"][PRIMARY]["accepted"] == 0,
    }


def score():
    reference = b.read(REFERENCE)
    require(original.score() == reference, "Historical run")
    groups, _ = t.f.inventory()
    blocks = {v: [] for v in t.VIEWS}
    for i, group in enumerate(groups):
        cases = b.read(t.ROOT / str(i))["cases"]
        for v in t.VIEWS:
            blocks[v].append(
                measure(group[v], cases[v], reference["blocks"][v][i]["methods"])
            )
    results = {v: summarize(z) for v, z in blocks.items()}
    return {
        "protocol": LOCK,
        "design": digest(DESIGN),
        "reference": digest(REFERENCE),
        "scorer": digest(Path(__file__)),
        "primary": PRIMARY,
        "results": results,
        "blocks": blocks,
        "gates": gates(results),
        "scope": "Retrospective composition of sealed MCP predictions. Input times are sums. No measured service latency, qualification or promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
