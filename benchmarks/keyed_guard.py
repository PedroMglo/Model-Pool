"""Descriptive counterfactual on known blocks. Keep primary links unchanged."""

import json
from collections import Counter
from pathlib import Path

import keyed_score
import keyed_trial as k
from check import HERE, digest, require

from model_pool_mcp.alignment_policy import required_support

BASE = HERE / "results/keyed.json"
GUARD = {"minimum_pairs": 3, "longer_list_divisor": 8}


def replay():
    require(k.b.read(BASE) == keyed_score.score(), "Base")
    cases, _ = k.inventory()
    groups = {name: k.old.inputs(name)[1] for name in k.NAMES}
    results = {v: Counter() for v in k.t.VIEWS}
    for j, (name, i, view, cols) in enumerate(cases):
        row = k.b.read(k.WORK / str(j))["row"]
        keys = groups[name][i][view]
        peer = row["reason"] == "reviewed"
        skipped = peer and len(row["links"]) < required_support(GUARD, *map(len, keys))
        suggestions = {
            (link["source_index"], link["target_index"]) for link in row["suggestions"]
        }
        correct = sum(keys[0][u] == keys[1][v] for u, v in suggestions)
        results[view].update(
            {
                "blocks": 1,
                "peer": int(peer),
                "skipped": int(skipped),
                "saved_steps": k.cost(cols)[1] * skipped,
                "saved_loads": sum((4 * len(z) + 127) // 128 for z in keys) * skipped,
                "correct_kept": correct * int(not skipped),
                "wrong_kept": (len(suggestions) - correct) * int(not skipped),
                "correct_lost": correct * skipped,
                "wrong_prevented": (len(suggestions) - correct) * skipped,
            }
        )
    return {
        "guard": GUARD,
        "replay": digest(BASE),
        "script": digest(Path(__file__)),
        "reference": digest(HERE / "commerce-design.json"),
        "results": results,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2, allow_nan=False))
