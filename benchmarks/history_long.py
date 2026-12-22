"""Evaluate preserved lines in the stratum excluded from the short-row trial."""

import hashlib
import json
import math
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from contextlib import contextmanager
from unittest.mock import patch

import history_score as s
import history_trial as trial
from check import HERE, digest, require

b, t = trial.b, trial.t
PLAN = HERE / "history-long-plan.json"
DESIGN = HERE / "history-long-design.json"
WORK = trial.ROOT / "long-predictions"
ORIGINAL_PIN = trial.pin
ORIGINAL_CONFIG = b.config
ORIGINAL_VALIDATE = b.validate


def inventory(design, items):
    values, excluded, counts = trial.prepare(items)
    long_ids = {
        k
        for k in excluded
        if all(
            k in v and all(0 < len(x) <= 4096 for x in v[k]) for v in values.values()
        )
        and max(len(v[k][0]) for v in values.values()) > 900
    }
    require(
        len(long_ids) == counts["invalid"] == 494 and counts["duplicate"] == 2,
        "Complement",
    )
    groups = []
    audit = {}
    for subject in design["subjects"]:
        keys = {k for k in long_ids if items["en"][k][0] == subject}
        require(all(items["pt"][k][0] == subject for k in keys), "Subject")
        current = small_blocks(subject, keys)
        groups.extend(current)
        audit[subject] = {
            "total": len(keys),
            "unpaired": len(keys) % 2,
            "sizes": [len(row["cases"]["partial"][0]) for row in current],
        }
    require(sum(s["total"] for s in audit.values()) == len(long_ids), "Count")
    return groups, values, {"total": counts, "subjects": audit}


def small_blocks(subject, keys):
    prefix = "v1/parallel-history/"
    ordered = sorted(
        keys, key=lambda k: (hashlib.sha256((prefix + k).encode()).hexdigest(), k)
    )
    pairs = [
        tuple(ordered[j : j + 2][:: 1 if j % 4 == 0 else -1])
        for j in range(0, len(keys) - 1, 2)
    ]
    n = math.ceil(len(pairs) / 24)
    blocks = []
    for i in range(n):
        group = pairs[i::n]
        left = [k for k, _ in group]
        cases = {}
        for view in t.VIEWS:
            right = [
                k if view == "partial" and u % 2 == 0 else z
                for u, (k, z) in enumerate(group)
            ]
            cases[view] = [
                sorted(side, key=lambda k: b.seal([prefix, j, k]))
                for j, side in enumerate((left, right))
            ]
        blocks.append({"subject": subject, "cases": cases})
    return blocks


def config(arm):
    cfg = ORIGINAL_CONFIG(arm)
    cfg["inputs"]["alignment_unit"] = "line"
    return cfg


def validate(out, left, right, arm, names):
    row = ORIGINAL_VALIDATE(out, left, right, arm, names)
    if out["status"] == "ok":
        require(out["result"]["alignment_unit"] == "line", "Mode")
        evidence = [
            ev["location"] for ev in out["evidence"] if ev["capability"] == "embed"
        ]
        sizes = []
        for loc, side in zip(evidence, (left, right), strict=True):
            fragments = loc["fragment_counts"]
            require(
                loc["first_line"] == 1
                and loc["passages"] == len(fragments) == len(side)
                and all(1 <= n <= 16 for n in fragments),
                "Fragments",
            )
            sizes.extend(fragments)
        row["fragments"] = sizes
    return row


def pin():
    groups, values, record = ORIGINAL_PIN()
    record["helpers"]["history_long.py"] = digest(HERE / "history_long.py")
    record["helpers"][DESIGN.name] = digest(DESIGN)
    record["short_plan"] = digest(HERE / "history-plan.json")
    return groups, values, record


@contextmanager
def context():
    with (
        patch.multiple(
            trial, WORK=WORK, PLAN=PLAN, DESIGN=DESIGN, pin=pin, inventory=inventory
        ),
        patch.multiple(b, config=config, validate=validate),
    ):
        yield


def batch(part):
    with context():
        trial.batch(part)


def score():
    with context():
        result = s.score()
    audit = {}
    for arm in b.bitext.ENCODERS:
        rows = [
            case[t.name("question", arm, 0)]
            for i in range(len(result["elapsed"]))
            for case in b.read(WORK / str(i))["cases"].values()
        ]
        sizes = [n for row in rows for n in row.get("fragments", [])]
        audit[arm] = {
            "calls": len(rows),
            "without_links": sum("fragments" not in row for row in rows),
            "lines": len(sizes),
            "pieces": sum(sizes),
            "split": sum(n > 1 for n in sizes),
            "maximum": max(sizes, default=None),
        }
    result["question_fragments"] = audit
    return result


if __name__ == "__main__":
    start = time.monotonic()
    with context():
        groups, _, record = pin()
    if sys.argv[1:] == ["plan"]:
        t.f.save(PLAN, record)
    elif sys.argv[1:] == ["run"]:
        require(record == b.read(PLAN), "Plan")
        WORK.mkdir()
        setup = time.monotonic() - start
        with ProcessPoolExecutor(trial.JOBS) as pool:
            list(pool.map(batch, range(trial.JOBS)))
        start = time.monotonic()
        with context():
            require(record == pin()[2], "Final drift")
            t.f.save(
                WORK / "seal",
                {
                    **trial.receipt(len(groups)),
                    "setup": setup + time.monotonic() - start,
                },
            )
    elif sys.argv[1:] == ["score"]:
        print(json.dumps(score(), indent=2, allow_nan=False))
    else:
        raise ValueError("Action")
