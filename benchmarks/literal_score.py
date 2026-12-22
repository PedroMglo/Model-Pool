"""Independent checks for the installed literal constraint diagnostic."""

import json
import re
from collections import Counter
from statistics import median

import literal_trial as trial
from check import digest, require

from model_pool_mcp.qualification import seal


def mentions(text, refs):
    # All references in this probe are ASCII command names or long options.
    spans = []
    for ref in refs:
        m = re.search(r"(?<![\w-])" + re.escape(ref) + r"(?![\w-])", text)
        if not m:
            return None
        spans.append({"start": m.start(), "end": m.end()})
    return spans


def audit(case, arms):
    require(set(arms) == set(trial.ARMS), "Missing method")
    for name, row in arms.items():
        req = trial.request(case, name)
        peak = row["peak"]
        require(
            row["input"] == seal(req)
            and row["checked"] is case["parity"]
            and row["loads"] in (0, 1)
            and 0 < row["seconds"] <= trial.POLICY["max_seconds"]
            and (
                0 < peak <= trial.POLICY["max_mib"] * 1024
                if row["loads"]
                else peak == 0
            )
            and (row["top"] is None or type(row["top"]) is int and 0 <= row["top"] < 8),
            "Observation",
        )
    hits = {
        idx: m
        for idx, text in enumerate(case["passages"])
        if (m := mentions(text, case["refs"]))
    }
    prior = arms["prior"]["top"]
    kept = prior if prior in hits else None
    guard = arms["guard"]
    require(
        guard["top"] == kept and guard["loads"] <= arms["prior"]["loads"],
        "Changed selection",
    )
    require(guard.get("proof") == hits.get(kept), "Wrong evidence")
    if not hits:
        require(not guard["loads"], "Avoidable inference")
    return {
        "guard": kept,
        "prior": prior,
        "unique": next(iter(hits)) if len(hits) == 1 else None,
    }


def score():
    pin, cases = trial.plan()
    root = trial.WORK
    stamp = json.loads((root / "seal").read_bytes())
    require(
        json.loads(trial.PLAN.read_bytes()) == json.loads(json.dumps(pin))
        and stamp["plan"] == digest(trial.PLAN),
        "Plan",
    )
    folder = root / "packets"
    require(set(stamp["files"]) == {c["id"] + ".json" for c in cases}, "Inventory")
    expected = Counter(server=1)
    results = {}
    for case in cases:
        f = folder / (case["id"] + ".json")
        require(digest(f) == stamp["files"][f.name], "Packet")
        arms = json.loads(f.read_bytes())
        decisions = audit(case, arms)
        batch = results.setdefault(case["language"], {}).setdefault(case["track"], {})
        for name, choice in decisions.items():
            summary = batch.setdefault(name, {"correct": 0, "wrong": 0, "withheld": 0})
            verdict = (
                "withheld"
                if choice is None
                else "correct"
                if choice == case["gold"]
                else "wrong"
            )
            summary[verdict] += 1
            if name in arms:
                r = arms[name]
                expected["worker"] += r["loads"] * (3 if r["checked"] else 1)
                expected["cli"] += int(r["checked"])
                summary["loads"] = summary.get("loads", 0) + r["loads"]
                summary["max_rss_kib"] = max(summary.get("max_rss_kib", 0), r["peak"])
                summary.setdefault("timing", []).append(r["seconds"] * 1000)
    expected["started"] = sum(expected.values())
    require(
        expected
        == stamp["events"]
        == Counter((folder / "events").read_text().splitlines()),
        "Process audit",
    )
    for lang in results.values():
        for track in lang.values():
            for name in trial.ARMS:
                row = track[name]
                times = row.pop("timing")
                row["total_ms"] = sum(times)
                row["median_ms"] = median(times)
    return {
        "plan": stamp["plan"],
        "predictions": digest(root / "seal"),
        "events": expected,
        "results": results,
        "protocol": pin["protocol"],
        "wheel": pin["wheel"],
        "scope": pin["scope"],
        "post_filter_agreements": len(cases),
        "parity_per_interface": expected["cli"],
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
