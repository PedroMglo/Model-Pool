"""Audit context offsets against SQuAD references after the private predictions are sealed."""

import json
import math
from collections import Counter
from statistics import median

from check import HERE, LOCK, digest, require, verify
from paired import paired
from squad_context import ARMS, PLAN, ROOT, read, sample


def covers(coords, line, answers):
    """Only contiguous spans qualify, never bridge a gap in the source."""
    intervals = sorted((lo, hi) for _, n, lo, hi in coords if n == line)
    for begin, end in answers:
        pos = begin
        for lo, hi in intervals:
            if lo <= pos < hi:
                pos = hi
            if pos >= end:
                return True
    return False


def grade(row, ref):
    line, answers = ref
    ok = row["status"] == "ok"
    context = row.get("context", [])
    ranked = row.get("rank", [])
    require(
        (ok and 1 <= len(context) <= 3 and 1 <= len(ranked) <= 3)
        or (not ok and not context and not ranked),
        "Empty context",
    )
    return {
        "accepted": int(ok),
        "context": int(covers(context, line, answers)),
        "ranked": int(covers(ranked, line, answers)),
        "first": int(covers(ranked[:1], line, answers)),
        "paragraph": int(any(n == line for _, n, _, _ in context)),
        "context_chars": sum(end - start for _, _, start, end in context),
        "ranked_chars": sum(end - start for _, _, start, end in ranked),
        "steps": row["steps"],
        "loads": row["loads"],
        "peak": row["peak"],
        "seconds": row["seconds"],
        "split": row.get("split_passages", 0),
        "models": row.get("models", []),
        "skipped": row.get("skipped", {}),
        "error": row.get("error"),
    }


def summarize(rows, controls):
    lengths = sorted(r["seconds"] for r in rows)

    def comparison(other, arm):
        return paired(
            (i, x[arm], y["context"])
            for i, (x, y) in enumerate(zip(other, rows, strict=True))
        )

    return {
        **{
            k: sum(r[k] for r in rows)
            for k in (
                "context",
                "ranked",
                "first",
                "accepted",
                "paragraph",
                "context_chars",
                "ranked_chars",
                "steps",
                "split",
            )
        },
        "errors": Counter(r["error"] for r in rows if r["error"]),
        "skipped": Counter(v for r in rows for v in r["skipped"].values()),
        "models": Counter(m for r in rows for m in r["models"]),
        "unknown_loads": sum(r["loads"] is None for r in rows),
        "known_loads": sum(r["loads"] or 0 for r in rows),
        "seconds": sum(lengths),
        "p50": median(lengths),
        "p95": lengths[math.ceil(0.95 * len(rows)) - 1],
        "peak": max(r["peak"] or 0 for r in rows),
        "unknown_peaks": sum(r["peak"] is None for r in rows),
        "context_minus_ranked": comparison(rows, "ranked"),
        "versus": {
            name: comparison(control, "context") for name, control in controls.items()
        },
    }


def score():
    verify()
    proof = read(PLAN)
    receipt = read(ROOT / "seal")
    paths = {k: ROOT / f"{k}.json" for k in sample()}
    require(
        digest(PLAN) == receipt["plan"]
        and proof["protocol"] == LOCK
        and proof["adapter"] == digest(HERE / "squad_context.py")
        and all(digest(HERE / k) == v for k, v in proof["helpers"].items())
        and {k: digest(p) for k, p in paths.items()} == receipt["files"],
        "Seal",
    )
    refs = sample(labels=True)
    stats = {arm: [] for arm in ARMS}
    cases = []
    for k, path in paths.items():
        data = read(path)
        require(
            data["case_seconds"] < proof["case_seconds"]
            and set(data["arms"]) == set(ARMS),
            "Missing case",
        )
        item = {"case_seconds": data["case_seconds"], "arms": {}}
        for arm, row in data["arms"].items():
            stats[arm].append(grade(row, refs[k]))
            item["arms"][arm] = stats[arm][-1]
        if "parity" in data["arms"]["pool"]:
            item["parity"] = data["arms"]["pool"]["parity"]
        cases.append(item)
    return {
        "plan": digest(PLAN),
        "seal": digest(ROOT / "seal"),
        "cases": cases,
        "results": {
            arm: summarize(rows, {k: v for k, v in stats.items() if k != arm})
            for arm, rows in stats.items()
        },
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
