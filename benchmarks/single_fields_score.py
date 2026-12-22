"""Join sealed single-encoder checks to the same labels as the two-encoder controls."""

import json
from collections import Counter

import single_fields as p
from belebele_score import classify, ratio
from check import HERE, LOCK, digest, require
from paired import interval

b, f, r = p.b, p.f, p.r


def verify_chunk(chunk, row):
    left = sorted(x for x, _ in chunk)
    right = sorted(y for _, y in chunk)
    counts = Counter((i // 4, j // 4) for i, j in row.get("fields", []))
    require(
        all(v == 4 for v in counts.values())
        and sorted(map(list, counts)) == row["links"]
        and row["controls"] == 2
        and row["parity"] == []
        and row["steps"] == 2 * ((len(chunk) + 3) // 4) + 1
        and row["loads"] == 2
        and row["seconds"] > 0,
        "Evidence and cost",
    )
    proposed = set(map(tuple, chunk))
    records = {(left[i], right[j]) for i, j in counts}
    return sorted(proposed & records), len(records - proposed)


def block(i, view, arm, keys, team):
    prior = p.prior(i, view, "consensus" if team else arm)
    batches = b.read((f.ROOT if team else p.ROOT) / str(i))["cases"][view]
    if not team:
        batches = batches[arm]
    cost = Counter({k: prior[k] for k in ("steps", "seconds", "loads")})
    cost["proposals"] = len(prior["links"])
    links = []
    for chunk, item in zip(f.chunks(prior["links"]), batches, strict=True):
        if team:
            row = item[arm]
            support = r.source.support(chunk, row["links"])
            matched = [pair for pair, n in zip(chunk, support, strict=True) if n == 4]
        else:
            row = item
            matched, outside = verify_chunk(chunk, row)
            cost["outside"] += outside
        links.extend(matched)
        cost.update({k: row[k] for k in ("steps", "seconds", "loads")})
        cost["batches"] += 1
    require(cost["steps"] <= p.LIMIT, "Budget")
    scores, right, wrong = classify(*keys, links)
    if team:
        require(
            scores == b.read(r.ORIGINAL)["blocks"][view][i]["methods"][arm]["4"],
            "Reconstruction",
        )
    return {**scores, **cost}, right, wrong


def summary(rows):
    counts = Counter()
    for row in rows:
        counts.update(row)
    return {
        **counts,
        "precision": ratio(counts["correct"], counts["accepted"]),
        "coverage": counts["accepted"] / counts["sources"],
        "max_steps": max(x["steps"] for x in rows),
        "passing": sum(
            x["accepted"] > 0 and 100 * x["correct"] >= 98 * x["accepted"] for x in rows
        ),
    }


def compare(groups, view, arm):
    rows = []
    for i, group in enumerate(groups):
        alone, a, wa = block(i, view, arm, group[view], False)
        team, t, wt = block(i, view, arm, group[view], True)
        rows.append(
            {
                "solo": alone,
                "team": team,
                "changes": {
                    "recovered": len(t - a),
                    "lost": len(a - t),
                    "shared_correct": len(t & a),
                    "errors_prevented": len(wa - wt),
                    "errors_introduced": len(wt - wa),
                    "shared_errors": len(wa & wt),
                    "saved": alone["loss"] - team["loss"],
                },
            }
        )
    changes = Counter()
    for x in rows:
        changes.update(x["changes"])
    return {k: summary([x[k] for x in rows]) for k in ("solo", "team")} | {
        "changes": dict(changes),
        "saved_per_source_interval": interval(
            [
                (i, x["changes"]["saved"], x["solo"]["sources"])
                for i, x in enumerate(rows)
            ]
        ),
        "blocks": rows,
    }


def score():
    plan = b.read(p.PLAN)
    require(
        plan["protocol"] == LOCK
        and plan["proposals"] == p.proposals()
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and p.receipt() == b.read(p.ROOT / "seal")
        and plan["control"] == digest(p.CONTROL)
        and p.replay.score() == b.read(p.CONTROL),
        "Receipt",
    )
    groups, _ = f.inventory()
    results = {
        v: {arm: compare(groups, v, arm) for arm in f.METHODS} for v in f.q.VIEWS
    }
    primary = results["partial"][r.ARM]["team"]
    return {
        "plan": digest(p.PLAN),
        "seal": digest(p.ROOT / "seal"),
        "gates": {
            "lower_loss": all(
                primary["loss"] < x["solo"]["loss"] for x in results["partial"].values()
            ),
            "precision": primary["passing"] == b.BLOCKS,
            "disjoint": not results["disjoint"][r.ARM]["team"]["accepted"],
        },
        "results": results,
        "scope": "Post hoc. Team uses consensus first, solo uses the same encoder throughout. Times combine earlier proposals and separate field runs. Outside links excluded. Known populations, dependent views.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
