"""Independently replay topic vetoes and report their cost and missed requests."""

import json
import math
from collections import Counter

import topic_scope_trial as t
from check import HERE, digest, require

from model_pool_mcp.qualification import seal

PIN = "8152963c6ced73997d60810bfe684a65cfe0bfad452fba2339b50f67e07fbf80"


def rank(row, variant, veto):
    values = row[variant]
    require(
        len(values) == 6
        and all(
            type(v) in (float, int) and math.isfinite(v) and abs(v) <= 1.00001
            for v in values
        ),
        "Bad similarities",
    )
    first, second, *_ = sorted(range(4), key=lambda j: -values[j])
    margin = values[first] - values[second]
    if veto and max(values[4:]) >= values[first]:
        return None, margin, "outside_catalogue"
    if margin < 0.01:
        return None, margin, "ambiguous"
    return first, margin, None


def verify_row(row, decision, names):
    require(
        len(row["support"]) == 2
        and all(type(x) in (float, int) and 0 <= x <= 1 for x in row["support"]),
        "Bad support",
    )
    top, _, reason = rank(row, "descriptions", True)
    if top is not None and row["support"][1] < 0.8:
        reason = "weak_support"
    expected = (
        {"status": "abstain", "reason": reason, "suggestion": None}
        if reason
        else {"status": "review", "suggestion": names[top]}
    )
    require(decision == expected, "Scope review differs")
    return int(top is not None)


def check_calls(calls, pairs):
    expected = [["embed", 1], ["embed", 1]] + (
        [["verify_claim", pairs]] if pairs else []
    )
    require(
        [c[:2] for c in calls] == expected
        and sum(c[1] for c in calls) <= 34
        and all(0 < c[2] <= 60 and 0 < c[3] <= 3072 * 1024 for c in calls)
        and sum(c[2] for c in calls) <= 240,
        "Cost or routing",
    )


def totals(calls):
    return {
        "calls": len(calls),
        "steps": sum(c[1] for c in calls),
        "seconds": sum(c[2] for c in calls),
        "peak_kib": max(c[3] for c in calls),
    }


def counts(pred, truth):
    accepted = [i for i, v in enumerate(pred) if v is not None]
    k = sum(pred[i] == truth[i] for i in accepted)
    wrong = len(accepted) - k
    named = sum(truth[i] in (4, 5) for i in accepted)
    unknown = sum(truth[i] in (6, 7) for i in accepted)
    return {
        "accepted": len(accepted),
        "correct": k,
        "wrong": wrong,
        "named": named,
        "unknown": unknown,
        "wrong_supported": wrong - named - unknown,
        "utility": k - 49 * wrong,
        "precision": k / len(accepted) if accepted else None,
        "coverage": len(accepted) / len(pred),
        "supported_recall": k / 64,
    }


def outcome(y, p):
    return "held" if p is None else "correct" if p == y else "wrong"


def compare(rows, truth):
    require(
        len(rows) == 128 and Counter(truth) == {j: 16 for j in range(8)}, "Panel size"
    )
    methods = {}
    for col, variant in enumerate(("names", "descriptions")):
        for veto in (False, True):
            arm = variant + ("_veto" if veto else "")
            ordered = [rank(r, variant, veto) for r in rows]
            direct = [v[0] for v in ordered]
            team = [
                p if rows[i]["support"][col] >= 0.8 else None
                for i, p in enumerate(direct)
            ]
            order = sorted(
                [i for i, v in enumerate(direct) if v is not None],
                key=lambda i: -ordered[i][1],
            )
            equal = [None] * len(truth)
            for i in order[: sum(v is not None for v in team)]:
                equal[i] = direct[i]
            methods[arm + "_e5"] = direct
            methods[arm + "_team"] = team
            methods[arm + "_matched"] = equal
    selected = methods["descriptions_veto_team"]
    paired = {}
    for name, p in methods.items():
        paired[name] = dict(
            Counter(
                outcome(y, a) + "_to_" + outcome(y, b)
                for y, a, b in zip(truth, p, selected, strict=True)
            )
        )
    return {
        "metrics": {k: counts(v, truth) for k, v in methods.items()},
        "paired": paired,
    }, methods


def diagnose(panel, truth, rows, methods):
    old = []
    for n in range(0, 96, 12):
        old += json.loads((t.t.WORK / "repeat" / f"{panel}-{n}.json").read_bytes())[
            "team"
        ]
    names = list(t.catalog(panel)[0])
    errors = []
    for i, rec in enumerate(old):
        p = methods["names_team"][i]
        require(
            rec["suggestion"] == (names[p] if p is not None else None)
            and abs(rec["support"] - rows[i]["support"][0]) < 1e-5
            and all(
                abs(x - y) < 1e-5
                for x, y in zip(rec["scores"], rows[i]["names"][:4], strict=True)
            ),
            "Historical replay",
        )
        if p is not None and p != truth[i]:
            errors.append(i)
    return {
        "previous": len(old),
        "errors": len(errors),
        "confusions": dict(
            Counter(f"{truth[i]}_as_{methods['names_team'][i]}" for i in errors)
        ),
        "retained_errors": {
            k: sum(v[i] is not None and v[i] != truth[i] for i in errors)
            for k, v in methods.items()
        },
    }


def evaluate(panel, items, report):
    truth = [r[1] for r in items]
    rows = []
    full = []
    matched = []
    selective = []
    reasons = Counter()
    for n in range(0, len(items), 16):
        path = t.ROOT / f"{panel}-{n}.json"
        data = json.loads(path.read_bytes())
        require(
            data["key"] == seal([panel, n, items[n : n + 16], PIN])
            and len(data["signals"]) == 16
            and ("selective" in data) == t.exposed(panel, n),
            "Block identity",
        )
        report["blocks"][path.name] = digest(path)
        expected = 0
        for row, d in zip(data["signals"], data["decisions"], strict=True):
            expected += verify_row(row, d, list(t.catalog(panel)[0]))
            reasons[d.get("reason", "review")] += 1
            rows.append(row)
        check_calls(data["paired"], 32)
        full.extend(data["paired"])
        if "selective" in data:
            check_calls(data["selective"], expected)
            matched.extend(data["paired"])
            selective.extend(data["selective"])
    result, methods = compare(rows, truth)
    if not panel.startswith("minds-"):
        result["previous"] = diagnose(panel, truth, rows, methods)
    result["reasons"] = dict(reasons)
    result["costs"] = {
        "all": totals(full),
        "matched": totals(matched),
        "selective": totals(selective),
    }
    return result


def main():
    data, sources = t.inventory()
    require(
        digest(t.PLAN) == PIN
        and t.freeze(data, sources) == json.loads(t.PLAN.read_bytes()),
        "Frozen plan",
    )
    report = {
        "plan": PIN,
        "blocks": {},
        "scorer": digest(HERE / "topic_scope_score.py"),
        "promotion": False,
    }
    panels = {p: evaluate(p, items, report) for p, items in data.items()}
    report["panels"] = panels

    def passed(panel):
        m = panel["metrics"]
        target = m["descriptions_veto_team"]
        return bool(
            target["precision"]
            and target["precision"] >= 0.98
            and all(
                target["utility"] > v["utility"]
                for k, v in m.items()
                if k == "names_team" or k.endswith(("_e5", "_matched"))
            )
        )

    report["follow_up"] = all(passed(panels["minds-" + lang]) for lang in ("pt", "en"))
    return report


if __name__ == "__main__":
    print(json.dumps(main(), indent=2, sort_keys=True))
