"""Cross-check E5 endpoints via separately batched embed requests and NumPy."""

import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import dense_trial as trial
import numpy as np
import reciprocal_vectors as index
import title_vectors
from check import HERE, LOCK, digest, require
from horizon_trial import save
from squad_context import read

from examples import centered_pairs
from model_pool_mcp.qualification import seal

WORK = trial.ROOT / "replay"
PIN = HERE / "dense-replay-plan.json"
E5 = "e5-small"


def tasks(rows):
    for app, side, group, task in index.batches(rows):
        if task[0] == E5:
            yield app, side, group, (*task[:-1], False)


def plan():
    require(trial.plan() == read(trial.PLAN), "Study changed")
    _, rows, _ = trial.inventory()
    items = list(tasks(rows))
    return {
        "protocol": LOCK,
        "study": digest(trial.PLAN),
        "receipt": digest(trial.WORK / "seal"),
        "report": digest(HERE / "results/dense.json"),
        "adapter": digest(HERE / "dense_replay.py"),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "title_vectors.py",
                "reciprocal_vectors.py",
                "../examples/centered_pairs.py",
                "results/centering-split.json",
            )
        },
        "numpy": np.__version__,
        "jobs": 4,
        "batches": len(items),
        "tasks": seal(items),
        "scope": "Post hoc. Re-encode shuffled passages in separate MCP embed batches of 16 without alignment context. Check exact line indices for both E5 methods on all views. Reuse earlier NumPy research implementation independently of engine scoring. Same corpus, encoder and references, no claim of independent linguistic verification.",
    }


def worker(items):
    with patch.object(title_vectors, "WORK", WORK):
        title_vectors.execute(items)


def run():
    pin = plan()
    require(pin == read(PIN), "Replay drift")
    _, rows, _ = trial.inventory()
    jobs = list(enumerate(t[-1] for t in tasks(rows)))
    WORK.mkdir(mode=0o700)
    start = time.monotonic()
    n = pin["jobs"]
    with ProcessPoolExecutor(n) as pool:
        list(pool.map(worker, [jobs[i::n] for i in range(n)]))
    require(plan() == pin, "Final drift")
    save(
        WORK / "seal",
        {
            "plan": digest(PIN),
            "files": [digest(WORK / f"{i}.json") for i, _ in jobs],
            "elapsed": time.monotonic() - start,
        },
    )


def original(left, right):
    mat = centered_pairs.cosine(left, right, centered=False)
    return set(centered_pairs.evidence(mat, power=1))


def review():
    pin = plan()
    receipt = read(WORK / "seal")
    require(pin == read(PIN) and receipt["plan"] == digest(PIN), "Inputs")
    _, rows, cases = trial.inventory()
    values = {}
    reps = set()
    seconds = 0
    for i, ((app, side, keys, task), sha) in enumerate(
        zip(tasks(rows), receipt["files"], strict=True)
    ):
        path = WORK / f"{i}.json"
        require(digest(path) == sha, "Batch")
        b = read(path)
        v = b["result"]
        require(
            b["input"] == seal(task)
            and b["calls"] == 1
            and v["role"] == "passage"
            and trial.bitext.PINS[E5] in v["representation_id"]
            and v["dimension"] == 384,
            "Batch drift",
        )
        reps.add(v["representation_id"])
        seconds += b["analyze_seconds"]
        for k, vector in zip(keys, v["vectors"], strict=True):
            require((app, side, k) not in values, "Duplicate")
            values[app, side, k] = vector
    require(len(reps) == 1 and len(values) == 1440, "Index")
    rule = read(HERE / "results/centering-split.json")["rules"]["dense"]["e5"]["params"]
    counts = {}
    for i, (case, sha) in enumerate(
        zip(cases, read(trial.WORK / "seal")["files"], strict=True)
    ):
        app, _, view, a, b = case
        path = trial.WORK / f"{i}.json"
        require(digest(path) == sha and read(path)["case"] == seal(case), "Source")
        left, right = (
            [values[app, side, k] for k in keys] for side, keys in enumerate((a, b))
        )
        edges = centered_pairs.match({E5: (left, right)}, **rule)
        for mode, proposals in (
            ("centered", edges if len(edges) >= 48 else set()),
            ("reciprocal", original(left, right)),
        ):
            expected = read(path)["outputs"][E5 + "-" + mode]
            require(
                sorted(proposals) == sorted(map(tuple, expected["links"])),
                "Link mismatch",
            )
            row = counts.setdefault(
                view + "/" + mode, {"blocks": 0, "links": 0, "refused": 0}
            )
            row["blocks"] += 1
            row["links"] += len(proposals)
            row["refused"] += int(not proposals)
    return {
        "plan": digest(PIN),
        "receipt": digest(WORK / "seal"),
        "elapsed": receipt["elapsed"],
        "analyze_seconds": seconds,
        "batches": pin["batches"],
        "texts": len(values),
        "exact": counts,
        "scope": pin["scope"],
    }


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        save(PIN, plan())
    elif sys.argv[1] == "run":
        run()
    elif sys.argv[1] == "check":
        print(json.dumps(review(), indent=2, allow_nan=False))
    else:
        raise SystemExit(2)
