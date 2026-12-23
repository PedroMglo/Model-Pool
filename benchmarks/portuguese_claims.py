"""Public InferBR test. Measure the installed NLI with the premise already selected."""

import argparse
import asyncio
import hashlib
import json
import time
from collections import Counter
from pathlib import Path

from benchmarks.campaign_report import timing
from benchmarks.csv_records import project
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_pilot import POLICY
from benchmarks.parallel_qa import checked_call, groups
from benchmarks.resource_probe import measured
from model_pool_mcp.knowledge_evidence import decisive_relation

REVISION = "304b2ca358c4f315a908b69d3d0c607ee101176d"
SOURCE = f"https://huggingface.co/datasets/hapaxlegomenon/InferBR/tree/{REVISION}"
DIGEST = "cdb42d5e61f573d3ed11421321223f5917827af72a631465233223bd257cb5ec"
LABELS = ("contradiction", "entailment", "neutral")
VERDICTS = {
    "entailment": "documentary_support",
    "contradiction": "contradictory_evidence",
    None: "insufficient_evidence",
}


def score(gold, observed):
    if any(v not in (*LABELS, "abstain") for v in observed):
        raise ValueError("Unrecognised prediction")
    counts = Counter(zip(gold, observed, strict=True))
    summary = {}
    for label in LABELS:
        matched = counts[label, label]
        expected = gold.count(label)
        called = observed.count(label)
        summary[label] = {
            "matched": matched,
            "expected": expected,
            "called": called,
            "precision": matched / called if called else None,
            "recall": matched / expected if expected else None,
            "f1": 2 * matched / (called + expected) if called + expected else None,
            "predictions": {
                other: counts[label, other] for other in (*LABELS, "abstain")
            },
        }
    return {
        "by_label": summary,
        "total": len(gold),
        "abstained": observed.count("abstain"),
        "correct": sum(counts[label, label] for label in LABELS),
    }


def review_request(records):
    hits, claims = [], []
    for index, lines, row in records:
        key = f"record-{index}"
        hits.append(
            {
                "candidate": {
                    "id": key,
                    "derivation": "native_text",
                    "text": row["premise"],
                    "source": {
                        "source_id": "inferbr",
                        "modality": "text",
                        "revision": REVISION,
                        "locator": f"test.csv#record={index}&column=premise",
                        "provenance": {"lines": f"{lines[0]}-{lines[1]}"},
                    },
                }
            }
        )
        claims.append(
            {
                "id": key,
                "text": row["hypothesis"],
                "citations": [
                    {
                        "candidate_id": key,
                        "quote": row["premise"],
                        "start": 0,
                        "revision": REVISION,
                    }
                ],
            }
        )
    return {
        "language": "pt",
        "rankings": [{"id": "premises", "channel": "provided", "hits": hits}],
        "claims": claims,
        "limit": len(hits),
        "policy": POLICY.model_dump(),
    }


async def evaluate(path):
    predictions = {}
    latency = []
    reviews = []
    model = None
    async with registered_mcp_session() as session:
        inputs, receipt = await project(
            session, path, DIGEST, ["sentence_pair_id", "premise", "hypothesis"]
        )
        if len(inputs) != 1705:
            raise ValueError("Unexpected InferBR test size")
        for batch in groups(inputs, 64):
            start = time.perf_counter()
            out = await checked_call(
                session,
                "analyze",
                {
                    "capabilities": ["verify_claim"],
                    "language": "pt",
                    "policy": POLICY.model_dump(),
                    "inputs": {
                        "claim_pairs": [
                            {"claim": r["hypothesis"], "evidence": r["premise"]}
                            for _, _, r in batch
                        ]
                    },
                },
            )
            latency.append((time.perf_counter() - start) * 1000)
            proof = out["operations"][0]["provenance"]
            identity = {"model": proof["model"], "revision": proof["revision"]}
            if model and model != identity:
                raise ValueError("NLI identity changed")
            model = identity
            for i, ((_, _, r), result) in enumerate(
                zip(batch, out["result"]["relations"], strict=True)
            ):
                key = r["sentence_pair_id"]
                if key in predictions or i != result["index"]:
                    raise ValueError("Missing or repeated InferBR identity")
                predictions[key] = result
        # A fixed, label-blind sample passes through actual citation scoping too.
        probes = sorted(
            inputs,
            key=lambda x: hashlib.sha256(x[2]["sentence_pair_id"].encode()).digest(),
        )[:64]
        for batch in groups(probes, 4):
            start = time.perf_counter()
            out = await checked_call(session, "knowledge_v1", review_request(batch))
            reviews.append((time.perf_counter() - start) * 1000)
            for (index, _, record), answer in zip(batch, out["claims"], strict=True):
                key = record["sentence_pair_id"]
                relation = predictions[key]
                if (
                    answer["status"] != VERDICTS[decisive_relation(relation)]
                    or answer["citations"][0]["status"] != "matched"
                    or len(answer["checks"]) != 1
                    or answer["checks"][0]["candidate_id"] != f"record-{index}"
                    or answer["checks"][0]["relation"] != relation["relation"]
                ):
                    raise ValueError("Citation check differs from single-pair decision")
        # Score only after all predictions, with no labels in inference requests.
        refs, labels = await project(
            session, path, DIGEST, ["sentence_pair_id", "label"]
        )
    expected = []
    raw = []
    gated = []
    for (_, _, r), (_, _, reference) in zip(inputs, refs, strict=True):
        if r["sentence_pair_id"] != reference["sentence_pair_id"] or reference[
            "label"
        ] not in ("0", "1", "2"):
            raise ValueError("Mismatched InferBR test labels")
        expected.append(LABELS[int(reference["label"])])
        prediction = predictions[r["sentence_pair_id"]]
        raw.append(prediction["relation"])
        gated.append(decisive_relation(prediction) or "abstain")
    return {
        "source": SOURCE,
        "sha256": DIGEST,
        "model": model,
        "input_csv": receipt,
        "label_csv": labels,
        "direct_batches": timing(latency),
        "cited_batches": timing(reviews),
        "identical_scoped_decisions": len(probes),
        "argmax": score(expected, raw),
        "evidence_v1": score(expected, gated),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        report = asyncio.run(evaluate(args.csv))
    report["resources"] = resources
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
