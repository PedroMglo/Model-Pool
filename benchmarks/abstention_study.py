"""Private matrix replay. Includes disjoint lists with no true partners."""

import json
from collections import Counter
from pathlib import Path

import abstention_dev as dev
import assignment_dev as prior
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network

from model_pool_mcp.alignment_policy import selection
from model_pool_mcp.qualification import seal
from model_pool_mcp.search import _centered, _reciprocal

PACKAGE = HERE.parent / "src/model_pool_mcp"


def cases(receipts):
    old = dev.read(prior.ROOT / "seal")
    require(
        old["adapter"] == digest(Path(prior.__file__))
        and digest(prior.ROOT / "seal")
        == dev.read(HERE / "results/assignment-calibration.json")["seal"],
        "Old evidence",
    )
    receipts["cascade"] = digest(prior.ROOT / "seal")
    for filename, checksum in old["files"].items():
        f = prior.ROOT / filename
        require(digest(f) == checksum, "Changed scores")
        yield "cascade", "complete", f.stem.rsplit("-", 1)[0], dev.read(f)
    for title, trial in dev.TRIALS.items():
        pin = dev.read(trial.PLAN)
        for app in trial.NAMES:
            root = dev.ROOT / app
            record = dev.read(root / "seal")
            require(
                record["adapter"] == digest(Path(dev.__file__))
                and record["capture"] == old["adapter"]
                and record["report"] == digest(HERE / "results" / f"{title}.json")
                and record["engine"] == pin["engines"]["adaptive"]
                and set(record["files"]) == {"complete.json", "missing.json"},
                "Incomplete capture",
            )
            receipts[app] = digest(root / "seal")
            for filename, checksum in record["files"].items():
                f = root / filename
                require(digest(f) == checksum, "Matrix changed")
                yield title, f.stem, app, dev.read(f)


def subset(data, side):
    """Split by source position. Keep the true translations of the opposite half."""
    answers = data["answers"]
    ids = [i for i, k in enumerate(answers) if k is not None]
    left = ids[side::2]
    right = sorted(answers[i] for i in ids[1 - side :: 2])
    require(
        len(left) >= 2
        and len(right) >= 2
        and not ({answers[i] for i in left} & set(right)),
        "Overlap",
    )
    return {
        "matrices": {
            k: [[m[i][j] for j in right] for i in left]
            for k, m in data["matrices"].items()
        },
        "answers": [None] * len(left),
    }


def variants(matrices, chosen):
    a, b = matrices.values()
    ca, cb = _centered(a), _centered(b)
    reciprocal = _reciprocal(a)
    consensus = {p for p, t in chosen.items() if t == "consensus"}
    row = {
        (i, j)
        for i, j in chosen
        if a[i][j] > max(v for k, v in enumerate(a[i]) if j != k) + 1e-12
    }

    def keep(fn):
        return {(i, j) for i, j in chosen if fn(i, j)}

    weak = keep(lambda i, j: ca[i][j] >= 0.01 or ((i, j) in row and b[i][j] >= 0.5))
    return {
        "adaptive": set(chosen),
        "strict": consensus,
        "reciprocal": set(chosen) & reciprocal,
        "row": row,
        "center": keep(lambda i, j: ca[i][j] >= 0.005),
        "both": keep(lambda i, j: min(ca[i][j], cb[i][j]) >= 0.005),
        "weak": weak,
        "directional": keep(
            lambda i, j: ca[i][j] >= 0.01 or ((i, j) in reciprocal and b[i][j] >= 0.5)
        ),
        "dual_support": keep(
            lambda i, j: (
                ca[i][j] >= 0.01
                and cb[i][j] >= 0.01
                or (i, j) in reciprocal
                and b[i][j] >= 0.5
            )
        ),
        "mutual": set(chosen) & reciprocal & _reciprocal(b),
    }


def evaluate(data, policy):
    y = data["answers"]
    matrices = data["matrices"]
    chosen, _, _ = dev.paired(matrices, policy)
    available = sum(k is not None for k in y)
    for method, edges in variants(matrices, chosen).items():
        hits = sum(y[i] == j for i, j in edges)
        spurious = sum(y[i] is None for i, j in edges)
        deferred = available + spurious - len(edges)
        wrong = len(edges) - hits
        yield (
            method,
            {
                "sources": len(y),
                "available": available,
                "correct": hits,
                "wrong": wrong,
                "spurious": spurious,
                "deferred": deferred,
                "loss": 10 * wrong + deferred,
            },
        )


def report():
    verify()
    network()
    receipts, studies = {}, {}
    policy = selection(10)
    for title, tag, app, record in cases(receipts):
        views = [(tag, record)]
        if tag == "complete":
            views.extend(("disjoint", subset(record, i)) for i in range(2))
        for view, data in views:
            group = (
                studies.setdefault(title, {}).setdefault(view, {}).setdefault(app, {})
            )
            for method, counts in evaluate(data, policy):
                group.setdefault(method, Counter()).update(counts)
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "profile": policy["profile"],
        "capture": digest(HERE / "abstention_dev.py"),
        "receipts": receipts,
        "sources": {
            k: digest(HERE / "results" / k)
            for k in (
                "assignment-calibration.json",
                "adaptive.json",
                "distractors.json",
            )
        },
        "engine": seal({p.name: digest(p) for p in PACKAGE.glob("*.py")}),
        "scope": "Development only. Replay of previously scored applications from captured matrices, plus opposing halves without any true partners. No new inference test. Filters chosen after inspecting failures. Complete for distractors includes unrelated targets. Views overlap. Missing and disjoint are diagnostics. Loss counts one wrong link as ten missed available matches.",
        "studies": studies,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
