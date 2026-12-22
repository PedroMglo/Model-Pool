"""Audit previously sealed mixed-speaker clips. Only counts leave the private store."""

import itertools
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median
from zipfile import ZipFile

from ami_center import MODES, PLAN, REPORT, SEALED, SECONDS, WORK, pin, receipts
from ami_clock import timed_words, tokenize
from check import HERE, digest, require
from falar_score import align
from horizon_trial import save
from media_inventory import AMI, AMI_HASH
from ocw_score import distance
from paired import interval

from model_pool_mcp.qualification import seal


def reference(channels, start):
    points = []
    missing = 0
    for channel, tokens in channels.items():
        for i, (word, span) in enumerate(tokens):
            if span is None:
                missing += 1
                continue
            mid = sum(span) / 2
            if start <= mid < start + SECONDS:
                points.append((mid, channel, i, word, span[0]))
    require(points, "No timed words")
    return (
        [p[3] for p in sorted(points)],
        [p[3] for p in sorted(points, key=lambda p: (p[4], p[1], p[2]))],
        missing,
    )


def references(items):
    from defusedxml.ElementTree import fromstring

    require(digest(AMI) == AMI_HASH, "Annotation archive")
    speakers = defaultdict(set)
    refs = {}
    with ZipFile(AMI) as z:

        def xml(path):
            require(z.getinfo(path).file_size < 5000000, "Annotation size")
            return fromstring(z.read(path), forbid_dtd=True)

        meta = {
            r.attrib["observation"]: r
            for r in xml("corpusResources/meetings.xml").findall("meeting")
        }
        for key, row in items.items():
            people = {
                s.attrib["nxt_agent"]: s.attrib["global_name"]
                for s in meta[key].findall("speaker")
            }
            require(
                len(people) == len(set(people.values())) == 4 and all(people.values()),
                "Channels",
            )
            speakers[key[:-1]].update(people.values())
            channels = {
                c: timed_words(xml(f"words/{key}.{c}.words.xml")) for c in people
            }
            refs[key] = reference(channels, row["first"] / 16000)
    require(
        len(speakers) == 5
        and all(
            a.isdisjoint(b) for a, b in itertools.combinations(speakers.values(), 2)
        ),
        "Participant overlap",
    )
    return refs


def count(ref, onset, segments):
    hyp = tokenize(" ".join(t for _, _, t in segments))
    errors = align(ref, hyp)
    require(len(errors) == distance(hyp, ref), "Edit mismatch")
    counts = Counter(errors.values())
    return {
        "words": len(ref),
        "heard": len(hyp),
        "edits": len(errors),
        "onset_edits": distance(hyp, onset),
        **{k: counts[k] for k in ("substitutions", "insertions", "deletions")},
    }


def paired(groups):
    samples = list(groups.values())

    def change(draw):
        return sum(d for d, _ in draw) / sum(n for _, n in draw)

    draws = sorted(change(s) for s in itertools.product(samples, repeat=len(samples)))
    return {
        "delta": change(samples),
        "interval": interval([(k, d, n) for k, (d, n) in groups.items()]),
        "exhaustive": [draws[len(draws) // 40], draws[-1 - len(draws) // 40]],
    }


def summarize(rows, mode):
    totals = Counter()
    times = []
    agrees = Counter()
    groups = defaultdict(Counter)
    statuses = Counter()
    for row in rows:
        result = row[mode]
        counts = result["counts"]
        require(
            counts["words"] > 0
            and counts["edits"]
            == sum(counts[k] for k in ("insertions", "deletions", "substitutions"))
            and counts["words"] - counts["deletions"] + counts["insertions"]
            == counts["heard"]
            and all(type(v) is int and v >= 0 for v in counts.values()),
            "Word accounting",
        )
        totals.update(counts)
        groups[row["group"]].update(counts)
        times.append(result["seconds"])
        statuses[result["status"]] += 1
        agrees.update(result["parity"])
    return {
        **totals,
        "wer": totals["edits"] / totals["words"],
        "onset_wer": totals["onset_edits"] / totals["words"],
        "interval": interval([(g, v["edits"], v["words"]) for g, v in groups.items()]),
        "groups": dict(groups),
        "statuses": dict(statuses),
        "parity": dict(agrees),
        "p50": median(times),
        "p95": sorted(times)[18],
        "wall_sum": sum(times),
        "peak_kib": max(row[mode]["peak_kib"] for row in rows),
    }


def summary(rows):
    methods = {m: summarize(rows, m) for m in MODES}
    a, b = [methods[m]["groups"] for m in MODES]
    require(
        len(a) == 5 and all(a[k]["words"] == b[k]["words"] for k in a),
        "Unpaired groups",
    )
    pairs = {k: (b[k]["edits"] - v["edits"], v["words"]) for k, v in a.items()}
    return {"methods": methods, "paired": paired(pairs)}


def evaluate():
    plan = json.loads(PLAN.read_bytes())
    frozen = json.loads(SEALED.read_bytes())
    require(
        pin() == plan and frozen == {**receipts(plan), "elapsed": frozen["elapsed"]},
        "Changed predictions",
    )
    refs = references(plan["items"])
    rows = []
    for i, (key, (ref, onset, missing)) in enumerate(refs.items()):
        row = {"group": str(i // 4), "untimed_in_recording": missing}
        for mode in MODES:
            calls = json.loads((WORK / f"{key}-{mode}.json").read_bytes())
            require(
                set(calls)
                == ({"analyze", "pt", "en", "cli"} if i % 4 == 0 else {"analyze"}),
                "Interfaces",
            )
            main = calls["analyze"]
            segs = main["segments"]
            row[mode] = {
                "counts": count(ref, onset, segs),
                "parity": {
                    k: int(bool(segs) and c["segments"] == segs)
                    for k, c in calls.items()
                    if k != "analyze"
                },
                "statuses": {k: c["status"] for k, c in calls.items()},
                "elapsed": sum(c["seconds"] for c in calls.values()),
                **{k: main[k] for k in ("status", "seconds", "peak_kib")},
            }
        rows.append(row)
    require(
        frozen == {**receipts(plan), "elapsed": frozen["elapsed"]}, "Prediction drift"
    )
    return {
        "receipt": {k: v for k, v in plan.items() if k != "items"},
        "population": seal(plan["items"]),
        "plan": digest(PLAN),
        "sealed": digest(SEALED),
        "events": frozen["events"],
        "elapsed": frozen["elapsed"],
        "scoring": {
            p.name: digest(p)
            for p in (Path(__file__), HERE / "ocw_score.py", HERE / "paired.py")
        },
        "rows": rows,
        **summary(rows),
    }


if __name__ == "__main__":
    data = evaluate()
    if sys.argv[1:] == ["publish"]:
        save(REPORT, data)
    elif sys.argv[1:] == ["verify"]:
        require(json.loads(REPORT.read_bytes()) == data, "Report drift")
    else:
        raise SystemExit("publish | verify")
    print(data["paired"])
