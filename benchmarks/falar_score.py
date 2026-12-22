"""Evaluate sealed FalAR predictions. No speech files or transcripts in the report."""

import itertools
import json
import math
import re
from collections import Counter, defaultdict
from pathlib import Path

from check import HERE, digest, require
from falar_audio import DATA, INPUTS, prepare
from olm_score import interval

NEGATIONS = {"não", "nem", "nunca", "ninguém", "nada", "nenhum", "nenhuma", "jamais"}
NUMBERS = {
    "zero",
    "um",
    "uma",
    "dois",
    "duas",
    "três",
    "quatro",
    "cinco",
    "seis",
    "sete",
    "oito",
    "nove",
    "dez",
    "onze",
    "doze",
    "treze",
    "catorze",
    "quatorze",
    "quinze",
    "dezasseis",
    "dezassete",
    "dezoito",
    "dezanove",
    "vinte",
    "trinta",
    "quarenta",
    "cinquenta",
    "sessenta",
    "setenta",
    "oitenta",
    "noventa",
    "cem",
    "cento",
    "duzentos",
    "trezentos",
    "quatrocentos",
    "quinhentos",
    "seiscentos",
    "setecentos",
    "oitocentos",
    "novecentos",
    "mil",
    "milhão",
    "milhões",
}


def tokens(text):
    return re.findall(r"\w+", text)


def align(ref, hyp):
    """Levenshtein, preferring a diagonal edit on ties, then deletion."""
    a = [w.lower() for w in ref]
    b = [w.lower() for w in hyp]
    d = [list(range(len(b) + 1))]
    for i, x in enumerate(a, 1):
        row = [i]
        for j, y in enumerate(b, 1):
            row.append(min(d[-1][j - 1] + int(x != y), d[-1][j] + 1, row[-1] + 1))
        d.append(row)
    i, j = len(a), len(b)
    errors = {}
    while i or j:
        if i and j and d[i][j] == d[i - 1][j - 1] + int(a[i - 1] != b[j - 1]):
            i -= 1
            j -= 1
            if a[i] != b[j]:
                errors[i] = "substitutions"
        elif i and d[i][j] == d[i - 1][j] + 1:
            i -= 1
            errors[i] = "deletions"
        else:
            errors[-j] = "insertions"
            j -= 1
    require(len(errors) == d[-1][-1], "Edit audit")
    return errors


def measure(ref, segments):
    words = tokens(ref)
    heard = tokens(" ".join(s["text"] for s in segments))
    errors = align(words, heard)
    out = Counter({"words": len(words), "edits": len(errors)})
    out.update(errors.values())
    for i, w in enumerate(words):
        for kind, flag in (
            ("capitalized", i > 0 and w.istitle()),
            ("number", w.isdigit() or w.lower() in NUMBERS),
            ("negation", w.lower() in NEGATIONS),
        ):
            if flag:
                out[kind] += 1
                out[kind + "_errors"] += i in errors
    return out


def evaluate(rows, samples, refs, query):
    require(set(rows) == set(samples) == set(refs), "Population")
    methods = {}
    valid = {k: r for k, r in refs.items() if r and tokens(r)}
    duration = sum(samples[k]["duration"] for k in valid)
    require(duration > 0, "No scored audio")
    for mode in ("alone", "joint"):
        groups = defaultdict(Counter)
        costs = []
        stats = Counter()
        for k, r in rows.items():
            row = r[mode]
            costs.append(row["seconds"])
            stats["traced"] += int(row.get("traced", False))
            stats["loads"] += row["loads"]
            if k not in valid:
                continue
            seg = row.get("segments", [])
            counts = measure(refs[k], seg)
            counts["time_errors"] = int(
                any(
                    not (0 <= s["start"] <= s["end"] <= samples[k]["duration"] + 0.5)
                    for s in seg
                )
                or any(x["start"] > y["start"] for x, y in itertools.pairwise(seg))
            )
            hits = refs[k].count(query)
            found = (
                row["count"]
                if mode == "joint" and seg
                else sum(s["text"].count(query) for s in seg)
            )
            counts.update(
                {
                    "tp": min(hits, found),
                    "fn": max(0, hits - found),
                    "fp": max(0, found - hits),
                }
            )
            stats.update(counts)
            groups[samples[k]["component"]].update(counts)
        costs.sort()
        methods[mode] = {
            **stats,
            "wer": stats["edits"] / stats["words"],
            "interval": interval([(x["edits"], x["words"]) for x in groups.values()])
            if len(groups) > 1
            else None,
            "components": len(groups),
            "false_positives_per_hour": 3600 * stats["fp"] / duration,
            "statuses": dict(Counter(r[mode]["status"] for r in rows.values())),
            "peak_kib": max(r[mode]["peak"] or 0 for r in rows.values()),
            "p50": costs[len(costs) // 2],
            "p95": costs[math.ceil(0.95 * len(costs)) - 1],
            "wall_sum": sum(costs),
        }
    parity = {}
    for variant in ("alone", "pt", "en", "cli"):
        audited = [r for r in rows.values() if variant in r]
        parity[variant] = {
            "cases": len(audited),
            "agreed": sum(
                r[variant]["status"] == r["joint"]["status"] == "ok"
                and r[variant]["segments"] == r["joint"]["segments"]
                and (variant == "alone" or r[variant]["count"] == r["joint"]["count"])
                for r in audited
            ),
        }
    return {
        "clips": len(rows),
        "without_reference": len(rows) - len(valid),
        "seconds": duration,
        "methods": methods,
        "parity": parity,
        "case_max": max(r["elapsed"] for r in rows.values()),
    }


def run():
    report = json.loads((DATA / "asr.json").read_text())
    pin = report["receipt"]
    require(
        pin["inputs"] == digest(INPUTS)
        and pin["scorer"] == digest(Path(__file__))
        and pin["adapter"] == digest(HERE / "falar_mcp.py")
        and pin["transport"] == digest(HERE / "check.py"),
        "Receipt",
    )
    (seal,) = [
        p for p in DATA.glob("asr-*/predictions.json") if digest(p) == report["sealed"]
    ]
    require(json.loads((seal.parent / "freeze.json").read_text()) == pin, "Freeze")
    rows = {}
    for code, sha in json.loads(seal.read_text()).items():
        path = seal.parent / f"{code}.json"
        require(digest(path) == sha, "Prediction changed")
        rows[code] = json.loads(path.read_text())
    samples = json.loads(INPUTS.read_text())["samples"]
    require(set(rows) == set(samples), "Incomplete")
    return {
        **report,
        **evaluate(rows, samples, prepare(targets=True), pin["query"]),
        "interval_helper": digest(HERE / "olm_score.py"),
        "limitations": "Capitalized non-initial words proxy names. The number lexicon includes ambiguous articles. Search counts per clip have no word-level timing labels.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
