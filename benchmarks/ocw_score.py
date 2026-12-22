"""Evaluate lecture timing against held-out official captions after sealing."""

import json
import math
import re
from collections import Counter
from statistics import median

from check import digest, require
from falar_score import tokens
from ocw import BASE, MANIFEST, MODES, PLAN, WORK, receipt

from model_pool_mcp.retrieval import lexical, ranks


def distance(a, b):
    prior = list(range(len(b) + 1))
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(prior[j - 1] + int(x != y), row[-1] + 1, prior[j] + 1))
        prior = row
    return prior[-1]


def cues(raw):
    require(raw.lstrip("\ufeff").startswith("WEBVTT"), "Caption format")
    matches = list(
        re.finditer(r"(?m)^(?:(\d+):)?(\d{2}):(\d{2}\.\d+)\s+-->[^\n]*\n", raw)
    )
    require(matches and len(matches) == raw.count("-->"), "Caption cues")
    for m in matches:
        start = int(m[1] or "0") * 3600 + int(m[2]) * 60 + float(m[3])
        content = raw[m.end() :].split("\n\n", 1)[0]
        require("-->" not in content, "Cue separation")
        yield start, re.sub("<[^>]+>", "", content).strip()


def retrieve(queries, fields):
    hits = {k: [] for k in ("ocr", "speech", "fusion")}
    for idx, query in sorted(queries.items()):
        scores = {
            k: ranks(lexical(query, docs), positive_only=True)
            for k, docs in fields.items()
        }
        for name, ranking_rows in hits.items():
            active = scores.values() if name == "fusion" else [scores[name]]
            combined = Counter()
            for ranking in active:
                for pos, rank in ranking.items():
                    combined[int(pos)] += 1 / (60 + rank)
            order = sorted(combined, key=lambda k: (-combined[k], k))
            ranking_rows.append((idx, order))
    summary = {}
    for name, pairs in hits.items():
        errors = [abs(i - top[0]) * 30 for i, top in pairs if top]
        summary[name] = {
            "ranked": len(errors),
            "hit1": sum(i in top[:1] for i, top in pairs),
            "hit5": sum(i in top[:5] for i, top in pairs),
            "mae_seconds": sum(errors) / len(errors) if errors else None,
        }
    for name in fields:
        control = [i in top[:1] for i, top in hits[name]]
        team = [i in top[:1] for i, top in hits["fusion"]]
        summary[name]["fusion_gained"] = sum(
            b and not a for a, b in zip(control, team, strict=True)
        )
        summary[name]["fusion_lost"] = sum(
            a and not b for a, b in zip(control, team, strict=True)
        )
    return summary


def score():
    data = json.loads((WORK / "seal").read_text())
    plan = json.loads(PLAN.read_text())
    require(data["plan"] == digest(PLAN) and receipt() == plan, "Plan")
    meta = json.loads(MANIFEST.read_text())
    cases = meta["clips"]
    expected = {f"{i}-{mode}.json" for i in range(len(cases)) for mode in MODES}
    require(
        expected == data["hashes"].keys()
        and all(digest(WORK / k) == h for k, h in data["hashes"].items()),
        "Seal",
    )
    source = BASE / "captions.vtt"
    require(digest(source) == meta["reference"], "Reference captions")
    rows = list(cues(source.read_text()))
    bins = math.ceil(meta["duration"] / 30)
    ref = tokens(" ".join(t for _, t in rows).casefold())
    queries = {}
    for start, text in rows:
        require(0 <= start < meta["duration"], "Caption clock")
        if len(tokens(text)) >= 4:
            queries.setdefault(int(start // 30), text)
    require(queries and ref, "Captions")
    results = {}
    for mode in MODES:
        fields = {k: [""] * bins for k in ("ocr", "speech")}
        calls = []
        frames = readable = clipped = 0
        tails = []
        transcription = []
        for i, case in enumerate(cases):
            row = json.loads((WORK / f"{i}-{mode}.json").read_text())
            calls.append(row)
            result = row["result"]
            if not result:
                continue
            events = result["events"]
            clipped += int(result["sampling"]["first_skipped_at_limit"] is not None)
            tails.append(case["duration"] - events[-1]["at"])
            for event in events:
                frames += 1
                text = event.get("ocr", "").strip()
                readable += int(bool(text))
                pos = int((case["v"]["offset"] + event["at"]) // 30)
                require(0 <= pos < bins, "Video clock")
                fields["ocr"][pos] += " " + text
            for segment in result["transcribed"]:
                pos = int((case["a"]["offset"] + segment["start"]) // 30)
                require(0 <= pos < bins, "Speech clock")
                fields["speech"][pos] += " " + segment["text"]
                transcription.extend(tokens(segment["text"].casefold()))
        edits = distance(ref, transcription)
        costs = sorted(r["seconds"] for r in calls)
        results[mode] = {
            "statuses": dict(Counter(r["status"] for r in calls)),
            "traced": sum(bool(r["result"]) for r in calls),
            "audit": [r["parity"] for r in calls if r["parity"]],
            "speech_words": len(transcription),
            "edits": edits,
            "wer": edits / len(ref),
            "samples": frames,
            "text_samples": readable,
            "capped": clipped,
            "max_tail_seconds": max(tails, default=None),
            "covered_bins": {
                k: sum(bool(s.strip()) for s in docs) for k, docs in fields.items()
            },
            "retrieval": retrieve(queries, fields),
            "seconds": sum(costs),
            "p50": median(costs),
            "p95": costs[math.ceil(0.95 * len(costs)) - 1],
            "first": calls[0]["seconds"],
            "peak": max(r["peak"] for r in calls),
            "max_case_seconds": max(r["elapsed"] for r in calls),
        }
    return {
        "receipt": plan,
        "seal": digest(WORK / "seal"),
        "reference_words": len(ref),
        "captions": len(rows),
        "bins": bins,
        "queries": len(queries),
        "methods": results,
        "scope": "Caption-derived queries, speech and screen text assigned by start timestamp. Joint retrieval diagnostic. No M03 or M04 score.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
