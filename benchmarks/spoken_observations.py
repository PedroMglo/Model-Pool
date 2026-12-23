"""Collect supervised, timestamped observations. Only aggregates can be published."""

import argparse
import asyncio
import json
import re
import time
from collections import Counter
from pathlib import Path

from benchmarks import paired_documents as agreement
from benchmarks import spoken_sample as sample
from benchmarks.campaign_report import timing
from benchmarks.complex_inputs import granted
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.resource_probe import measured

METHODS = ("known", "automatic", "encoder")
POLICY = {"max_seconds": 90, "max_threads": 2, "max_mib": 3400}
REVISION = "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66"


def source(row):
    return {
        "source_id": row["source"],
        "revision": row["source"],
        "parent_id": row["source"],
        "modality": "audio",
        "provenance": {"collection": "MInDS-14", "locale": row["language"]},
    }


def transcript(items):
    return " ".join(i["candidate"]["text"].strip() for i in items)


def clean(text):
    return " ".join(re.findall(r"[^\W_]+", agreement.normalized(text)))


def validate(result, row, method):
    if (result["method"], result["source"]) != (method, row["source"]):
        raise ValueError("Unexpected sample key")
    if result["error"]:
        if result["items"] or result["error"] not in {
            "empty_result",
            "no_signal",
            "silent_window",
        }:
            raise ValueError(f"Unexpected media failure {result['error']}")
        return
    if not result["items"]:
        raise ValueError("Missing observation")
    for item in result["items"]:
        c = item["candidate"]
        src = c["source"]
        if any(src.get(k) != v for k, v in source(row).items()) or not (
            0
            <= src["timestamp_start"]
            < src["timestamp_end"]
            <= row["duration"] + 0.001
        ):
            raise ValueError("Lost recording or time span")
        if c.get("model_revision") != REVISION or c.get("model") != "whisper-base":
            raise ValueError("Producer drift")
        if method == "encoder":
            if (
                len(result["items"]) != 1
                or c.get("text")
                or c["derivation"] != "direct_observation"
                or len(item["vector"]) != 512
                or src["timestamp_start"] != 0
                or src["timestamp_end"] != 5
            ):
                raise ValueError("Unexpected acoustic window")
        elif (
            c["derivation"] != "transcript" or not c["text"].strip() or "vector" in item
        ):
            raise ValueError("Expected speech transcript")


async def call(session, row, token, method):
    acoustic = method == "encoder"
    request = {
        "source": source(row),
        "analysis": {
            "capabilities": ["embed_acoustic" if acoustic else "transcribe"],
            "language": row["language"] if method == "known" else "multilingual",
            "file_ref": token,
            "policy": POLICY,
            "inputs": {
                "acoustic_representation": "encoder_mean",
                "media_window_ms": [0, 5000],
            }
            if acoustic
            else {},
        },
    }
    begin = time.perf_counter()
    reply = await session.call_tool("observe_media_v1", {"request": request})
    elapsed = round(1000 * (time.perf_counter() - begin), 3)
    out = reply.structuredContent
    if reply.isError or not out or token in json.dumps(out):
        raise ValueError("Unexpected protocol outcome")
    errors = [e["code"] for e in out.get("errors", [])]
    if (out["status"] == "ok") != (not errors) or len(errors) > 1:
        raise ValueError("Unexpected media status")
    result = {
        "source": row["source"],
        "method": method,
        "items": out.get("items", []),
        "error": errors[0] if errors else None,
        "elapsed_ms": elapsed,
    }
    validate(result, row, method)
    return result


def summarize(rows, observed):
    results = []
    for lang in ("pt", "en"):
        for method in METHODS:
            source_rows = [r for r in rows if r["language"] == lang]
            cases = [observed[r["source"]][method] for r in source_rows]
            t = timing([c["elapsed_ms"] for c in cases])
            seconds = sum(
                5 if method == "encoder" else r["duration"] for r in source_rows
            )
            data = {
                "language": lang,
                "method": method,
                "calls": len(cases),
                "latency": t,
                "audio_seconds": round(seconds, 3),
                "seconds_per_minute": round(t["total_ms"] * 0.06 / seconds, 5),
                "errors": dict(Counter(c["error"] for c in cases if c["error"])),
                "segments": sum(len(c["items"]) for c in cases),
            }
            if method != "encoder":
                counts = Counter()
                langs = 0
                for r, case in zip(source_rows, cases, strict=True):
                    text = transcript(case["items"])
                    counts.update(
                        agreement.agreement(clean(r["reference"]), clean(text))
                    )
                    languages = {
                        c["candidate"]["quality"].get("language") for c in case["items"]
                    }
                    langs += int(languages == {lang})
                data.update(language_match=langs, agreement=agreement.aggregate(counts))
            results.append(data)
    return results


def cached(folder, rows):
    data = {}
    for row in rows:
        digest = row["source"]
        stored = json.loads((folder / "observed" / (digest + ".json")).read_text())
        if set(stored) != set(METHODS):
            raise ValueError("Incomplete observation")
        for key, result in stored.items():
            validate(result, row, key)
        data[digest] = stored
    return data


async def run(folder, rows):
    output = folder / "observed"
    output.mkdir(mode=0o700, exist_ok=True)
    resumed = 0
    async with registered_mcp_session(queue_ms=10000) as session:
        for i, row in enumerate(rows):
            digest = row["source"]
            target = output / (digest + ".json")
            if target.exists():
                resumed += 1
                continue
            start = i % len(METHODS)
            data = {}
            with granted(folder / (digest + ".wav")) as token:
                for method in METHODS[start:] + METHODS[:start]:
                    data[method] = await call(session, row, token, method)
            pending = target.with_suffix(".pending")
            pending.write_text(json.dumps(data, allow_nan=False) + "\n")
            pending.replace(target)
            if i < 2 or (i + 1) % 10 == 0:
                print(
                    "Audio",
                    i + 1,
                    "errors",
                    sum(x["error"] is not None for x in data.values()),
                    flush=True,
                )
    return resumed


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    rows = sample.read(args.folder)
    with measured(device=args.measure_device) as resources:
        resumed = asyncio.run(run(args.folder, rows))
    data = cached(args.folder, rows)
    report = {
        "schema_version": 1,
        "sample": sample.SEAL,
        "revision": REVISION,
        "resources": resources,
        "resumed_recordings": resumed,
        "calls": len(data) * len(METHODS),
        "summary": summarize(rows, data),
    }
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
