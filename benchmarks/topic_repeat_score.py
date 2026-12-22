"""Recompute fixed and volume-matched choices from the second topic trial."""

import json
import math
from copy import deepcopy

import topic_repeat as r
from check import HERE, digest, require
from topic_score import counts, ranking

from model_pool_mcp.qualification import seal


def audit(row, labels):
    calls = row["costs"]
    require(
        [c[:2] for c in calls] == [["embed", 1], ["embed", 1], ["verify_claim", 12]]
        and all(0 < c[2] <= 60 and 0 < c[3] <= 3072 * 1024 for c in calls),
        "Call budgets",
    )
    require(len(row["team"]) == 12, "Team size")
    items = []
    for i, rec in enumerate(row["team"]):
        top, cosine, gap = ranking(rec["scores"], -1.00001)
        support = rec["support"]
        require(
            type(support) in (float, int)
            and math.isfinite(support)
            and 0 <= support <= 1,
            "Invalid support",
        )
        keep = gap >= 0.01 and support >= 0.8
        require(
            rec["index"] == i
            and rec["proposed"] == labels[top]
            and rec["suggestion"] == (labels[top] if keep else None)
            and rec["status"] == ("review" if keep else "abstain"),
            "Team choice",
        )
        items.append((top, cosine, gap, support, keep))
    return items


def compare(rows, truth, quota):
    require(
        len(rows) == len(truth) == 96 and truth.count(None) == 32 and 0 < quota <= 96,
        "Panel",
    )

    def select(column, n):
        order = sorted(range(len(rows)), key=lambda i: -rows[i][column])
        answers = [None] * len(rows)
        for i in order[:n]:
            answers[i] = rows[i][0]
        return counts(truth, answers)

    team = counts(truth, [a[0] if a[4] else None for a in rows])
    return {
        "gap": select(2, quota),
        "cosine": select(1, quota),
        "support": select(3, quota),
        "original_team": team,
        "gap_at_team_volume": select(2, team["accepted"]),
    }


def controls(row, labels):
    rejected = []
    for name, change in (
        ("unmeasured verification", lambda d: d["costs"].pop()),
        ("short batch", lambda d: d["team"].pop()),
        ("bad order", lambda d: d["team"].reverse()),
        ("unsupported choice", lambda d: d["team"][0].update(suggestion="unknown")),
        ("invalid cosine", lambda d: d["team"][0]["scores"].__setitem__(1, 2.0)),
        ("invalid support", lambda d: d["team"][0].update(support=-1)),
    ):
        altered = deepcopy(row)
        change(altered)
        try:
            audit(altered, labels)
        except ValueError:
            rejected.append(name)
        else:
            raise ValueError(name)
    return rejected


def main():
    raw, groups, plan = r.prepare()
    require(
        digest(r.PLAN)
        == "aa2918ed756078069b5c3f349bfdd6e9e03d0de6c29a434d79ee7e615adea035"
        and plan == json.loads(r.PLAN.read_bytes()),
        "Protocol drift",
    )
    results = {
        "plan": digest(r.PLAN),
        "scorer": digest(HERE / "topic_repeat_score.py"),
        "panels": {},
        "blocks": {},
        "promotion": False,
    }
    for group, ids in groups.items():
        categories = [item[0] for item in r.t.GROUPS[group][:4]]
        for lang in r.t.m.LOCALES:
            key = f"{group}-{lang}"
            labels = [item[1 + (lang == "en")] for item in r.t.GROUPS[group][:4]]
            truth = []
            for idx in ids:
                topic = raw[lang][idx]["scenario"]
                truth.append(categories.index(topic) if topic in categories else None)
            rows = []
            cost = []
            for pos in range(0, len(ids), 12):
                path = r.FOLDER / f"{key}-{pos}.json"
                batch = json.loads(path.read_bytes())
                require(
                    batch["plan"] == results["plan"]
                    and batch["block"] == seal([group, lang, ids[pos : pos + 12]]),
                    "Block identity",
                )
                results["blocks"][path.name] = digest(path)
                rows.extend(audit(batch, labels))
                cost.extend(batch["costs"])
                if "rejected" not in results:
                    results["rejected"] = controls(batch, labels)
            metrics = compare(rows, truth, r.QUOTAS[key])
            results["panels"][key] = {
                "metrics": metrics,
                "e5_seconds": sum(c[2] for c in cost if c[0] == "embed"),
                "team_seconds": sum(c[2] for c in cost),
                "peak_kib": max(c[3] for c in cost),
            }
    return results


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, sort_keys=True))
