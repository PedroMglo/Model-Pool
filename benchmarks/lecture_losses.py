"""Retrospective attribution of lecture retrieval losses on the sealed tracks."""

import json
import re
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import ocw_score
from check import HERE, digest, require

from model_pool_mcp.retrieval import lexical, ranks


def terms(text):
    return set(re.findall(r"[^\W_]+", text.casefold()))


def explain(queries, fields, reference):
    stats = Counter()
    for target, query in queries.items():
        ballots = {}
        votes = Counter()
        for name, docs in fields.items():
            ranked = ranks(lexical(query, docs), positive_only=True)
            ballots[name] = {int(i): r for i, r in ranked.items()}
            for i, r in ballots[name].items():
                votes[i] += 1 / (60 + r)
        order = sorted(votes, key=lambda i: (-votes[i], i))
        speech, ocr = ballots["speech"], ballots["ocr"]
        top = sorted(speech, key=lambda i: (speech[i], i))
        correct = target in order[:1]
        stats["fusion_hits"] += correct
        stats["speech_hits"] += target in top[:1]
        stats["gains"] += correct and target not in top[:1]
        stats["lost_at_five"] += target in top[:5] and target not in order[:5]
        stats["gained_at_five"] += target in order[:5] and target not in top[:5]
        if target not in top[:1] or correct:
            continue
        winner = order[0]
        stats["losses"] += 1
        stats["target_ocr_empty"] += not fields["ocr"][target].strip()
        stats["target_ocr_unranked"] += target not in ocr
        stats["winner_both_votes"] += winner in ocr and winner in speech
        stats["winner_outside_speech_top5"] += winner not in top[:5]
        stats["winner_adjacent"] += abs(winner - target) == 1
        shared = terms(query) & terms(fields["ocr"][winner])
        stats["winner_ocr_single_term"] += len(shared) == 1
        stats["winner_ocr_only_short"] += bool(shared) and max(map(len, shared)) <= 3
    speech_ref = reference["speech"]
    require(
        stats["speech_hits"] == speech_ref["hit1"]
        and stats["fusion_hits"] == reference["fusion"]["hit1"]
        and stats["gains"] == speech_ref["fusion_gained"]
        and stats["losses"] == speech_ref["fusion_lost"]
        and stats["gained_at_five"] - stats["lost_at_five"]
        == reference["fusion"]["hit5"] - speech_ref["hit5"],
        "Ranking mismatch",
    )
    return dict(stats)


def review():
    report = HERE / "results/ocw.json"
    original = ocw_score.retrieve
    rows = []

    def observe(queries, fields):
        summary = original(queries, fields)
        rows.append(explain(queries, fields, summary))
        return summary

    with patch.object(ocw_score, "retrieve", observe):
        result = ocw_score.score()
    require(result == json.loads(report.read_text()), "Lecture replay")
    return {
        "source": digest(report),
        "adapter": digest(Path(__file__)),
        "methods": dict(zip(ocw_score.MODES, rows, strict=True)),
        "scope": "Post hoc. Winner and target counts refer to speech Hit@1 lost by fusion. Short terms have at most three characters. Categories can overlap.",
    }


if __name__ == "__main__":
    print(json.dumps(review(), indent=2, allow_nan=False))
