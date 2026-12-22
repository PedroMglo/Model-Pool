"""Reconstruct strict group decisions independently from sealed raw reciprocal links."""

import json
from collections import Counter
from pathlib import Path

import record_probe as r
from belebele_score import classify
from check import LOCK, digest, require

b, f = r.b, r.f


def project(chunk, raw, row):
    left = sorted(x for x, _ in chunk)
    right = sorted(y for _, y in chunk)
    n = r.RULE["size"]
    counts = Counter((i // n, j // n) for i, j in raw["links"])
    keep = {key for key, count in counts.items() if count >= r.RULE["minimum"]}
    fields = sorted([i, j] for i, j in raw["links"] if (i // n, j // n) in keep)
    require(
        sorted(map(list, keep)) == row["links"]
        and row.get("fields", []) == fields
        and (row["status"] == ("ok" if keep else "abstain"))
        and all(row[k] == raw[k] for k in ("steps", "loads")),
        "Mismatch with ungrouped inference",
    )
    proposals = set(map(tuple, chunk))
    links = {(left[i], right[j]) for i, j in keep}
    return sorted(links & proposals), len(links - proposals)


def score():
    plan = b.read(r.PLAN)
    original = b.read(r.ORIGINAL)
    require(
        plan["protocol"] == LOCK
        and plan["adapter"] == digest(Path(r.__file__))
        and plan["original"] == digest(r.ORIGINAL)
        and r.receipt() == b.read(r.ROOT / "seal")
        and r.source.score() == original
        and plan["rule"] == r.RULE
        and plan["arm"] == r.ARM,
        "Integrity",
    )
    results = {}
    groups, _ = f.inventory()
    for view in f.q.VIEWS:
        counts = Counter()
        total = Counter()
        for i, group in enumerate(groups):
            old = b.read(f.ROOT / str(i))["cases"][view]
            new = b.read(r.ROOT / str(i))["cases"][view]
            chunks = f.chunks(f.proposals(i, view))
            links = []
            for j, (chunk, raw, row) in enumerate(zip(chunks, old, new, strict=True)):
                matched, extra = project(chunk, raw[r.ARM], row)
                links.extend(matched)
                require(
                    row["controls"] == 2
                    and row["parity"] == [True] * (3 if i == j == 0 else 0)
                    and row["seconds"] > 0,
                    "Control",
                )
                counts.update(
                    {k: row[k] for k in ("steps", "loads", "seconds", "controls")}
                )
                counts.update(
                    {
                        "batches": 1,
                        "parity": len(row["parity"]),
                        "outside": extra,
                        "refusals": int(row["status"] == "abstain"),
                        "proposals": len(chunk),
                    }
                )
            stats = classify(*group[view], links)[0]
            require(
                stats == original["blocks"][view][i]["methods"][r.ARM]["4"], "Replay"
            )
            total.update(stats)
        results[view] = {"observed": dict(counts), "scores": dict(total)}
    return {
        "plan": digest(r.PLAN),
        "scorer": digest(Path(__file__)),
        "seal": digest(r.ROOT / "seal"),
        "results": results,
        "scope": "Strict grouped E5 on known batches. Reconstructed evidence and per-batch loads and steps agree with reciprocal inference. Scores retain only links confirming a prior proposal. Outside links are reported separately. Replay, no promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
