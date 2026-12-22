"""Audit an alternative reading list within each stored three-passage budget."""

import json
from pathlib import Path

import meeting_pairs as replay
import meeting_stop as trial
from check import HERE, LOCK, digest, require, verify
from paired import paired

q, s = trial.q, trial.s


def cost(hits):
    return sum(hi - lo for _, _, lo, hi in hits)


def choose(context, rank):
    """Keep the lead. Admit ranked alternatives while a full list still fits."""
    require(len(context) == 3 and rank and rank[0] in context, "Anchor")
    lead = rank[0]
    neighbours = sorted(context, key=lambda h: (abs(h[0] - lead[0]), h[0]))
    options = [lead]
    for hit in [*rank[1:], *neighbours]:
        if hit not in options:
            options.append(hit)
    for i, a in enumerate(options[1:], 1):
        for b in options[i + 1 :]:
            proposed = [lead, a, b]
            if cost(proposed) <= cost(context):
                return sorted(proposed)
    raise ValueError("Missing feasible baseline")


def features(hits, ranges, windows):
    turns = trial.touched(hits, ranges)
    stats = trial.metrics.compare(turns, windows)
    return {
        "hit": int(stats["tp"] > 0),
        "contained": int(stats["contained"] > 0),
        "chars": cost(hits),
        "turns": len(turns),
        "f1": stats["f1"],
    }


def measure(r, ranges, windows):
    original = r["context"]
    proposed = choose(original, r["rank"])
    return {
        "changed": original != proposed,
        "adjacent": features(original, ranges, windows),
        "ranked": features(proposed, ranges, windows),
    }


def summarize(rows):
    measures = ("hit", "contained", "turns", "chars", "f1")
    return {
        "n": len(rows),
        "changed": sum(r["changed"] for _, r in rows),
        "max_extra_chars": max(
            r["ranked"]["chars"] - r["adjacent"]["chars"] for _, r in rows
        ),
        **{
            arm: {
                k: (
                    sum(r[arm][k] for _, r in rows) / len(rows)
                    if k == "f1"
                    else sum(r[arm][k] for _, r in rows)
                )
                for k in measures
            }
            for arm in ("adjacent", "ranked")
        },
        "comparison": {
            k: paired((unit, r["adjacent"][k], r["ranked"][k]) for unit, r in rows)
            for k in ("hit", "contained", "f1")
        },
    }


def audit():
    verify()
    rows = q.inputs()
    first = s.read(replay.SOURCE)
    second = s.read(HERE / "results/meeting-pairs.json")
    require(digest(replay.SOURCE) == s.read(replay.PLAN)["source"], "Selection drift")
    for result, plan, root, receipt in [
        (first, trial.PLAN, trial.ROOT, trial.receipt(rows)),
        (second, replay.PLAN, replay.ROOT, replay.receipt()),
    ]:
        require(
            result["plan"] == digest(plan)
            and result["seal"] == digest(root / "seal")
            and receipt == s.read(root / "seal")
            and all(digest(HERE / k) == v for k, v in s.read(plan)["helpers"].items()),
            "Receipt",
        )
    require(s.seal(rows) == s.read(trial.PLAN)["inputs"], "Input")
    cases = []
    n = 0
    for m, truth in zip(rows, q.exported(True), strict=True):
        require(m["key"] == truth["key"], "Meeting")
        _, ranges = trial.document(m["turns"])
        for r, label in zip(
            s.read(trial.ROOT / m["key"])["queries"], truth["labels"], strict=True
        ):
            windows = trial.metrics.spans(label, len(ranges))
            entry = {
                "lexical": measure(r, ranges, windows),
                "split": m["split"],
                "unit": first["cases"][len(cases)]["unit"],
            }
            if r["stopped"]:
                arms = s.read(replay.ROOT / str(n))["arms"]
                require(
                    arms["stop"]["context"] == r["context"]
                    and arms["stop"]["rank"] == r["rank"],
                    "Replay",
                )
                entry["pool"] = measure(arms["pool"], ranges, windows)
                n += 1
            cases.append(entry)
    require(n == len(second["cases"]) and len(cases) == len(first["cases"]), "Coverage")
    groups = {}
    for name, key, subset in [
        ("all", "lexical", cases),
        ("test", "lexical", [r for r in cases if r["split"] == "test"]),
        ("stop", "lexical", [r for r in cases if "pool" in r]),
        ("pool", "pool", [r for r in cases if "pool" in r]),
    ]:
        groups[name] = summarize([(r["unit"], r[key]) for r in subset])
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "sources": [first["seal"], second["seal"]],
        "scope": "Post hoc replay of stored rankings, not a new inference. Preserve the lead. Complete with the earliest feasible pair in rank then neighbour order under the original character budget. Whole passages only. Uses recorded order, no new tie checks. Conditions on known outcomes. Any turn overlap, touched intervals and mean turn F1. No promotion.",
        "groups": groups,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, allow_nan=False))
