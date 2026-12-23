"""Measure how much retrieved context changes decisions and citation quality.

This is an external diagnostic using a complete public replay. Scores and
source ranks are measured once. No reference is used to choose a scope.
"""

import argparse
import asyncio
import json
import os
from collections import Counter
from pathlib import Path

from benchmarks import citation_retrieval as corpus
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.public_retrieval_campaign import PROFILES, audit_reader
from benchmarks.resource_probe import measured
from model_pool_mcp.knowledge_evidence import decisive_relation

ARMS = {
    "top4": lambda pos, ranks: True,
    "top2": lambda pos, ranks: pos <= 2,
    "top1": lambda pos, ranks: pos == 1,
    "both_channels": lambda pos, ranks: {"lexical", "dense"} <= ranks.keys(),
    "top1_both": lambda pos, ranks: pos == 1 and {"lexical", "dense"} <= ranks.keys(),
    "dual_leader": lambda pos, ranks: ranks.get("lexical") == ranks.get("dense") == 1,
}


def decision(observation, accept):
    positive = []
    opposing = []
    selected = []
    for i, (check, ranks) in enumerate(
        zip(observation["checks"], observation["ranks"], strict=True), start=1
    ):
        if not accept(i, {r["channel"]: r["position"] for r in ranks}):
            continue
        key = check["candidate_id"]
        selected.append(key)
        relation = decisive_relation(check)
        if relation == "entailment":
            positive.append(key)
        elif relation == "contradiction":
            opposing.append(key)
    if positive and opposing:
        status = "conflicting_evidence"
    elif positive:
        status = corpus.VERDICTS["SUPPORT"]
    elif opposing:
        status = corpus.VERDICTS["CONTRADICT"]
    else:
        status = corpus.VERDICTS["NOINFO"]
    return status, selected, positive, opposing


def study(bundle, replay):
    observations = replay["observations"]
    if bundle["sha256"] != corpus.ARCHIVE["sha256"] or len(observations) != 128:
        raise ValueError("Score the complete pinned public corpus")
    reports = {}
    for arm, accept in ARMS.items():
        coverage = Counter()
        rows = []
        for case, obs in zip(bundle["questions"], observations, strict=True):
            if case["id"] != obs["case"]:
                raise ValueError("Mismatched or missing case")
            status, selected, positive, opposing = decision(obs, accept)
            if arm == "top4" and obs["prediction"] != status:
                raise ValueError("Offline scoring rule diverged from live review")
            key = case["reference"]
            coverage.update(
                {
                    "selected": len(selected),
                    "gold_in_scope": int(key in selected),
                    "abstained": int(status == corpus.VERDICTS["NOINFO"]),
                    "conflicts": int(status == "conflicting_evidence"),
                    "supported_citations": len(positive),
                    "opposed_citations": len(opposing),
                    "labelled_support": int(
                        case["label"] == "SUPPORT" and key in positive
                    ),
                    "labelled_contradiction": int(
                        case["label"] == "CONTRADICT" and key in opposing
                    ),
                    "noinfo_decisive": int(
                        case["label"] == "NOINFO" and bool(positive or opposing)
                    ),
                    "empty_scope": int(not selected),
                }
            )
            rows.append({"expected": case["label"], "predicted": status})
        reports[arm] = {
            "coverage": dict(coverage),
            "decisions": corpus.decisions(rows, "predicted"),
        }
    return {
        "schema_version": 1,
        "sha256": bundle["sha256"],
        "cases": len(observations),
        "resources": replay["resources"],
        "arms": reports,
    }


async def collect(bundle, reader):
    audit_reader(reader, "model_pool_fixture", bundle["entries"])
    observations = []
    async with registered_mcp_session(
        reader, bundle["entries"], profiles=PROFILES
    ) as session:
        await corpus.evaluate(session, bundle, review_log=observations)
    return observations


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--replay", type=Path)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    corpus_data = json.loads(args.bundle.read_text())
    if args.replay:
        replay = json.loads(args.replay.read_text())
    else:
        with measured(device=args.measure_device) as resources:
            rows = asyncio.run(
                collect(corpus_data, os.environ["MODEL_POOL_TEST_PG_DSN"])
            )
        replay = {"observations": rows, "resources": resources}
    args.output.write_text(
        json.dumps(study(corpus_data, replay), indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
