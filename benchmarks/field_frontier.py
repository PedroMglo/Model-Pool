"""What can collaborating field encoders recover that neither solo could deliver?"""

import json
from collections import Counter, defaultdict
from pathlib import Path

import field_disagreement as d
from check import HERE, digest, require
from commerce_audit import groups, recount
from history_score import exact

CONTROLS = (*d.ARMS, "exact", "lexical_fields")
TEAMS = ("union", d.ARMS[0] + "/selective", d.ARMS[1] + "/selective")
BASE = HERE / "results/field-disagreement.json"
FRESH = HERE / "results/density.json"


def references(keys, cols):
    fields = [[x for i, x in enumerate(column) if i % 5] for column in cols]
    records = [[tuple(col[i : i + 4]) for i in range(0, len(col), 4)] for col in fields]
    return {
        "exact": recount(keys, exact(*records)),
        "lexical_fields": recount(keys, groups(d.b.bitext.lexical(*fields))),
    }


def compare(methods, team):
    control = [methods[k] for k in CONTROLS]
    row = methods[team]
    n = row["available"]
    require(
        all(r["available"] == n and r["correct"] <= n for r in control + [row]),
        "Availability",
    )
    # Only non-empty jobs may count as complete. Every wrong link invalidates a list.
    best = max((r["correct"] for r in control if not r["wrong"]), default=0)
    value = row["correct"] if not row["wrong"] else 0
    return Counter(
        blocks=1,
        available=n,
        empty=int(n == 0),
        team_full=int(n > 0 and value == n),
        single_full=int(n > 0 and best == n),
        only_team=int(n > 0 and value == n and best < n),
        only_single=int(n > 0 and best == n and value < n),
        higher_clean=int(value > best),
        lower_clean=int(value < best),
        clean_matches=value,
        oracle_clean=best,
        wrong_lists=int(row["wrong"] > 0),
        unanswered=int(row["accepted"] == 0),
    )


def summary(blocks):
    result = {}
    for team in TEAMS:
        counts = Counter()
        exclusive = []
        for i, case in enumerate(blocks):
            comparison = compare(case, team)
            counts.update(comparison)
            if comparison["only_team"] or comparison["only_single"]:
                exclusive.append(
                    {
                        "block": i,
                        "available": case[team]["available"],
                        "methods": {
                            k: {
                                f: case[k][f]
                                for f in (
                                    "correct",
                                    "wrong",
                                    "steps",
                                    "loads",
                                    "seconds",
                                )
                                if f in case[k]
                            }
                            for k in (*CONTROLS, team)
                        },
                    }
                )
        costs = {}
        for arm in d.ARMS:
            added = sum(x[team]["correct"] - x[arm]["correct"] for x in blocks)
            delta = sum(x[team]["seconds"] - x[arm]["seconds"] for x in blocks)
            costs[arm] = {
                "net_correct": added,
                "seconds": delta,
                "net_wrong": sum(x[team]["wrong"] - x[arm]["wrong"] for x in blocks),
                "seconds_per_net_correct": delta / added if added > 0 else None,
            }
        result[team] = {"counts": counts, "marginal": costs, "exclusive": exclusive}
    return result


def score():
    data = defaultdict(list)
    require(d.score() == d.b.read(BASE), "Replay")
    for study, v, keys, cols, rows in d.evidence():
        direct = d.audit(keys, cols, rows)["methods"]
        data[study + "/" + v].append({**direct, **references(keys, cols)})
    fresh = d.b.read(FRESH)
    require(
        fresh["receipt"]["plan"] == digest(HERE / "density-plan.json")
        and not fresh["promotion"],
        "Study",
    )
    for v, rows in fresh["blocks"].items():
        data["density/" + v] = [r["methods"] for r in rows]
    return {
        "sources": [digest(p) for p in (BASE, FRESH)],
        "adapter": digest(Path(__file__)),
        "controls": list(CONTROLS),
        "definition": "Secondary paired diagnostic. Full means a non-empty list with all available translations and no mistakes. Oracle compares against the best error-free solo or lexical control on each block after seeing the answer. Reject entire lists containing an error. Durations sum original calls without controller cost. No independent decisions.",
        "results": {k: summary(v) for k, v in sorted(data.items())},
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, allow_nan=False, indent=2))
