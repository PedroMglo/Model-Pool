"""External diagnostic on the frozen speech encoder and a consumer MCP index."""

import argparse
import asyncio
import json
import tempfile
import time
from collections import Counter
from pathlib import Path

from benchmarks import acoustic_windows as esc
from benchmarks.campaign_report import timing
from benchmarks.crossmodal_images import as_query, record, summarize
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.parallel_qa import checked_call
from benchmarks.resource_probe import measured
from benchmarks.speech_terms import REVISION

POOLING = ("mean", "std")
ARMS = (("texture",), ("mean",), ("std",), ("texture", "mean"), ("texture", "std"))


def encoding(kind):
    if kind not in POOLING:
        raise ValueError("Unknown frozen encoder projection")
    from importlib.metadata import version

    processing = f"mono16000_logmel80_encoder_{kind}_l2_5s"
    runtime = f"ct2-{version('ctranslate2')}:fw-{version('faster-whisper')}"
    return {
        "model": "whisper-base",
        "model_revision": REVISION,
        "embedding_processing": processing,
        "representation": {
            "representation_id": f"whisper-base@{REVISION}:{runtime}:cpu-int8:{processing}-v1",
            "dimension": 512,
            "revision": REVISION,
        },
    }


def pool(hidden):
    import numpy as np

    if hidden.shape != (250, 512) or not np.isfinite(hidden).all():
        raise ValueError("Expected five seconds of finite encoder activations")
    result = {}
    for name, value in (("mean", hidden.mean(axis=0)), ("std", hidden.std(axis=0))):
        magnitude = np.linalg.norm(value)
        if not np.isfinite(magnitude) or magnitude == 0:
            raise ValueError("Cannot normalize the supplied window")
        result[name] = (value / magnitude).tolist()
    return result


def derive(base, extra, bundle):
    import numpy as np
    from faster_whisper import WhisperModel

    from model_pool_mcp.catalog import candidate, installed, root
    from model_pool_mcp.media import audio_samples
    from model_pool_mcp.policy import verify_models

    verify_models(["whisper-base"])
    if installed(candidate("whisper-base"))["revision"] != REVISION:
        raise ValueError("Unexpected local speech model")
    start = time.perf_counter()
    model = WhisperModel(
        str(root() / "models/whisper-base/snapshot"),
        device="cpu",
        compute_type="int8",
        cpu_threads=2,
        local_files_only=True,
    )
    startup = round((time.perf_counter() - start) * 1000, 3)
    records = bundle["entries"][esc.TABLE] + [q["item"] for q in bundle["queries"]]
    keys = {
        (s["source_id"], s["revision"], s["timestamp_start"]): item
        for item in records
        for s in [item["candidate"]["source"]]
    }
    if len(keys) != 140:
        raise ValueError("Unexpected reference windows")
    annotations = {name: encoding(name) for name in POOLING}
    values = {}
    durations = []
    with tempfile.TemporaryDirectory(prefix="model-pool-esc10-") as directory:
        for fold, group in esc.select(base, extra):
            path = Path(directory) / "fold.wav"
            revision = esc.montage(path, group)
            pcm = audio_samples(path, 101, 16000)
            if pcm.shape != (101 * 16000,):
                raise ValueError("Incomplete audio")
            for shift in (0, 1) if fold > 3 else (0,):
                for i, row in enumerate(group):
                    start = 5 * i + shift
                    item = keys[f"esc10-fold-{fold}", revision, esc.ORIGIN + start]
                    key = item["candidate"]["id"]
                    if (
                        item["candidate"]["source"]["timestamp_end"]
                        != esc.ORIGIN + start + 5
                    ):
                        raise ValueError("Unexpected time code")
                    begin = time.perf_counter()
                    window = pcm[start * 16000 : (start + 5) * 16000]
                    if not np.any(window):
                        raise ValueError("Empty window")
                    mel = model.feature_extractor(window, padding=0)
                    if mel.shape != (80, 500):
                        raise ValueError("Expected a complete unpadded window")
                    hidden = np.asarray(model.encode(mel))
                    vectors = pool(hidden[0])
                    durations.append(round((time.perf_counter() - begin) * 1000, 3))
                    values[key] = {
                        "texture": item,
                        **{
                            name: {
                                "candidate": {**item["candidate"], **annotations[name]},
                                "vector": v,
                            }
                            for name, v in vectors.items()
                        },
                    }
                    if bundle["labels"][key] != row["label"]:
                        raise ValueError("Window label mismatch")
    if len(values) != 140:
        raise ValueError("Lost window")
    return values, {
        "startup_ms": startup,
        "windows": timing(durations),
        "projections": annotations,
    }


def collection(values, key, index, name):
    query = as_query(values[key][name])
    routes = [{"modality": query["modality"], "processing": query["processing"]}]
    return {
        "id": name,
        "items": [values[k][name] for k in index],
        "query": query,
        "vector_profile": {"queries": routes, "indexed": routes},
    }


async def evaluate(values, bundle):
    index = [e["candidate"]["id"] for e in bundle["entries"][esc.TABLE]]
    labels = bundle["labels"]
    rows = []
    async with registered_mcp_session() as session:
        for i, (query, prior) in enumerate(
            zip(bundle["queries"], bundle["reference"], strict=True)
        ):
            key = query["item"]["candidate"]["id"]
            group = "aligned" if query["shift_ms"] == 0 else "shift_1s"
            gold = [k for k in index if labels[k] == labels[key]]
            if (
                len(gold) != 6
                or prior["arm"] != group
                or prior["case"] != query["case"]
            ):
                raise ValueError("Invalid reference order")
            n = i % len(ARMS)
            for pair in ARMS[n:] + ARMS[:n]:
                req = {
                    "collections": [
                        collection(values, key, index, name) for name in pair
                    ],
                    "limit": 3,
                    "fusion": "independent_rankings" if len(pair) > 1 else "same_space",
                }
                ts = time.perf_counter()
                out = await checked_call(session, "knowledge_v1", req)
                elapsed = (time.perf_counter() - ts) * 1000
                returned = [h["candidate"]["id"] for h in out["hits"]]
                if (
                    len(returned) != 3
                    or pair == ("texture",)
                    and returned != prior["ranked"]
                ):
                    raise ValueError("Baseline replay mismatch")
                if len(pair) > 1 and out["method"] != "rrf":
                    raise ValueError("Expected rank fusion")
                item = record("+".join(pair), group, key, gold, 3, out["hits"], elapsed)
                rows.append(
                    {
                        **item,
                        "gained": int(item["hit_one"] and not prior["hit_one"]),
                        "lost": int(prior["hit_one"] and not item["hit_one"]),
                    }
                )
            if (i + 1) % 20 == 0:
                print("Encoder comparisons", i + 1, flush=True)
    return rows


def summary(rows):
    if Counter((s["arm"], s["language"]) for s in rows) != {
        ("+".join(pair), group): 40
        for pair in ARMS
        for group in ("aligned", "shift_1s")
    }:
        raise ValueError("Incomplete acoustic pairs")
    groups = summarize(rows)
    for result in groups:
        result["window"] = result.pop("language")
        samples = [
            row
            for row in rows
            if row["arm"] == result["arm"] and row["language"] == result["window"]
        ]
        for field in ("hit_one", "gained", "lost"):
            result[field + "_count"] = sum(s[field] for s in samples)
    return groups


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", type=Path, required=True)
    parser.add_argument("--extra", type=Path, required=True)
    parser.add_argument("--texture-bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    reference = json.loads(args.texture_bundle.read_text())
    with measured(device=args.measure_device) as encoding_resources:
        values, receipts = derive(args.base, args.extra, reference)
    with measured(device=args.measure_device) as retrieval_resources:
        rows = asyncio.run(evaluate(values, reference))
    report = {
        "schema_version": 1,
        "probes": len(reference["queries"]),
        "index": len(reference["entries"][esc.TABLE]),
        "manifests": reference["manifest_sha256"],
        "calls": len(rows),
        "encoding": receipts,
        "encoding_resources": encoding_resources,
        "retrieval_resources": retrieval_resources,
        "summary": summary(rows),
    }
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
