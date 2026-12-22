"""Separate rejected proposals from changes in competition among field values."""

import json
from collections import Counter
from pathlib import Path

import single_fields_score as scorer
from check import HERE, digest, require

p = scorer.p
b, f = p.b, p.f
REPORT = HERE / "results/single-fields.json"


def confirmed(i, view, arm, team):
    prior = p.prior(i, view, "consensus" if team else arm)
    rows = b.read((f.ROOT if team else p.ROOT) / str(i))["cases"][view]
    links = set()
    for chunk, row in zip(
        f.chunks(prior["links"]), rows if team else rows[arm], strict=True
    ):
        pairs = row[arm]["links"] if team else row.get("fields", [])
        # Reconstruct each source field's destination without using record links.
        targets = {a: z for a, z in pairs}
        require(len(targets) == len(pairs) == len(set(targets.values())), "Reused line")
        left, right = [sorted(col) for col in zip(*chunk, strict=True)]
        for x, y in chunk:
            a, z = left.index(x) * 4, right.index(y) * 4
            if {targets.get(a + t) for t in range(4)} == set(range(z, z + 4)):
                links.add((x, y))
    return links


def counts(keys, links):
    a, z = keys
    correct = sum(a[i] == z[j] for i, j in links)
    wrong = len(links) - correct
    omitted = len((set(a) & set(z)) - {a[i] for i, _ in links})
    return {
        "correct": correct,
        "wrong": wrong,
        "accepted": len(links),
        "missed": omitted,
        "loss": 10 * wrong + omitted,
    }


def audit(view, arm, rows, groups, fields):
    totals = {k: Counter() for k in ("solo", "late", "team", "identical")}
    effects = Counter()
    for i, group in enumerate(groups):
        keys = group[view]
        candidates = set(map(tuple, p.prior(i, view, "consensus")["links"]))
        solo = set(map(tuple, p.prior(i, view, arm)["links"]))
        require(candidates <= solo, "Consensus includes novel pairs")
        start = confirmed(i, view, arm, False)
        late = start & candidates
        end = confirmed(i, view, arm, True)
        values = [
            [sorted(s.casefold() for s in fields[lang][x]) for x in side]
            for lang, side in zip(("eng", "por"), keys, strict=True)
        ]
        same = {(a, z) for a, z in solo if values[0][a] == values[1][z]}
        for key, pairs in (
            ("solo", start),
            ("late", late),
            ("team", end),
            ("identical", same),
        ):
            stats = counts(keys, pairs)
            if key in ("solo", "team"):
                require(all(rows[i][key][k] == v for k, v in stats.items()), "Original")
            totals[key].update(stats)
        for label, pairs in (
            ("veto", start - late),
            ("lost", late - end),
            ("gained", end - late),
        ):
            stats = counts(keys, pairs)
            for k in ("correct", "wrong"):
                effects[label + "_" + k] += stats[k]
    for k in ("correct", "wrong"):
        require(
            totals["solo"][k]
            - effects["veto_" + k]
            - effects["lost_" + k]
            + effects["gained_" + k]
            == totals["team"][k],
            "Decomposition",
        )
    return {"counts": totals, "effects": effects}


def score():
    data = b.read(REPORT)
    require(scorer.score() == data, "Source")
    groups, fields = f.inventory()
    rows = {
        v: {
            arm: audit(v, arm, entry["blocks"], groups, fields)
            for arm, entry in arms.items()
        }
        for v, arms in data["results"].items()
    }
    return {
        "adapter": digest(Path(__file__)),
        "source": digest(REPORT),
        "results": rows,
        "scope": "Post hoc. In these batches all consensus proposals belong to both individual sets. Late intersects the already verified solo links with consensus proposals. Team verifies the smaller pool instead. Lost and gained reflect changed competitors or batching. Identical uses only casefolded unordered option equality on solo proposals. Derived decisions, no new timing or promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
