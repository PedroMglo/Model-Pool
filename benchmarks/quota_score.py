"""Audit stability of candidate verification when batches change."""

import json
from collections import Counter
from pathlib import Path

import quota_trial as q
from check import LOCK, digest, require

b, f, s = q.b, q.f, q.audit.scorer


def block(i, keys, view, mode, rows):
    prior = q.p.prior(i, view, q.ARM)
    solo = q.audit.confirmed(i, view, q.ARM, False)
    team = q.audit.confirmed(i, view, q.ARM, True)
    options = q.choose(i, view, mode)
    kept = set(map(tuple, options))
    require(
        kept <= set(map(tuple, prior["links"])) and len(kept) == len(options),
        "Candidate mismatch",
    )
    chunks = f.chunks(options)
    cost = Counter({k: prior[k] for k in ("steps", "seconds", "loads")})
    accepted = set()
    for chunk, row in zip(chunks, rows, strict=True):
        matched, outside = s.verify_chunk(chunk, row)
        accepted.update(matched)
        cost.update({k: row[k] for k in ("steps", "seconds", "loads", "controls")})
        cost["outside"] += outside
    require(cost["steps"] <= q.p.LIMIT, "Budget")
    stats, right, wrong = s.classify(*keys, accepted)
    require(
        q.audit.counts(keys, accepted).items() <= stats.items(), "Independent count"
    )
    _, original, errors = s.classify(*keys, solo)
    _, _, remaining = s.classify(*keys, team)
    return {
        **stats,
        **cost,
        "proposals": len(options),
        "batches": len(rows),
        "recovered": len(right - original),
        "lost": len(original - right),
        "errors_prevented": len(errors - wrong),
        "errors_introduced": len(wrong - errors),
        "also_prevented": len((errors - remaining) - wrong),
        "omitted_before_check": len(solo - kept),
        "changed_within_pool": len((solo & kept) ^ accepted),
    }


def score():
    plan = b.read(q.PLAN)
    require(
        plan["protocol"] == LOCK
        and plan["adapter"] == digest(Path(q.__file__))
        and plan["reference"] == digest(q.SOURCE)
        and q.audit.score() == b.read(q.SOURCE)
        and plan["batches"]
        == b.seal(
            [
                q.choose(i, v, m)
                for i in range(b.BLOCKS)
                for v in f.q.VIEWS
                for m in q.MODES
            ]
        )
        and q.receipt() == b.read(q.ROOT / "seal"),
        "Integrity",
    )
    groups, _ = f.inventory()
    previous = b.read(q.audit.REPORT)["results"]
    results = {}
    for view in f.q.VIEWS:
        base = previous[view][q.ARM]
        out = {m: base[m] for m in ("solo", "team")}
        for mode in q.MODES:
            rows = [
                block(
                    i, g[view], view, mode, b.read(q.ROOT / str(i))["cases"][view][mode]
                )
                for i, g in enumerate(groups)
            ]
            reference = "solo" if mode == "shuffle" else "team"
            require(
                all(
                    x["proposals"] == y[reference]["proposals"]
                    for x, y in zip(rows, base["blocks"], strict=True)
                ),
                "Size",
            )
            out[mode] = {**s.summary(rows), "blocks": rows}
        results[view] = out
    a = results["partial"]
    return {
        "plan": digest(q.PLAN),
        "scorer": digest(Path(__file__)),
        "seal": digest(q.ROOT / "seal"),
        "matches_team": {
            m: a[m]["also_prevented"] == 2 and a[m]["loss"] <= a["team"]["loss"]
            for m in q.MODES
        },
        "results": results,
        "scope": "Post hoc. One deterministic draw per block. Also prevented counts original errors removed by both team and control. Quota requires known pool sizes. Recorded model time and cost exclude deriving these sizes. No promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
