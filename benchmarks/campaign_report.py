"""Publish aggregate metrics from the fixed public qualification inputs only."""

import argparse
import json
import math
import statistics
from collections import Counter
from pathlib import Path

from benchmarks import citation_retrieval as claims
from benchmarks import parallel_qa as qa
from benchmarks.public_retrieval_campaign import RELATIONS


def take(data, *names):
    return {name: data[name] for name in names}


def timing(values):
    ordered = sorted(values)
    return {
        "n": len(ordered),
        "p50_ms": round(statistics.median(ordered), 3),
        "p95_ms": round(ordered[math.ceil(0.95 * len(ordered)) - 1], 3),
        "total_ms": round(sum(ordered), 3),
    }


def without_timings(data):
    if isinstance(data, list):
        return [without_timings(v) for v in data]
    if not isinstance(data, dict):
        return data
    return {
        k: without_timings(v)
        for k, v in data.items()
        if not k.endswith(("_ms", "_kib")) and k != "resources"
    }


def compare_runs(disposable, reference):
    """Compare every saved Pirá/SciFact decision and the media summaries."""
    if disposable["sample"] or reference["sample"]:
        raise ValueError("A smoke run cannot qualify the full campaign")
    counts = {
        "pira": len(reference["pira"]["by_case"]),
        "claims": len(reference["claim_cases"]),
        "ranked_claims": len(reference["claim_retrieval"]),
        "photos": sum(g["cases"] for g in reference["photos"]),
        "audio": reference["audio"]["cases"],
    }
    if counts != {
        "pira": 696,
        "claims": 128,
        "ranked_claims": 384,
        "photos": 312,
        "audio": 80,
    }:
        raise ValueError("Unexpected corpus or missing measurements")
    if set(reference["providers"]) != set(RELATIONS):
        raise ValueError("Expected the pinned public provider set")
    if (
        reference["pira"]["sha256"] != qa.SHA
        or reference["claims"]["sha256"] != claims.ARCHIVE["sha256"]
    ):
        raise ValueError("Public corpus revision mismatch")
    for group in (
        "providers",
        "boundaries",
        "photos",
        "audio",
        "pira",
        "claims",
        "claim_cases",
        "claim_retrieval",
    ):
        if without_timings(disposable[group]) != without_timings(reference[group]):
            raise ValueError(f"Different non-timing measurements for {group}")
    return counts


def paired(rows, baseline, challenger):
    def keyed(name):
        values = [r for r in rows if r["arm"] == name]
        by_id = {r["id"]: r for r in values}
        if len(values) != len(by_id):
            raise ValueError("Repeated measurements in an arm")
        return by_id

    left, right = keyed(baseline), keyed(challenger)
    common = left.keys() & right.keys()
    if not common:
        raise ValueError("No matching probes")
    delta = [right[k]["recall"] - left[k]["recall"] for k in sorted(common)]
    return {
        "n": len(common),
        "gained": sum(v > 0 for v in delta),
        "lost": sum(v < 0 for v in delta),
        "baseline_hits": sum(left[k]["recall"] for k in common),
        "challenger_hits": sum(right[k]["recall"] for k in common),
        "extra_ms": timing(
            [right[k]["elapsed_ms"] - left[k]["elapsed_ms"] for k in common]
        ),
    }


def by_difficulty(rows):
    results = {}
    for name in (
        "dense",
        "distinct_parents",
        "hybrid",
        "hybrid_reranked",
        "consensus_gate",
    ):
        subset = [r for r in rows if r["arm"] == name]
        groups = {}
        for lower, upper in ((1, 2), (3, 5)):
            scores = [
                r["recall"] for r in subset if lower <= float(r["difficulty"]) <= upper
            ]
            groups[f"{lower}-{upper}"] = {"n": len(scores), "found": sum(scores)}
        results[name] = groups
    return results


def public_retrieval(left, right):
    counts = compare_runs(left, right)
    pira = right["pira"]
    rows = pira["by_case"]
    reviews = right["claim_cases"]
    matrix = Counter((r["expected"], r["predicted"]) for r in reviews)
    decisions = {
        label: {
            verdict: matrix[label, verdict]
            for verdict in (*claims.VERDICTS.values(), "conflicting_evidence")
        }
        for label in claims.VERDICTS
    }
    return {
        **take(right, "providers", "boundaries", "photos", "audio"),
        "paired_cases_and_aggregate_media": counts,
        "environments": {
            name: take(run, "resources", "elapsed_ms")
            for name, run in (("disposable", left), ("existing", right))
        },
        "pira": {
            **take(
                pira,
                "sha256",
                "k",
                "pool",
                "costs",
                "documents",
                "source_characters",
                "representation",
                "csv",
                "preparation_resources",
                "gate_reranked",
                "peak_rerank_tree_kib",
            ),
            "summary": qa.summary(rows),
            "pairs": {
                f"{a}_to_{b}": paired(rows, a, b)
                for a, b in (
                    ("fixed_dense", "dense"),
                    ("dense", "cross_language_dense"),
                    ("dense", "distinct_parents"),
                    ("dense", "paraphrase_rrf"),
                    ("dense", "hybrid"),
                    ("hybrid", "hybrid_reranked"),
                    ("hybrid_reranked", "consensus_gate"),
                )
            },
            "difficulty": by_difficulty(rows),
        },
        "claims": {
            **take(
                right["claims"],
                "sha256",
                "entries",
                "k",
                "pool",
                "questions",
                "summary",
                "decisions",
                "conflicting",
                "oracle_given_gold_retrieved",
                "gold_in_shortlist",
                "eligible",
                "rejected_negative_controls",
                "citations",
                "prepare",
            ),
            "decisions_by_label": decisions,
            "timing": {
                key: timing([row[key] for row in reviews])
                for key in ("rerank_ms", "nli_ms", "elapsed_ms")
            },
        },
    }


def compare_audio(single, batch):
    if single["batched"] or not batch["batched"]:
        raise ValueError("Expected both audio execution modes")
    for field in ("entries", "queries", "labels", "manifest_sha256"):
        if single[field] != batch[field]:
            raise ValueError("Different audio embeddings or provenance")
    if [r["ranked"] for r in single["reference"]] != [
        r["ranked"] for r in batch["reference"]
    ]:
        raise ValueError("Different rankings in batched acoustic mode")
    return {
        "same_items_and_order": True,
        "index": sum(len(v) for v in batch["entries"].values()),
        "probes": len(batch["queries"]),
    }


def report(folder):
    def get(name):
        return json.loads((folder / f"{name}.json").read_text())

    main = public_retrieval(get("full-fixture"), get("live-campaign"))
    cohorts = {}
    for label, filename in (("visual", "visual-results"), ("held", "held-report")):
        clip = get(filename)
        challenger = get(label + "-siglip2")
        copies = get(label + "-copies")
        if clip["photos"] != 48 or any(
            data["held_out"] != (label == "held") for data in (challenger, copies)
        ):
            raise ValueError("Missing or mislabeled image cohort")
        cohorts[label] = {
            "clip": take(
                clip,
                "source_sha256",
                "photos",
                "representation",
                "resources",
                "detections",
                "copies",
                "summary",
                "fixed_costs",
            ),
            "challenger": take(
                challenger, "representation", "bytes", "costs", "summary", "resources"
            ),
            "signatures": take(
                copies,
                "representation",
                "calls",
                "p50_ms",
                "peak_tree_rss_kib",
                "summary",
                "resources",
            ),
        }
    grid = get("grid")
    summary = {
        "sources": grid["sources"],
        "cases": len(grid["cases"]),
        "matched": sum(r.get("matched", 0) for r in grid["cases"]),
        "expected": sum(r.get("expected", 0) for r in grid["cases"]),
        "status": dict(Counter(r["grid_status"] for r in grid["cases"])),
        "reasons": dict(Counter(r["reason"] for r in grid["cases"] if r["reason"])),
        "timing": timing([r["elapsed_ms"] for r in grid["cases"]]),
        "peak_tree_rss_kib": max(r["peak_tree_rss_kib"] for r in grid["cases"]),
    }
    if any(
        r["status"] != "ok" or r["errors"] or ("expected" not in r and r["returned"])
        for r in grid["cases"]
    ):
        raise ValueError("Review failed table controls")
    return {
        "version": 1,
        "retrieval": main,
        "vision": cohorts,
        "acoustics": {
            **compare_audio(get("esc-full"), get("esc-batched")),
            **{
                name: take(
                    get(path),
                    "manifests",
                    "folds",
                    "label_count",
                    "segments",
                    "calls",
                    "audio_ms",
                    "observation_ms",
                    "observation_p50_ms",
                    "observation_peak_rss_kib",
                    "representation",
                    "summary",
                    "resources",
                )
                for name, path in (
                    ("single", "esc-summary"),
                    ("batched", "esc-batch-summary"),
                )
            },
        },
        "grid": summary,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    args.output.write_text(
        json.dumps(report(args.folder), indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
