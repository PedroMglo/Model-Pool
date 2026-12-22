"""Nested translation overlap on archived model scores. Development only."""

import json
from collections import Counter
from pathlib import Path

import abstention_study as study
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network

from model_pool_mcp.alignment_policy import selection
from model_pool_mcp.errors import PoolError
from model_pool_mcp.qualification import seal


def mix(record, side, fraction):
    """Replace targets from the opposite half in fixed source order."""
    y = record["answers"]
    ids = [i for i, j in enumerate(y) if j is not None]
    left = ids[side::2]
    targets = [y[i] for i in ids[1 - side :: 2]]
    for k in range(min(len(targets), len(left)) * fraction // 4):
        targets[k] = y[left[k]]
    right = sorted(targets)
    index = {v: i for i, v in enumerate(right)}
    return {
        "matrices": {
            name: [[m[i][j] for j in right] for i in left]
            for name, m in record["matrices"].items()
        },
        "answers": [index.get(y[i]) for i in left],
    }


def count(y, links):
    available = sum(j is not None for j in y)
    hit = sum(y[i] == j for i, j in links)
    bad = len(links) - hit
    deferred = available - sum(y[i] is not None for i, j in links)
    return {
        "correct": hit,
        "wrong": bad,
        "deferred": deferred,
        "loss": 10 * bad + deferred,
    }


def evaluate(record, policy):
    matrices, y = record["matrices"], record["answers"]
    base, _, _ = study.dev.paired(matrices, selection(10))
    candidates = study.variants(matrices, base)
    required = max(3, (max(len(y), len(next(iter(matrices.values()))[0])) + 7) // 8)
    enough = len(candidates["strict"]) >= required
    try:
        selected, _, review = study.dev.paired(matrices, policy)
        require(
            enough
            and set(selected) == candidates["weak"]
            and review["support"]["observed"] == len(candidates["strict"]),
            "Guard mismatch",
        )
    except PoolError as exc:
        require(
            exc.code == "insufficient_alignment_support" and not enough,
            "Unexpected refusal",
        )
        selected = {}
    return {
        "blocks": 1,
        "refused": int(not enough),
        "sources": len(y),
        "available": sum(j is not None for j in y),
        **{
            f"{arm}_{k}": v
            for arm, links in (("adaptive", base), ("guarded", selected))
            for k, v in count(y, links).items()
        },
    }


def report():
    verify()
    network()
    receipts, original = {}, {}
    policy = selection(10, "overlap")
    mixes = {str(k * 25): Counter() for k in range(5)}
    for title, tag, _, data in study.cases(receipts):
        original.setdefault(f"{title}/{tag}", Counter()).update(evaluate(data, policy))
        if tag == "complete":
            for side in range(2):
                for i, group in enumerate(mixes.values()):
                    case = mix(data, side, i)
                    if i == 0:
                        require(case == study.subset(data, side), "Disjoint mismatch")
                    group.update(evaluate(case, policy))
    source = HERE / "results/abstention-dev.json"
    require(receipts == study.dev.read(source)["receipts"], "Capture drift")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": seal({p.name: digest(p) for p in study.PACKAGE.glob("*.py")}),
        "source": digest(source),
        "policy": policy,
        "scope": "Development only. Original scored views and paired halves of each complete block. Approximate percentages of available translations, rounded down, holding both list sizes constant including odd splits. Repeated sources and correlated views. No new inference.",
        "original": original,
        "mixes": mixes,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
