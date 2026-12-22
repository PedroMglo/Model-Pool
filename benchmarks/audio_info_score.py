"""Independent counts for packaged PCM and single-stream Ogg Vorbis recordings."""

import sys
import wave
from collections import Counter

import audio_info as trial
from check import digest, require
from faquad_score import times
from horizon_trial import save
from squad_context import read


def vorbis(raw):
    # These inputs are single unchained Vorbis streams. Walk page boundaries,
    # never search for an OggS marker inside the compressed payload.
    i = pages = 0
    serial = channels = rate = samples = None
    while i < len(raw):
        header = raw[i : i + 27]
        require(len(header) == 27 and header[:5] == b"OggS\x00", "Page")
        count = header[26]
        table = raw[i + 27 : i + 27 + count]
        start = i + 27 + count
        end = start + sum(table)
        require(
            len(table) == count
            and end <= len(raw)
            and int.from_bytes(header[18:22], "little") == pages,
            "Page order",
        )
        if pages == 0:
            require(
                header[5] & 2
                and end >= start + 30
                and raw[start : start + 7] == b"\x01vorbis",
                "Identification",
            )
            serial = header[14:18]
            channels = raw[start + 11]
            rate = int.from_bytes(raw[start + 12 : start + 16], "little")
        require(
            serial == header[14:18] and bool(header[5] & 4) == (end == len(raw)),
            "Stream",
        )
        samples = int.from_bytes(header[6:14], "little", signed=True)
        i = end
        pages += 1
    require(pages >= 2 and channels and rate and samples > 0, "Header or final granule")
    return "vorbis", rate, channels, samples


def reference(path):
    if path.suffix == ".wav":
        with wave.open(str(path), "rb") as wav:
            require(
                wav.getsampwidth() == 2 and wav.getcomptype() == "NONE",
                "Expected PCM16",
            )
            rate, channels, samples = (
                wav.getframerate(),
                wav.getnchannels(),
                wav.getnframes(),
            )
            require(
                samples > 0 and len(wav.readframes(samples)) == samples * channels * 2,
                "PCM length",
            )
            codec = "pcm_s16le"
    else:
        codec, rate, channels, samples = vorbis(path.read_bytes())
    return {
        "streams": [
            {
                "type": "audio",
                "codec": codec,
                "sample_rate_hz": rate,
                "channels": channels,
            }
        ],
        "duration_seconds": samples / rate,
    }


def correct(answer, truth):
    return (
        answer.get("streams") == truth["streams"]
        and abs(answer["duration_seconds"] - truth["duration_seconds"]) <= 1e-6
    )


def measure(arm, items, inputs, truth):
    folder = trial.ROOT
    pin = read(folder / (arm + ".seal"))
    source = folder / (arm + ".json")
    require(
        pin["sha256"] == digest(source)
        and pin["events"] == digest(folder / (arm + ".events")),
        "Seal",
    )
    data = read(source)
    require(data["plan"] == digest(trial.PLAN) and data["arm"] == arm, "Arm")
    out = {}
    accurate = set()
    structured = 0
    for i, (p, row, expected) in enumerate(
        zip(items, data["rows"], truth, strict=True)
    ):
        name, key = inputs[p]
        if arm == "after":
            structured += correct(row["structured"], expected)
        for lang in trial.PROMPTS:
            values = out.setdefault(name, {}).setdefault(
                lang, {"status": Counter(), "samples": []}
            )
            a = row[lang]
            answer = a["answer"]
            error = answer.get("error")
            if not error:
                if not correct(answer, expected):
                    error = "incomplete_or_incorrect"
                else:
                    stream = expected["streams"][0]
                    channels = stream["channels"]
                    unit = (
                        ("canal" if channels == 1 else "canais")
                        if lang == "pt"
                        else ("channel" if channels == 1 else "channels")
                    )
                    display = a["display"]
                    if not all(
                        v in display
                        for v in (
                            stream["codec"],
                            f"{stream['sample_rate_hz']} Hz",
                            f"{channels} {unit}",
                        )
                    ):
                        error = "presentation"
            values["status"][error or "ok"] += 1
            if not error:
                accurate.add((lang, key))
            values["samples"].append(
                {"seconds": a["seconds"], "peak": a["peak"], "loads": 0}
            )
    totals = Counter()
    for group in out.values():
        for v in group.values():
            v["timings"] = times(v.pop("samples"))
            totals.update(v["status"])
    return {
        "engine": data["engine"],
        "predictions": pin["sha256"],
        "seconds": data["seconds"],
        "events": data["events"],
        "groups": out,
        "totals": totals,
        "distinct_language_hits": len(accurate),
        "structured_correct": structured if arm == "after" else None,
    }


def score():
    require(
        trial.plan() == read(trial.PLAN)
        and all((trial.ROOT / (k + ".seal")).is_file() for k in trial.VERSIONS),
        "Missing sealed runs",
    )
    items, inputs, _ = trial.inventory()
    truth = [reference(p) for p in items]
    return {
        "plan": digest(trial.PLAN),
        "arms": {k: measure(k, items, inputs, truth) for k in trial.VERSIONS},
        "formats": dict(Counter(p.suffix for p in items)),
        "rates": sorted({v["streams"][0]["sample_rate_hz"] for v in truth}),
        "channels": sorted({v["streams"][0]["channels"] for v in truth}),
        "promotion": False,
        "scope": "Local regression on public package sounds, scored per file and language. Linked copies and prior probes. Only the current build has full structured controls. No transcription.",
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["score"]:
        save(trial.REPORT, score())
    elif sys.argv[1:] == ["check"]:
        require(score() == read(trial.REPORT), "Report drift")
    else:
        raise SystemExit("Expected score or check")
