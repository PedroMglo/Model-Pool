"""Independent, group-held-out acoustic retrieval test with timing perturbations."""

import argparse
import asyncio
import hashlib
import json
import tempfile
import time
import wave
from collections import Counter
from pathlib import Path

from benchmarks import acoustic_encoder as enc
from benchmarks import acoustic_windows as esc
from benchmarks.campaign_report import timing
from benchmarks.crossmodal_images import record, summarize
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.parallel_qa import checked_call
from benchmarks.resource_probe import measured
from model_pool_mcp import acoustics as texture

MANIFEST = Path(__file__).with_name("esc10-independent-files.json")
ARMS = (("texture",), ("mean",), ("texture", "mean"))


def sources(folder):
    source_ids = {
        r["original_id"]
        for m in (esc.MANIFEST, esc.EXTRA)
        for r in json.loads(m.read_text())["files"]
    }
    tests = json.loads(MANIFEST.read_text())
    rows = tests["files"]
    counts = Counter((r["label"], r["group"]) for r in rows)
    if (
        len(rows) != 50
        or len({r["label"] for r in rows}) != 10
        or counts != {(r["label"], i): 1 for r in rows for i in range(1, 6)}
    ):
        raise ValueError("Unbalanced folds")
    for row in rows:
        path = folder / row["file"]
        if (
            row["original_id"] in source_ids
            or path.stat().st_size > 500000
            or hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]
        ):
            raise ValueError("Invalid source or overlap with the original pilot")
        source_ids.add(row["original_id"])
        yield row, path


def shift(path, dest):
    with wave.open(str(path), "rb") as src:
        rate = texture.RATE
        if (
            src.getframerate(),
            src.getnchannels(),
            src.getsampwidth(),
            src.getnframes(),
        ) != (rate, 1, 2, rate * 5):
            raise ValueError("Expected five seconds of mono PCM")
        src.setpos(rate)
        data = src.readframes(4 * rate)
    with wave.open(str(dest), "wb") as target:
        target.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        target.writeframes(data + bytes(2 * rate))
    return dest


def annotation():
    return {
        "model": "acoustic-texture",
        "model_revision": texture.REVISION,
        "embedding_processing": texture.PROCESSING,
        "representation": {
            "representation_id": texture.REPRESENTATION,
            "revision": texture.REVISION,
            "dimension": texture.DIMENSION,
        },
    }


def extract(model, pcm):
    import numpy as np

    if pcm.shape != (80000,) or not np.isfinite(pcm).all() or not np.any(pcm):
        raise ValueError("Invalid five-second interval")
    mel = model.feature_extractor(pcm, padding=0)
    if mel.shape != (80, 500):
        raise ValueError("Unexpected spectrogram")
    return enc.pool(np.asarray(model.encode(mel))[0])["mean"]


def derive(folder):
    import numpy as np
    from faster_whisper import WhisperModel

    from model_pool_mcp.catalog import candidate, installed, root
    from model_pool_mcp.media import audio_samples
    from model_pool_mcp.policy import verify_models

    verify_models(["whisper-base"])
    if installed(candidate("whisper-base"))["revision"] != enc.REVISION:
        raise ValueError("Unknown model revision")
    model = WhisperModel(
        str(root() / "models/whisper-base/snapshot"),
        device="cpu",
        compute_type="int8",
        cpu_threads=2,
        local_files_only=True,
    )
    for bad in (np.zeros(80000), np.ones(79999), np.full(80000, np.nan)):
        try:
            extract(model, bad)
        except ValueError:
            continue
        raise ValueError("Encoded an invalid input")
    meta = {"texture": annotation(), "mean": enc.encoding("mean")}
    elapsed = {name: [] for name in meta}
    values = {}
    labels = {}
    with tempfile.TemporaryDirectory(prefix="model-pool-esc-shift-") as directory:
        for index, (row, original) in enumerate(sources(folder)):
            for kind, path in (
                ("aligned", original),
                ("shift_1s", shift(original, Path(directory) / "s.wav")),
            ):
                key = f"sound-{index}-{kind}"
                labels[key] = [row["group"], row["label"]]
                c = {
                    "id": key,
                    "derivation": "direct_observation",
                    "source": {
                        "source_id": key,
                        "modality": "audio",
                        "timestamp_start": 0,
                        "timestamp_end": 5,
                        "revision": hashlib.sha256(path.read_bytes()).hexdigest(),
                        "provenance": {
                            "original_recording_sha256": row["sha256"],
                            "transform": kind,
                        },
                    },
                }
                values[key] = {}
                for name, proj in meta.items():
                    start = time.perf_counter()
                    if name == "texture":
                        x = texture.descriptors(audio_samples(path, 5, texture.RATE))[
                            "combined"
                        ].tolist()
                    else:
                        x = extract(model, audio_samples(path, 5, 16000))
                    elapsed[name].append((time.perf_counter() - start) * 1000)
                    values[key][name] = {"candidate": {**c, **proj}, "vector": x}
    return values, labels, {name: timing(ms) for name, ms in elapsed.items()}


async def evaluate(values, labels):
    rows = []
    async with registered_mcp_session() as session:
        for key, (group, label) in labels.items():
            items = [
                k
                for k, (g, _) in labels.items()
                if g != group and k.endswith("aligned")
            ]
            positives = [k for k in items if labels[k][1] == label]
            if len(items) != 40 or len(positives) != 4:
                raise ValueError("Unexpected retrieval scope")
            base = None
            for arm in ARMS:
                req = {
                    "collections": [
                        enc.collection(values, key, items, name) for name in arm
                    ],
                    "limit": 3,
                    "fusion": "independent_rankings" if len(arm) > 1 else "same_space",
                }
                ts = time.perf_counter()
                out = await checked_call(session, "knowledge_v1", req)
                elapsed = (time.perf_counter() - ts) * 1000
                if len(out["hits"]) != 3 or not all(
                    h["candidate"]["id"] in items for h in out["hits"]
                ):
                    raise ValueError("Untrusted retrieval scope")
                sample = record(
                    "+".join(arm),
                    key.split("-", 2)[-1],
                    key,
                    positives,
                    3,
                    out["hits"],
                    elapsed,
                )
                if base is None:
                    base = sample["hit_one"]
                rows.append(
                    {
                        **sample,
                        "gained": int(sample["hit_one"] and not base),
                        "lost": int(base and not sample["hit_one"]),
                        "group": group,
                    }
                )
    return rows


def summary(rows):
    if Counter((s["language"], s["arm"], s["group"]) for s in rows) != {
        (kind, "+".join(arm), i): 10
        for kind in ("aligned", "shift_1s")
        for arm in ARMS
        for i in range(1, 6)
    }:
        raise ValueError("Incomplete independent trial")
    out = summarize(rows)
    for sample in out:
        sample["window"] = sample.pop("language")
        group = [
            r
            for r in rows
            if r["language"] == sample["window"] and r["arm"] == sample["arm"]
        ]
        sample["by_group"] = [
            sum(r["hit_one"] for r in group if r["group"] == i) for i in range(1, 6)
        ]
        for field in ("hit_one", "gained", "lost"):
            sample[field + "_count"] = sum(r[field] for r in group)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        values, labels, elapsed = derive(args.folder)
    with measured(device=args.measure_device) as retrieval:
        samples = asyncio.run(evaluate(values, labels))
    report = {
        "schema_version": 1,
        "index": 40,
        "probes": len(values),
        "calls": len(samples),
        "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        "resources": resources,
        "retrieval_resources": retrieval,
        "encoding_with_decode": elapsed,
        "projection": enc.encoding("mean"),
        "summary": summary(samples),
    }
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
