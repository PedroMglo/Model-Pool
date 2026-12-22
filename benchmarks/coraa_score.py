"""Evaluate the sealed Portuguese clips by recording without disclosing any speech."""

import json
import math
from collections import Counter

import coraa
import falar_score as wer
from check import HERE, digest, require
from paired import interval


def sequence(text, kind):
    words = [w.lower() for w in wer.tokens(text)]
    if kind == "number":
        return [w for w in words if w.isdigit() or w in wer.NUMBERS]
    return [w for w in words if w in wer.NEGATIONS]


def evaluate(references, hypotheses):
    require(references.keys() == hypotheses.keys(), "Population")
    accepted = {k for k, v in hypotheses.items() if v}
    positive = {k for k, v in references.items() if v}
    correct = {k for k in accepted if hypotheses[k] == references[k]}
    n, m = len(accepted), len(positive)
    return {
        "targets": m,
        "accepted": n,
        "correct": len(correct),
        "false_on_absent": len(accepted - positive),
        "wrong_sequence": len((accepted & positive) - correct),
        "coverage": len(accepted & positive) / m if m else None,
        "precision": len(correct) / n if n else None,
        "recall": len(correct) / m if m else None,
        "f1": 2 * len(correct) / (n + m) if n + m else None,
    }


def compare_sequences(refs, texts):
    out = {}
    for kind in ("negation", "number"):
        references = {k: sequence(v, kind) for k, v in refs.items()}
        proposed = {
            name: {k: sequence(v, kind) for k, v in group.items()}
            for name, group in texts.items()
        }
        for mode in coraa.MODES:
            a, b = [proposed[model + "." + mode] for model in coraa.MODELS]
            proposed["agree." + mode] = {k: a[k] if a[k] == b[k] else [] for k in refs}
        out[kind] = {
            name: evaluate(references, guesses) for name, guesses in proposed.items()
        }
    return out


def score():
    folder = coraa.WORK
    pin = json.loads((folder / "receipt.json").read_text())
    path = folder / "sealed.json"
    manifest = json.loads(path.read_text())
    records = {}
    audio = {}
    longest = 0
    population = coraa.index()
    hashes = manifest["hashes"]
    require(
        pin == coraa.pin() and len(hashes) == len(population) * len(coraa.MODELS),
        "Receipt",
    )
    for key in population:
        cost = manifest["setup"]
        for model in coraa.MODELS:
            source = folder / f"{model}-{key}.json"
            require(digest(source) == hashes[source.name], "Seal")
            row = json.loads(source.read_text())
            cost += row["elapsed"]
            stamp = (row["sha256"], row["duration"])
            require(audio.setdefault(key, stamp) == stamp, "Waveform")
            for mode in coraa.MODES:
                records.setdefault(model + "." + mode, {})[key] = row["rows"][mode]
        longest = max(longest, cost)
    require(longest < pin["case_seconds"], "Deadline")
    prior = {
        r["sha256"]
        for r in json.loads((HERE / "falar-inputs.json").read_text())[
            "samples"
        ].values()
    }
    refs = {k: v for k, v in coraa.index(labels=True).items() if wer.tokens(v)}
    valid_audio = {a[0] for a in audio.values()}
    methods = {}
    texts = {}
    errors = {}
    for name, rows in records.items():
        stats = Counter()
        groups = []
        texts[name] = {}
        errors[name] = {}
        times = sorted(r["seconds"] for r in rows.values())
        audits = [r["parity"] for r in rows.values() if r["parity"]]
        for k, ref in refs.items():
            segments = [{"text": t} for _, _, t in rows[k].get("segments", [])]
            texts[name][k] = " ".join(s["text"] for s in segments)
            metric = wer.measure(ref, segments)
            stats.update(metric)
            groups.append((population[k][1], metric["edits"], metric["words"]))
            errors[name][k] = metric["edits"]
        methods[name] = {
            "counts": dict(stats),
            "wer": stats["edits"] / stats["words"],
            "interval": interval(groups),
            "traced": sum("segments" in r for r in rows.values()),
            "failures": dict(
                Counter(r["error"] for r in rows.values() if "error" in r)
            ),
            "seconds": sum(times),
            "p50": times[len(times) // 2],
            "p95": times[math.ceil(0.95 * len(times)) - 1],
            "peak_kib": max(r["peak"] or 0 for r in rows.values()),
            "audits": len(audits),
            "parity": [sum(col) for col in zip(*audits, strict=True)],
            "all_exact": sum(all(r) for r in audits),
        }
    comparisons = {}
    for control, candidate in [
        ("whisper-base.adaptive", "whisper-base.fixed"),
        ("whisper-small.adaptive", "whisper-small.fixed"),
        ("whisper-base.adaptive", "whisper-small.adaptive"),
        ("whisper-base.fixed", "whisper-small.fixed"),
    ]:
        paired = [
            (
                population[k][1],
                errors[candidate][k] - errors[control][k],
                len(wer.tokens(refs[k])),
            )
            for k in refs
        ]
        comparisons[control + " to " + candidate] = {
            "delta": methods[candidate]["wer"] - methods[control]["wer"],
            "interval": interval(paired),
            "improved": sum(d < 0 for _, d, _ in paired),
            "worse": sum(d > 0 for _, d, _ in paired),
            "unchanged": sum(d == 0 for _, d, _ in paired),
        }
    return {
        "receipt": pin,
        "sealed": digest(path),
        "setup": manifest["setup"],
        "max_case": longest,
        "duration": sum(a[1] for a in audio.values()),
        "distinct_audio": len(valid_audio),
        "matches_falar": len(prior & valid_audio),
        "scored": len(refs),
        "methods": methods,
        "comparisons": comparisons,
        "sequences": compare_sequences(refs, texts),
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
