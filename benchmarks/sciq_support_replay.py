"""Check decision parity on frozen ballots, without scoring or invoking a worker."""

import json
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from sciq_trial import PLAN, WORK, read

from model_pool_mcp import retrieval as engine


def decide(votes):
    """Apply the core's support-limit-one gates to already ranked candidates."""
    require(
        len(votes) == 8 and all(set(v) <= {"bm25", engine.PRIMARY} for v in votes),
        "Ballot shape",
    )
    columns = {
        key: {f"{i:03d}": v[key] for i, v in enumerate(votes) if key in v}
        for key in ("bm25", engine.PRIMARY)
    }
    ballots = {"bm25": columns["bm25"]} if columns["bm25"] else {}
    require(not engine._needs_reviewer(ballots, 1), "Unexpected preflight")
    for name in engine.ENCODERS:
        skipped = engine._support_skip(name, ballots, 1) or engine.skip_encoder(
            ballots, None, set(), 3
        )
        if not skipped:
            require(
                name == engine.PRIMARY and len(columns[name]) == 8, "Unexpected encoder"
            )
            ballots[name] = columns[name]
    reason = engine._support(ballots, 1)
    require(
        reason in ("bm25", "no_lexical_support", "outside_limit", "ambiguous_primary"),
        "Decision",
    )
    choice = int(engine._winner(ballots[engine.PRIMARY])) if reason == "bm25" else None
    return choice, reason


def run():
    verify()
    delivery = HERE / "results/delivery-ocrtrace.json"
    report = HERE / "results/sciq.json"
    source = digest(Path(engine.__file__))
    require(source == read(delivery)["package"]["retrieval.py"], "Implementation drift")
    stamp = read(WORK / "seal")
    require(
        digest(WORK / "seal") == read(report)["receipts"]
        and stamp["plan"] == digest(PLAN) == read(report)["plan"]
        and read(PLAN)["n"] == len(stamp["files"]) == 1000,
        "Receipt",
    )
    counts = Counter()
    for i in range(len(stamp["files"])):
        path = WORK / f"{i:04}.json"
        require(digest(path) == stamp["files"][path.name], "Prediction drift")
        row = read(path)
        key, reason = decide(row["replies"]["primary"]["votes"])
        prior = row["suggestions"]["local"]
        require(
            type(key) is type(prior) and key == prior, "Different passage or refusal"
        )
        counts[reason] += 1
    require(
        counts["bm25"] == 1000 - read(report)["bounds"]["local"]["withheld"], "Coverage"
    )
    return {
        "protocol": LOCK,
        "delivery": digest(delivery),
        "source": source,
        "adapter": digest(Path(__file__)),
        "study": digest(report),
        "limit": 1,
        "matched": sum(counts.values()),
        "decisions": counts,
        "scope": "Decision-only replay on prior E5 and BM25 votes. No new model execution, latency, labels, accuracy estimate or promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))
