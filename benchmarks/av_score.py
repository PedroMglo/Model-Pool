"""Audit transcript accuracy and time localization after both languages finish."""

import math
from collections import Counter
from pathlib import Path

import av_pair as trial
import av_refs
import ocw
from av_refs import read, verify_seal
from check import HERE, digest, require
from falar_score import measure, tokens
from horizon_trial import save
from ocw_score import cues, retrieve
from page_pair import trace

from model_pool_mcp.qualification import seal

REPORT = HERE / "results/av-pair.json"
BASELINE = "919a1cb481e76612a42f1df2ef6a5ad43cd422066e7016f958df79148c8b0fc4"


def validate_timing(segments, events, duration):
    require(
        all(
            0 <= s["start"] < s["end"] <= duration + 0.1 and s["text"].strip()
            for s in segments
        ),
        "Segment clock",
    )
    require(
        all(
            0 <= e["at"] <= duration + 0.1
            and e["speech_indices"]
            == [i for i, s in enumerate(segments) if s["start"] <= e["at"] < s["end"]]
            for e in events
        ),
        "Unlinked speech",
    )


def reference(captions, clip):
    start = clip["a"]["offset"]
    end = start + clip["duration"]
    return [(t - start, text) for t, text in captions if start <= t < end]


def clock(captions, clip, segments, events):
    # Local bins are separate for each clip. Preserve the audio and video packet offsets.
    n = math.ceil(clip["duration"] / 30)
    fields = {"speech": [""] * n, "ocr": [""] * n}
    queries = {}
    for t, text in captions:
        if len(tokens(text)) >= 4:
            queries.setdefault(int(t // 30), text)
    for s in segments:
        fields["speech"][int(s["start"] // 30)] += " " + s["text"]
    for e in events:
        t = e["at"] + clip["v"]["offset"] - clip["a"]["offset"]
        require(-0.001 <= t < clip["duration"] + 0.001, "Sample outside clip")
        fields["ocr"][int(max(t, 0) // 30)] += " " + e.get("ocr", "")
    return {"queries": len(queries), "hits": retrieve(queries, fields)}


def inspect(row, source, ref):
    corpus, _, arm, lang = row["key"]
    video = arm == "video"
    cap = "analyze_video" if video else "transcribe"
    stats = trace(row, lang, cap, [cap])
    out = row["out"]
    r = out.get("result") or {}
    speech = r.get("transcribed" if video else "segments", [])
    events = r.get("events", [])
    actual = r.get("speech_language" if video else "language")
    delivered = out["status"] in ("ok", "partial")
    require(
        row["input"] == source["sha256"] and not r.get("truncated"),
        "Identity or truncation",
    )
    if delivered:
        require(
            speech and out["evidence"][-1]["capability"] == cap, "Missing transcription"
        )
        e = out["evidence"][-1]
        require(
            e["location"]["intervals"] == [[s["start"], s["end"]] for s in speech],
            "Evidence intervals",
        )
        if video:
            require(
                events
                and r["sampling"]["mode"] == "uniform"
                and set(e["provenance"]["components"]) <= {"transcribe", "ocr"}
                and all("classified" not in v for v in events),
                "Video composition",
            )
        else:
            require(
                not events and e["provenance"]["model"] == "whisper-base",
                "Speech provider",
            )
        validate_timing(speech, events, source["duration"])
    else:
        require(not r, "Unexpected partial output")
    ref_text = " ".join(t for _, t in ref) if corpus == "lecture" else ref
    error = measure(ref_text, speech)
    return {
        **stats,
        "key": row["key"],
        "delivered": delivered,
        "error": (out.get("error") or {}).get("code"),
        "speech_language": actual,
        "segments": len(speech),
        "frames": len(events),
        "transcript": seal(speech),
        "timeline": seal([[s["start"], s["end"]] for s in speech]),
        "visible_segments": sum(
            s["text"].strip() in out.get("answer", "") for s in speech
        ),
        "errors": dict(error),
        "localization": clock(ref, source, speech, events)
        if corpus == "lecture"
        else None,
    }


def totals(rows):
    errors = Counter()
    for r in rows:
        errors.update(r["errors"])
    return {
        "requests": len(rows),
        "complete": sum(r["status"] == "ok" for r in rows),
        "language": sum(r["language"] for r in rows),
        "selected": sum(r["selected"] for r in rows),
        "speech_languages": dict(
            Counter(r["speech_language"] or "missing" for r in rows)
        ),
        "segments": sum(r["segments"] for r in rows),
        "visible": sum(r["visible_segments"] for r in rows),
        "frames": sum(r["frames"] for r in rows),
        "errors": dict(errors),
        "wer": errors["edits"] / errors["words"],
        "seconds": sum(r["wall"] for r in rows),
    }


def score(work, plan, report):
    lock = verify_seal(work, plan)
    spec = read(plan)
    require(spec == trial.pin(), "Plan")
    refs = read(av_refs.ROOT / "references.json")
    require(
        refs["plan"] == BASELINE
        and refs["adapter"] == digest(Path(av_refs.__file__))
        and set(refs["targets"]) == {s["id"] for s in spec["sample"]["falar"]},
        "Reference attachment",
    )
    path = ocw.BASE / "captions.vtt"
    require(digest(path) == read(ocw.MANIFEST)["reference"], "Caption drift")
    subtitles = list(cues(path.read_text()))
    groups = {
        arm: {lang: [] for lang in prompts} for arm, prompts in spec["prompts"].items()
    }
    for key, path, _, _ in trial.jobs(spec):
        name = "-".join(map(str, key)) + ".json"
        require(name in lock["files"], "Missing case")
        row = read(work / name)
        corpus, i, arm, lang = key
        source = spec["sample"][corpus][i]
        require(row["key"] == key and digest(path) == source["sha256"], "Order")
        ref = (
            reference(subtitles, source)
            if corpus == "lecture"
            else refs["targets"][source["id"]]
        )
        groups[arm][lang].append(inspect(row, source, ref))
    summary = {
        k: {lang: totals(rows) for lang, rows in g.items()} for k, g in groups.items()
    }
    save(
        report,
        {
            "lock": lock,
            "groups": groups,
            "summary": summary,
            "scorer": digest(Path(__file__)),
            "reader": refs["adapter"],
            "promotion": False,
        },
    )
    print(digest(report))


if __name__ == "__main__":
    score(trial.WORK, trial.PLAN, REPORT)
