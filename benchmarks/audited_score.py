"""Cross-check process observations against the MCP reports before scoring links."""

import json
from collections import Counter, defaultdict
from pathlib import Path

import audited_pairs as t
import choice_transfer_score as baseline
import reciprocal_score as score
from check import HERE, LOCK, digest, require
from squad_context import read

from model_pool_mcp.qualification import seal

OUTPUT = HERE / "results/audited-pairs.json"


def audit_call(arm, block, item):
    direct = arm in t.bitext.ENCODERS or arm.endswith("-centered")
    allowed = [2] if direct else [2, 4] if arm in ("cascade", "assignment") else [4]
    trace = item["trace"]
    require(
        item["language"] == ("pt", "en")[block]
        and item["loads"] in allowed
        and item["steps"] == 1 + item["loads"] * 5 <= t.bitext.POLICY["max_steps"]
        and 0 < item["seconds"] <= t.bitext.POLICY["max_seconds"]
        and 0 < item["peak"] <= t.bitext.POLICY["max_mib"] * 1024
        and item["parity"] == (2 if not block and arm in t.PARITY else 0)
        and item["denials"] == 3
        and item["denied_steps"] == [6 if direct else 1, 0, 1]
        and isinstance(trace, str)
        and len(trace) == 64
        and all(c in "0123456789abcdef" for c in trace),
        "Call evidence",
    )
    return Counter(
        ask=1,
        preview=1,
        denials=3,
        parity=item["parity"],
        charged_denials=sum(item["denied_steps"]),
        loads=item["loads"],
        parity_loads=item["parity"] * item["loads"],
        abstentions=int("abstention" in item),
    )


def gates(methods):
    return {
        arm: [
            name
            for name, flag in (
                ("precision", not m["accepted"] or 50 * m["wrong"] > m["accepted"]),
                ("coverage", 2 * m["accepted"] < m["sources"]),
                ("loss", 2 * m["loss"] > m["sources"]),
                (
                    "control",
                    any(x["loss"] <= m["loss"] for k, x in methods.items() if k != arm),
                ),
            )
            if flag
        ]
        for arm, m in methods.items()
    }


def report():
    pin = t.pin()
    receipt = read(t.WORK / "seal")
    require(pin == read(t.PLAN) and receipt["plan"] == digest(t.PLAN), "Study changed")
    _, _, cases = t.inventory()
    require(seal(cases) == pin["partition"], "Inventory")
    totals = Counter()
    observations = defaultdict(lambda: defaultdict(list))
    costs = defaultdict(lambda: defaultdict(list))
    conflicts = defaultdict(lambda: defaultdict(Counter))
    runs = []
    for i, (case, sha) in enumerate(zip(cases, receipt["files"], strict=True)):
        file = t.WORK / f"{i}.json"
        log = t.WORK / f"{i}.events"
        err = t.WORK / f"{i}.stderr"
        require(digest(file) == sha, "Changed prediction")
        row = read(file)
        app, block, view, a, b = case
        require(
            row["case"] == seal(case)
            and 0 < row["seconds"] <= pin["case_seconds"]
            and len(a) == len(b) == 80
            and len(set(a) & set(b)) == pin["views"][view]
            and row["events"] == digest(log)
            and row["stderr"] == digest(err)
            and row["protocol"] == t.VERSION
            and set(row["outputs"]) == set(t.ARMS) | {"lexical"},
            "Case",
        )
        counts = Counter()
        for arm, item in row["outputs"].items():
            actions = score.actions(a, b, item["links"])
            for name in (app, "pooled"):
                observations[name, view][arm].extend(actions)
            if arm == "lexical":
                continue
            require(
                bool(item["links"]) != bool(item.get("abstention")), "Empty response"
            )
            counts.update(audit_call(arm, block, item))
            for name in (app, "pooled"):
                costs[name, view][arm].append(
                    {k: v for k, v in item.items() if k != "links"}
                )
        observed = t.events(
            log, 1, counts["parity"] // 2, counts["loads"] + counts["parity_loads"]
        )
        require(row["observed"] == observed, "Observer mismatch")
        runs.append(
            {k: row[k] for k in ("case", "events", "stderr", "seconds", "observed")}
            | {"app": app, "view": view, "block": block}
        )
        totals.update(counts)
        for label, group in baseline.conflicts(a, b, row["outputs"]).items():
            for name in (app, "pooled"):
                conflicts[name, view][label].update(group)
    results = {}
    for (app, view), arms in observations.items():
        methods = {k: baseline.assess(v) for k, v in arms.items()}
        results.setdefault(app, {})[view] = {
            "methods": methods,
            "gates": gates(methods),
            "conflicts": conflicts[app, view],
            "assignment_vs": {
                k: score.contrast(arms["assignment"], v)
                for k, v in arms.items()
                if k != "assignment"
            },
            "costs": costs[app, view],
            "efficiency": {
                k: baseline.efficiency(rows, methods[k]["correct"])
                for k, rows in costs[app, view].items()
            },
        }
    return {
        "protocol": LOCK,
        "receipt": receipt,
        "scorer": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in ("choice_transfer_score.py", "reciprocal_score.py")
        },
        "transport": t.VERSION,
        "runs": runs,
        "counts": totals,
        "results": results,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
