"""Descriptive link vetoes over two sealed studies. No new model execution."""

import json
from collections import Counter
from pathlib import Path

import belebele_score as questions
import price_transfer as p
import price_transfer_score as trial
from check import HERE, LOCK, digest, require

from model_pool_mcp.alignment_policy import required_support, selection

GUARD = selection(10, "overlap")["guard"]


def choices(records, n, m):
    first, second, team = [
        {tuple(v) for v in records[k]["links"]}
        for k in (*p.b.bitext.ENCODERS, "assignment")
    ]
    common = first & second
    minimum = required_support(GUARD, n, m)
    supported = len(common) >= minimum
    return {"minimum": minimum, "common": len(common), "supported": supported}, {
        "first": first,
        "team": team,
        "common": common,
        "primary": team & first,
        "secondary": team & second,
        "either": team & (first | second),
        "supported_first": first if supported else set(),
        "supported_primary": team & first if supported else set(),
        "supported_team": team if supported else set(),
    }


def evaluate(blocks):
    evidence = []
    totals = {}
    for (a, b), records in blocks:
        require(
            not any(
                records[k].get("error") for k in (*p.b.bitext.ENCODERS, "assignment")
            ),
            "Missing arm",
        )
        counts, subsets = choices(records, len(a), len(b))
        evidence.append(counts)
        for k, links in subsets.items():
            totals.setdefault(k, Counter()).update(questions.classify(a, b, links)[0])
    return {
        "support": evidence,
        "methods": {
            k: {
                **r,
                "precision": questions.ratio(r["correct"], r["accepted"]),
                "coverage": r["accepted"] / r["sources"],
            }
            for k, r in totals.items()
        },
    }


def audit():
    sources = {}
    for name, obj in [
        ("price-transfer", trial.score()),
        ("belebele", questions.score()),
    ]:
        file = HERE / "results" / (name + ".json")
        require(obj == p.b.read(file), "Prior score")
        sources[name] = digest(file)
    _, _, groups = p.inventory()
    items = {
        name: [(groups[name], p.b.read(p.WORK / name)["cases"])] for name in p.NAMES
    }
    blocks, _ = p.b.inventory()
    items["belebele"] = [
        (group, p.b.read(p.b.WORK / f"{i}.json")["cases"])
        for i, group in enumerate(blocks)
    ]
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "sources": sources,
        "guard": GUARD,
        "results": {
            name: {
                key: evaluate((groups[key], rows[key]) for groups, rows in data)
                for key in p.VIEWS
            }
            for name, data in items.items()
        },
        "scope": "Post hoc. Intersect the actual assignment links with E5 or MiniLM standalone outputs. Estimate list support from agreement between both standalone outputs using the existing count rule only. These votes differ from strict anchors. No new calls, timing, promotion or claim of prospectivity. Questions are an earlier diagnostic, not new independent evidence.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
