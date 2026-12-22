"""Replay a post hoc repetition guard on private sealed speech, with no decoding."""

import json
from collections import Counter
from pathlib import Path

import coraa
import falar_score as wer
from check import HERE, digest, require

from model_pool_mcp import speech_quality


def segments(row):
    return [{"text": t, "start": a, "end": b} for a, b, t in row["segments"]]


def evaluate():
    source = HERE / "results/m01-coraa.json"
    baseline = json.loads(source.read_text())
    seal = coraa.WORK / "sealed.json"
    require(digest(seal) == baseline["sealed"], "CORAA seal")
    hashes = json.loads(seal.read_text())["hashes"]
    require(digest(coraa.CSV) == baseline["receipt"]["metadata"], "Metadata")
    refs = coraa.index(labels=True)
    stats = {}
    for model in coraa.MODELS:
        for mode in coraa.MODES:
            key = model + "." + mode
            counts = Counter()
            for clip, ref in refs.items():
                path = coraa.WORK / f"{model}-{clip}.json"
                require(digest(path) == hashes[path.name], "Clip")
                record = json.loads(path.read_text())
                row = record["rows"][mode]
                parts = segments(row) if "segments" in row else []
                metric = wer.measure(ref, parts)
                rejected = speech_quality.rapid_repetition(parts)
                counts["attempts"] += 1
                counts["empty"] += not parts
                counts["all_edits"] += metric["edits"]
                counts["ref_flags"] += speech_quality.rapid_repetition(
                    [{"text": ref, "start": 0, "end": record["duration"]}]
                )
                if rejected:
                    counts["rejected"] += 1
                    counts["rejected_edits"] += metric["edits"]
                    counts["rejected_insertions"] += metric["insertions"]
                    counts["rejected_words"] += metric["words"]
                    counts["rejected_better_than_silence"] += (
                        metric["edits"] < metric["words"]
                    )
                if parts and not rejected:
                    counts["kept"] += 1
                    counts["kept_edits"] += metric["edits"]
                    counts["kept_words"] += metric["words"]
            before = baseline["methods"][key]["counts"]
            require(counts["all_edits"] == before["edits"], "WER drift")
            stats[key] = {
                **counts,
                "wer_empty_for_rejection": (
                    before["edits"]
                    - counts["rejected_edits"]
                    + counts["rejected_words"]
                )
                / before["words"],
                "wer_returned_only": counts["kept_edits"] / counts["kept_words"],
            }
    other = HERE / "results/m05-asr.json"
    folder = coraa.ROOT.parent / "M05/recognition"
    receipt = folder / "sealed.json"
    require(json.loads(other.read_text())["sealed"] == digest(receipt), "AMI seal")
    available = flags = 0
    files = json.loads(receipt.read_text())
    for name, sha in files.items():
        path = folder / name
        require(digest(path) == sha, "AMI file")
        parts = segments(json.loads(path.read_text()))
        available += bool(parts)
        flags += speech_quality.rapid_repetition(parts)
    return {
        "sources": {p.name: digest(p) for p in (source, other)},
        "adapter": digest(Path(__file__)),
        "guard": digest(Path(speech_quality.__file__)),
        "coraa": stats,
        "ami": {"clips": len(files), "nonempty": available, "flagged": flags},
        "scope": "Post hoc. No inference. Reference check uses full clip duration without word timings. AMI has no speech error labels here. Flags can include legitimate repetition. No automatic correction.",
    }


if __name__ == "__main__":
    print(json.dumps(evaluate(), indent=2, allow_nan=False))
