"""Evaluate the effect of replacing timed supplied speech with frozen ASR results."""

import hashlib
import json
import math
import time
from collections import Counter, defaultdict

from ami_asr import LIMIT, RATE, WORK, pin, windows
from ami_clock import CLOCK
from ami_mirror import INDEX
from check import HERE, digest, require
from paired import paired
from qmsum_rank import exported, read
from qmsum_score import compare, spans, summarize
from scifact_score import bm25, words

ALIGNMENT = HERE / "results/m05-clock.json"
WIDTH = 30


def bucket(a, b):
    require(0 <= a < b and math.isfinite(b), "Clock")
    return int((a + b) / (2 * WIDTH))


def shortlist(segments, questions):
    groups = defaultdict(list)
    for a, b, text in segments:
        if words(text):
            groups[bucket(a, b)].append(text)
    if not groups:
        return [[] for _ in questions]
    corpus = {k: " ".join(groups[k]) for k in sorted(groups)}
    ranks = bm25(corpus, dict(enumerate(questions)))
    return [ranks[i][:3] for i in range(len(questions))]


def turns_for(clock, chosen):
    return {i for i, t in enumerate(clock) if t and bucket(*t) in chosen}


def prepared():
    seal = WORK / "sealed.json"
    hashes = read(seal)
    receipt = read(WORK / "receipt.json")
    require(
        pin() == receipt and all(digest(WORK / k) == v for k, v in hashes.items()),
        "Speech seal",
    )
    info = read(ALIGNMENT)
    require(
        info["clock"] == digest(CLOCK)
        and info["adapter"] == digest(HERE / "ami_clock.py"),
        "Coordinates",
    )
    files = read(INDEX)["files"]
    require(
        len(hashes) == sum(len(windows(r["frames"])) for r in files.values()), "Clips"
    )
    source = {hashlib.sha256(k.encode()).hexdigest(): k for k in files}
    clocks = read(CLOCK)
    rows = []
    times = []
    cold = []
    audits = []
    counts = Counter()
    peak = missing = samples = longest = 0
    for meeting in exported():
        k = source[meeting["key"]]
        clock = clocks[k]
        require(
            len(clock) == meeting["length"] and files[k]["split"] == meeting["split"],
            "Join",
        )
        transcript = [
            (*span, text)
            for span, text in zip(clock, meeting["turns"], strict=True)
            if span
        ]
        predicted = []
        duration = 0
        for i, (start, end) in enumerate(windows(files[k]["frames"])):
            name = f"{k}-{i:03}.json"
            require(name in hashes, "Missing")
            r = read(WORK / name)
            require(r["frames"] == [start, end], "Bounds")
            counts[r.get("error", "ok")] += 1
            if r["status"] != "ok":
                missing += end - start
            samples += end - start
            if i == 0:
                cold.append(r["seconds"])
            times.append(r["seconds"])
            duration += r["elapsed"]
            peak = max(peak, r["peak_kib"] or 0)
            if "parity" in r:
                audits.append(r["parity"])
            predicted.extend(
                (a + start / RATE, b + start / RATE, t) for a, b, t in r["segments"]
            )
        begin = time.monotonic()
        ranking = {
            m: shortlist(v, meeting["questions"])
            for m, v in [("asr", predicted), ("supplied", transcript)]
        }
        duration += time.monotonic() - begin
        require(duration < LIMIT, "Meeting deadline")
        longest = max(longest, duration)
        rows.append({"key": meeting["key"], "choices": ranking})
    require(len(rows) == len(files), "Meetings")
    times.sort()
    report = {
        "receipt": receipt,
        "sealed": digest(seal),
        "clock": digest(ALIGNMENT),
        "clips": len(times),
        "audio_seconds": samples / RATE,
        "missing_seconds": missing / RATE,
        "max_meeting_seconds": longest,
        "statuses": counts,
        "seconds": sum(times),
        "p50": times[len(times) // 2],
        "p95": times[math.ceil(0.95 * len(times)) - 1],
        "first_clip_seconds": sum(cold),
        "first_clips": len(cold),
        "peak_kib": peak,
        "audits": len(audits),
        "parity": {lang: sum(r[lang] for r in audits) for lang in ("pt", "en", "cli")},
    }
    return rows, report


def score():
    folder = WORK.parent
    predictions = folder / "timed-predictions.json"
    rows, report = prepared()
    with predictions.open("x") as f:
        json.dump(rows, f, sort_keys=True)
    report["timed_seal"] = digest(predictions)
    clocks = {hashlib.sha256(k.encode()).hexdigest(): v for k, v in read(CLOCK).items()}
    summaries = defaultdict(lambda: defaultdict(list))
    excluded = Counter()
    missed = Counter()
    for truth, row in zip(exported(True), read(predictions), strict=True):
        key = truth["key"]
        part = truth["split"]
        require(key == row["key"], "Meeting key")
        clock = clocks[key]
        for values, a, b in zip(
            truth["labels"],
            row["choices"]["asr"],
            row["choices"]["supplied"],
            strict=True,
        ):
            try:
                refs = spans(values, len(clock))
            except (TypeError, ValueError):
                excluded[part] += 1
                continue
            missed[part] += sum(clock[i] is None for i in set.union(*refs))
            for name, hits in (("asr", a), ("supplied", b)):
                chosen = turns_for(clock, hits)
                summaries[part][name].append((truth["unit"], compare(chosen, refs)))
    require(
        sum(len(r["asr"]) for r in summaries.values()) + sum(excluded.values()) == 847,
        "Queries",
    )
    report["splits"] = {}
    for part, methods in summaries.items():
        report["splits"][part] = {
            "invalid_labels": excluded[part],
            "missing_reference_turns": missed[part],
            "scores": {k: summarize(v) for k, v in methods.items()},
            "asr_minus_supplied": paired(
                (unit, a["f1"], b["f1"])
                for (unit, a), (_, b) in zip(
                    methods["supplied"], methods["asr"], strict=True
                )
            ),
        }
    require(report["timed_seal"] == digest(predictions), "Ranking drift")
    return report


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
