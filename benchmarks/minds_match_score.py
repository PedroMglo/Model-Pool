"""Audit both private seals, replay identity matching and publish anonymous counts."""

import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import falar_score
import minds_audio as speech
import minds_match as match
from check import HERE, LOCK, digest, require
from context_migration import seal
from horizon_trial import save
from minds_audio import SIZES, read
from transcript_score import COSTS, measure, summarize

from examples.phrase_check import phrase_check
from examples.transcript_review import review

REPORT = HERE / "results/minds-audio.json"


def audit_speech(rows):
    report = {}
    for locale in SIZES:
        refs = speech.column(locale, "transcription")
        total = Counter()
        times = []
        statuses = Counter()
        peaks = []
        for (language, idx), row in rows.items():
            if language != locale:
                continue
            segments = row.get("segments", [])
            status = row["status"]
            require(
                (status == "ok") == bool(segments)
                and bool(segments) == ("error" not in row),
                "Missing speech",
            )
            require(
                0 < row["seconds"] <= speech.POLICY["max_seconds"]
                and 0 < row["duration"] <= 300
                and row["steps"] in (0, 1)
                and row["loads"] in (0, 1),
                "Speech cost",
            )
            if segments:
                require(
                    row["steps"] == row["loads"] == 1
                    and row["evidence"] != seal([])
                    and all(
                        0 <= a < b <= row["duration"] + 0.001 and t.strip()
                        for a, b, t in segments
                    ),
                    "Empty speech",
                )
            times.append(row["seconds"])
            statuses[status] += 1
            if row["peak"] is not None:
                peaks.append(row["peak"])
            total.update(
                audio_seconds=row["duration"], loads=row["loads"], steps=row["steps"]
            )
            counts = falar_score.measure(
                refs[idx], [{"text": t} for _, _, t in segments]
            )
            require(counts["words"] > 0, "Empty reference")
            for key in ("words", "edits", "substitutions", "insertions", "deletions"):
                total[key] += counts[key]
        require(
            len(times) == 112
            and peaks
            and 0 < max(peaks) <= speech.POLICY["max_mib"] * 1024,
            "Speech inventory",
        )
        report[locale[:2]] = {
            **total,
            "statuses": dict(statuses),
            "clips": len(times),
            "seconds": sum(times),
            "median_seconds": median(times),
            "p95_seconds": sorted(times)[math.ceil(0.95 * len(times)) - 1],
            "peak_kib": max(peaks),
            "peaks_measured": len(peaks),
            "word_error_rate": total["edits"] / total["words"],
        }
    return report


def replay(row, left, right, kept):
    calls = row["calls"]
    require(
        row["identity"] == match.identity(left, right, kept)
        and row["input"] == seal([left, right])
        and row["rows"] == len(left) == len(kept)
        and len(right) == 56
        and kept == sorted(set(kept))
        and 0 <= kept[0] <= kept[-1] < 56
        and set(calls) == {"e5", "mini"},
        "Match inventory",
    )
    pairs = {}
    for arm, call in calls.items():
        pairs[arm] = {tuple(p) for p in call["links"]}
        require(
            len(pairs[arm]) == len(call["links"]) > 0
            and call["steps"]
            == 1 + math.ceil(len(left) / 16) + math.ceil(len(right) / 16)
            and call["loads"] == 2
            and 0 < call["peak"] <= 1024 * match.BUDGET["max_mib"]
            and call["seconds"] > 0
            and call["evidence"] != seal([])
            and len(call["evidence"]) == 64,
            "Matching cost or trace",
        )
    choices = review(left, right, **pairs)
    choices["phrase"] = phrase_check(left, right)
    native = row["lexical_and_review_seconds"]
    phrase = row["phrase_seconds"]
    require(
        phrase > 0
        and native > 0
        and sum(c["seconds"] for c in calls.values()) + phrase + native
        <= match.BUDGET["max_seconds"]
        and sum(c["steps"] for c in calls.values()) <= match.BUDGET["max_steps"],
        "Shared matching budget",
    )
    require(
        row["decisions"] == {k: sorted(map(list, v)) for k, v in choices.items()},
        "Changed links",
    )
    return {k: {(kept[i], j) for i, j in v} for k, v in choices.items()}


def qualifies(arms, key):
    r = arms[key]
    if r["present"] == 0:
        return r["wrong"] == 0
    return (
        (r["precision"] or 0) >= 0.98
        and r["recall"] >= 0.80
        and all(r["utility"] > a["utility"] for k, a in arms.items() if k != key)
    )


def cost(row, key):
    if key == "phrase":
        return row["phrase_seconds"]
    native = (
        0 if key in {"e5", "mini", "agreement"} else row["lexical_and_review_seconds"]
    )
    return native + sum(row["calls"][name]["seconds"] for name in COSTS[key])


def score():
    plan = read(match.PLAN)
    stamp = read(match.STAMP)
    require(
        plan == match.pin()
        and stamp["audio"] == digest(speech.STAMP)
        and stamp["plan"] == digest(match.PLAN)
        and stamp["protocol"] == read(speech.STAMP)["protocol"],
        "Seal",
    )
    recordings = match.speech_rows()
    audio = audit_speech(recordings)
    totals = defaultdict(lambda: defaultdict(Counter))
    timings = defaultdict(Counter)
    changes = defaultdict(lambda: defaultdict(Counter))
    batches = {}
    for name, left, right, kept, truth in match.cases(recordings):
        lang, _, mix = name.split("-")
        cell = lang + "-" + mix
        path = match.FOLDER / (name + ".json")
        require(
            name not in batches and digest(path) == stamp["predictions"][name],
            "Batch seal",
        )
        row = read(path)
        proposals = replay(row, left, right, kept)
        require(set(proposals) == set(plan["arms"]), "Methods")
        batch = {
            "usable": len(kept),
            "present": len(truth),
            "counts": {},
            "calls": {
                k: {f: v for f, v in c.items() if f != "links"}
                for k, c in row["calls"].items()
            },
            "lexical_and_review_seconds": row["lexical_and_review_seconds"],
            "phrase_seconds": row["phrase_seconds"],
        }
        for key, links in proposals.items():
            counted = measure(56, truth, links)
            totals[cell][key].update(counted)
            timings[cell][key] += cost(row, key)
            batch["counts"][key] = [
                counted[k] for k in ("correct", "wrong", "unsupported")
            ]
            if key in ("phrase", "review"):
                add = links - proposals["strong"]
                drop = proposals["strong"] - links
                changes[cell][key].update(
                    recovered=len(truth & add),
                    lost=len(truth & drop),
                    introduced=len(add - truth),
                    prevented=len(drop - truth),
                )
        batches[name] = batch
    require(
        len(batches) == 12 and batches.keys() == stamp["predictions"].keys(),
        "Missing condition",
    )
    cells = {}
    for cell, methods in totals.items():
        lang, _ = cell.split("-")
        arms = {k: summarize(counts) for k, counts in methods.items()}
        cells[cell] = {
            "arms": arms,
            "changes_from_strong": dict(changes[cell]),
            "matching_seconds": dict(timings[cell]),
            "pipeline_seconds": {
                k: t + audio[lang]["seconds"] for k, t in timings[cell].items()
            },
            "passes": {k: qualifies(arms, k) for k in ("review", "phrase")},
        }
    calls = len(recordings) + sum(len(b["calls"]) for b in batches.values())
    return {
        "protocol": LOCK,
        "plans": {"speech": digest(speech.PLAN), "match": digest(match.PLAN)},
        "seals": {"speech": digest(speech.STAMP), "match": digest(match.STAMP)},
        "scorer": digest(Path(__file__)),
        "scope": plan["scope"],
        "cost": plan["cost"],
        "mcp_calls": {"preview": calls, "analyze": calls},
        "audio": audio,
        "batches": batches,
        "columns": ["correct", "wrong", "unsupported"],
        "cells": cells,
        "all_conditions": {
            k: all(c["passes"][k] for c in cells.values()) for k in ("review", "phrase")
        },
    }


if __name__ == "__main__":
    data = score()
    if REPORT.exists():
        require(read(REPORT) == data, "Report drift")
    else:
        save(REPORT, data)
    print("Verified", digest(REPORT))
