"""Audit independent timestamps, paired costs and transcript error counts."""

import json
import re
from collections import Counter

import falar_score
import shared_speech as study
from check import HERE, LOCK, digest, require
from paired import interval

from model_pool_mcp.qualification import seal


def locations(segments):
    return [
        [s["start"], i, m.start() + 1]
        for s in segments
        for i, line in enumerate(s["text"].splitlines(), 1)
        for m in re.finditer(re.escape(study.QUERY), line)
    ]


def read(path):
    return json.loads(path.read_text())


def score():
    pin = read(study.PLAN)
    root = study.ROOT
    receipt = read(root / "seal")
    keys = study.sample()
    require(
        pin["protocol"] == LOCK
        and pin["adapter"] == digest(HERE / "shared_speech.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and receipt["plan"] == digest(study.PLAN)
        and set(receipt["files"]) == {f"{key}.json" for key in keys}
        and all(digest(root / k) == v for k, v in receipt["files"].items())
        and pin["sample"] == seal(keys),
        "Predictions",
    )
    refs = study.coraa.index(labels=True)
    stats = {"joint": Counter(), "separate": Counter()}
    meta = Counter()
    diffs = []
    parity = []
    longest = 0
    for i, key in enumerate(keys):
        data = read(root / f"{key}.json")
        longest = max(longest, data["elapsed"])
        require(("parity" in data) == (i % 8 == 0), "Audit population")
        if "parity" in data:
            parity.append(data["parity"])
        full, speech, search = (data[k] for k in ("joint", "transcribe", "literal"))
        options = {"joint": [full], "separate": [speech, search]}
        for mode, rows in options.items():
            first, last = rows[0], rows[-1]
            stats[mode].update(
                calls=len(rows),
                seconds=sum(r["seconds"] for r in rows),
                loads=sum(r.get("loads", 0) for r in rows),
                steps=sum(r.get("steps", 0) for r in rows),
                failed_calls=sum("error" in r for r in rows),
            )
            stats[mode]["peak_kib"] = max(
                stats[mode]["peak_kib"], *(r.get("peak", 0) for r in rows)
            )
            segments = first.get("segments", [])
            expected = refs[key].count(study.QUERY)
            hits = last.get("locations", [])
            if segments and "locations" in last:
                stats[mode].update(
                    complete=1, exact_locations=int(locations(segments) == hits)
                )
            stats[mode].update(falar_score.measure(refs[key], segments))
            stats[mode].update(
                tp=min(len(hits), expected),
                fp=max(0, len(hits) - expected),
                fn=max(0, expected - len(hits)),
            )
        diffs.append((key, full["seconds"] - speech["seconds"] - search["seconds"], 1))
        meta.update(
            same_transcript=int(
                "segments" in full and full["segments"] == speech.get("segments")
            ),
            same_locations=int(
                "locations" in full and full["locations"] == search.get("locations")
            ),
            faster=int(diffs[-1][1] < 0),
        )
    require(longest < pin["case_seconds"], "Timeout")
    for item in stats.values():
        item["wer"] = item["edits"] / item["words"]
    return {
        "receipt": pin,
        "sealed": digest(root / "seal"),
        "costs": stats,
        "paired": meta,
        "max_case_seconds": longest,
        "mean_time_change_interval": interval(diffs),
        "parity": parity,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
