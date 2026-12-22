"""Audit P02 service dependencies offline. Never launch servers or read credentials."""

import hashlib
import json
from collections import Counter
from itertools import combinations
from pathlib import Path

import agent_inventory as inventory
from check import HERE, LOCK, digest, require

INDEX = HERE / "agent-files.json"


def services(names, size):
    require(
        isinstance(names, list)
        and len(names) == size
        and all(isinstance(s, str) and s and s.strip() == s for s in names)
        and len(set(names)) == size,
        "Invalid service list",
    )
    return set(names)


def screen(groups, candidates):
    seen = set()
    union = set()
    filtered = []
    sizes = Counter()
    for width, group in groups:
        primary = services(group["servers"], width)
        for row in group["tasks"]:
            key = row["task_id"]
            require(key and key not in seen, "Duplicate or empty identifier")
            seen.add(key)
            extra = services(row["distraction_servers"], 10)
            require(primary.isdisjoint(extra), "Primary repeated as distractor")
            union.update(primary | extra)
            if primary <= candidates:
                filtered.append(extra - candidates)
                sizes[width] += 1
    require(0 < len(filtered) <= 16, "Unexpected screening population")
    # Enumerate at most 2^16 bundles in the primary subset. Keep ties anonymous.
    minimum = []
    for k in range(1, len(filtered) + 1):
        widths = Counter(len(set.union(*pick)) for pick in combinations(filtered, k))
        minimum.append(
            {"tasks": k, "extra_services": min(widths), "ties": widths[min(widths)]}
        )
    return {
        "tasks": len(seen),
        "service_names": len(union),
        "primary_subset": len(filtered),
        "primary_widths": {str(k): v for k, v in sizes.items()},
        "subset_without_extra_services": filtered.count(set()),
        "minimum_additional_names": minimum,
    }


def report():
    index = json.loads(INDEX.read_text())
    require(json.loads(json.dumps(inventory.run())) == index, "Inventory changed")
    groups = []
    for key, entry in index["P02"]["files"].items():
        raw = (inventory.DATA / "P02" / Path(key).name).read_bytes()
        doc = json.loads(raw)
        require(hashlib.sha256(raw).hexdigest() == entry["sha256"], "Task blob changed")
        groups.extend((entry["server_count"], group) for group in doc["server_tasks"])
    result = screen(groups, set(index["P02"]["primary_filter"]))
    require(result["tasks"] == index["P02"]["unique"], "Incomplete population")
    return {
        "protocol": LOCK,
        "inventory": digest(INDEX),
        "adapter": digest(Path(__file__)),
        "screen": result,
        "executed": 0,
        "scope": "Service names only. Every distractor retained. Ties count subsets of tasks. No authorization, availability, cost or eligibility inferred.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
