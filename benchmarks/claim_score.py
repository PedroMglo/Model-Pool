"""Score verdicts, sentence identification and selective accuracy independently."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from check import HERE, LOCK, digest, require, verify
from scifact import CONFIG, FILES
from scifact_claims import NLI, evidence_sets, original
from scifact_score import clusters

VERDICTS = {"entailment": "SUPPORT", "contradiction": "CONTRADICT"}


def evaluate(claim, row):
    labels = {r["label"] for group in claim["evidence"].values() for r in group}
    require(len(labels) <= 1, "Conflicting gold verdicts")
    target = next(iter(labels), None)
    sets = [set(group) for group in evidence_sets(claim)]
    expected = set().union(*sets)
    decision = VERDICTS.get(row["relation"]) if row["status"] == "ok" else None
    selected = {tuple(k) for k in row["selected"]} if decision else set()
    correct = bool(decision and decision == target)
    return {
        "accepted": int(bool(decision)),
        "correct": int(correct),
        "grounded": int(correct and any(group <= selected for group in sets)),
        "no_gold": int(target is None),
        "unsupported_accepts": int(target is None and bool(decision)),
        "tp": len(selected & expected),
        "fp": len(selected - expected),
        "fn": len(expected - selected),
        "error": int(row["status"] == "error"),
        "neutral": int(row["relation"] == "neutral"),
        "abstain": int(row["status"] == "abstain"),
    }


def summarize(rows, groups):
    totals = Counter()
    for row in rows:
        totals.update(row)
    require(
        sum(totals[key] for key in ("accepted", "neutral", "error", "abstain"))
        == len(rows),
        "Status totals",
    )
    n = totals["accepted"]
    denom = 2 * totals["tp"] + totals["fp"] + totals["fn"]
    intervals = {}
    if len(groups) > 1:
        counts = np.array(
            [
                [
                    sum(rows[i][key] for i in g)
                    for key in ("accepted", "correct", "grounded")
                ]
                for g in groups
            ]
        )
        draws = np.random.default_rng(20261218).integers(
            len(groups), size=(2000, len(groups))
        )
        accepted, correct, grounded = counts[draws].sum(axis=1).T
        for key, values in (("precision", correct), ("grounded_precision", grounded)):
            if np.any(accepted > 0):
                intervals[key] = np.quantile(
                    values[accepted > 0] / accepted[accepted > 0], [0.025, 0.975]
                ).tolist()
    return {
        **totals,
        "eligible": len(rows),
        "groups": len(groups),
        "coverage": n / len(rows),
        "verdict_precision": totals["correct"] / n if n else None,
        "grounded_precision": totals["grounded"] / n if n else None,
        "sentence_micro_f1": 2 * totals["tp"] / denom if denom else None,
        "intervals_95": intervals,
    }


def score(path):
    verify()
    data = json.loads(path.read_text())
    receipt = data["receipt"]
    require(
        receipt["lock"] == LOCK
        and receipt["inventory"] == digest(FILES)
        and receipt["adapter_claims"] == digest(HERE / "scifact_claims.py")
        and receipt["bm25"] == digest(HERE / "scifact_score.py")
        and receipt["adapter"] == digest(HERE / "scifact.py")
        and receipt["transport"] == digest(HERE / "check.py")
        and receipt["engine"] == CONFIG["engine"]
        and receipt["nli"] == NLI,
        "Receipt changed",
    )
    _, claims = original()
    cases = data["rows"]
    require(set(claims) == set(cases), "Incomplete")
    results = {}
    outcomes = {}
    for variant in ("single", "contrast", "supplied"):
        ids = [
            q
            for q, claim in claims.items()
            if variant != "supplied" or claim["evidence"]
        ]
        require(
            set(ids) == {q for q, r in cases.items() if variant in r}, "Missing arm"
        )
        entries = [cases[q][variant] for q in ids]
        groups = clusters({q: claims[q]["cited_doc_ids"] for q in ids})
        evaluations = [
            evaluate(claims[q], row) for q, row in zip(ids, entries, strict=True)
        ]
        outcomes[variant] = evaluations
        stats = summarize(evaluations, groups)
        if variant == "supplied":
            stats["sentence_micro_f1"] = None
            stats["missing_evidence"] = len(claims) - len(ids)
        times = np.asarray([r["ms"] for r in entries])
        results[variant] = {
            **stats,
            "p50_ms": float(np.median(times)),
            "p95_ms": float(np.quantile(times, 0.95)),
            "total_ms": float(times.sum()),
            "max_rss_kib": max(r["rss_kib"] for r in entries),
            "reasons": dict(Counter(r["reason"] for r in entries if r["reason"])),
        }
    pairs = list(zip(outcomes["single"], outcomes["contrast"], strict=True))
    paired = {
        "only_single_grounded": sum(a["grounded"] > b["grounded"] for a, b in pairs),
        "only_contrast_grounded": sum(a["grounded"] < b["grounded"] for a, b in pairs),
        "both_grounded": sum(a["grounded"] * b["grounded"] for a, b in pairs),
        "neither_grounded": sum(
            not a["grounded"] and not b["grounded"] for a, b in pairs
        ),
        "wrong_to_grounded": sum(
            a["accepted"] and not a["correct"] and b["grounded"] for a, b in pairs
        ),
        "grounded_to_wrong": sum(
            a["grounded"] and b["accepted"] and not b["correct"] for a, b in pairs
        ),
    }
    return {
        "receipt": receipt,
        "predictions_sha256": digest(path),
        "scorer": digest(Path(__file__)),
        "shared_beir_ids": data["shared_beir_ids"],
        "shared_beir_texts": data["shared_beir_texts"],
        "setup_ms_per_case": data["setup_ms_per_case"],
        "summary": results,
        "paired": paired,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", type=Path)
    print(json.dumps(score(parser.parse_args().predictions), indent=2, allow_nan=False))
