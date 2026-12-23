"""Measure simple acoustic similarity on independent ESC-10 source folds."""

import argparse
import asyncio
import base64
import hashlib
import io
import json
import random
import time
import wave
from pathlib import Path
from statistics import mean

import numpy as np

from benchmarks.ranking_metrics import rank_metrics
from model_pool_mcp.acoustics import (
    DIMENSION,
    PROCESSING,
    RATE,
    REPRESENTATION,
    REVISION,
    descriptors,
)

MANIFEST = Path(__file__).with_name("esc10-acoustic-files.json")
RELATION = "independent_acoustic"


def samples(folder, manifest, *, lowpass_hz=None):
    clips = {}
    timings = []
    for row in manifest["files"]:
        path = folder / row["file"]
        if path.stat().st_size > 500000:
            raise ValueError("Audio fixture exceeds its byte budget")
        data = path.read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("Audio fixture revision mismatch")
        with wave.open(io.BytesIO(data), "rb") as source:
            fmt = (
                source.getframerate(),
                source.getnchannels(),
                source.getsampwidth(),
                source.getnframes(),
            )
            if fmt != (RATE, 1, 2, 5 * RATE):
                raise ValueError("Expected five-second 44.1 kHz mono 16-bit PCM")
            pcm = np.frombuffer(source.readframes(source.getnframes()), dtype="<i2")
        pcm = pcm.astype(np.float32) / 32768
        if lowpass_hz is not None:
            spectrum = np.fft.rfft(pcm)
            spectrum[np.fft.rfftfreq(len(pcm), 1 / RATE) > lowpass_hz] = 0
            pcm = np.fft.irfft(spectrum, n=len(pcm))
        started = time.perf_counter()
        clips[row["file"]] = descriptors(pcm)
        timings.append((time.perf_counter() - started) * 1000)
    return clips, timings


def evaluate(manifest, vectors, k=3):
    files = manifest["files"]
    results = []
    for query in files:
        name = query["file"]
        index = [row for row in files if row["fold"] != query["fold"]]
        if query["original_id"] in {row["original_id"] for row in index}:
            raise ValueError("Query's source also appears in the index")
        gold = {row["file"]: 1 for row in index if row["label"] == query["label"]}
        for arm in ("uniform", "envelope", "spectral", "combined"):
            order = [row["file"] for row in index]
            if arm == "uniform":
                random.Random(name).shuffle(order)
            else:
                q = vectors[name][arm]
                order.sort(key=lambda key: (-float(q @ vectors[key][arm]), key))
            results.append(
                {
                    "arm": arm,
                    "query": name,
                    "fold": query["fold"],
                    "label": query["label"],
                    **rank_metrics(order, gold, k),
                }
            )
    metrics = {}
    for arm in ("uniform", "envelope", "spectral", "combined"):
        score = [row for row in results if row["arm"] == arm]
        metrics[arm] = {
            key: mean(row[key] for row in score)
            for key in ("recall", "precision", "mrr", "ndcg")
        }
    return metrics, results


async def lookup(folder, reader_dsn, tables, queries, batch):
    from benchmarks.independent_multimodal import registered_mcp_session

    gold_by_label = {}
    for row in tables[RELATION]:
        item = row["candidate"]
        gold_by_label.setdefault(item["metadata"]["topic"], {})[item["id"]] = 1
    results = []
    async with registered_mcp_session(reader_dsn, tables) as mcp:
        for sample in queries:
            data = (folder / sample["file"]).read_bytes()
            if hashlib.sha256(data).hexdigest() != sample["sha256"]:
                raise ValueError("Audio query fixture revision mismatch")
            started = time.perf_counter()
            response = (
                await mcp.call_tool(
                    "observe_media_v1",
                    {
                        "request": {
                            "source": {
                                "source_id": sample["file"],
                                "modality": "audio",
                            },
                            "analysis": {
                                "capabilities": ["embed_acoustic"],
                                "inputs": {
                                    "file_type": "wav",
                                    "file_b64": base64.b64encode(data).decode(),
                                },
                            },
                        }
                    },
                )
            ).structuredContent
            encoded = response["items"][0]
            vector = {
                "representation": encoded["candidate"]["representation"],
                "modality": "audio",
                "processing": encoded["candidate"]["embedding_processing"],
                "values": encoded["vector"],
            }
            request = {
                "provider_id": RELATION,
                "limit": 3,
                "search": {
                    "strategy": "dense",
                    "vector": vector,
                    "filters": {
                        "modality": "audio",
                        "time_window": {"start": 2, "end": 3},
                        "metadata": {"evaluation_batch": batch},
                    },
                },
                "claims": [
                    {"id": "sound-claim", "text": "The recording contains rain."}
                ],
            }
            result = (
                await mcp.call_tool("knowledge_v1", {"request": request})
            ).structuredContent
            if result["claims"][0]["status"] != "insufficient_evidence":
                raise AssertionError("Acoustic vectors alone cannot verify a claim")
            hits = [row["candidate"]["id"] for row in result["hits"]]
            results.append(
                {
                    "file": sample["file"],
                    "label": sample["label"],
                    **rank_metrics(hits, gold_by_label[sample["label"]], 3),
                    "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
                    "abstained": result["abstained"],
                }
            )
        vector["representation"] = {
            **vector["representation"],
            "revision": "incompatible",
        }
        rejected = (
            await mcp.call_tool("knowledge_v1", {"request": request})
        ).structuredContent
        if rejected["errors"][0]["code"] != "representation_mismatch":
            raise AssertionError("An incompatible acoustic query was accepted")
    return results


def live(folder, manifest, vectors, admin_dsn, reader_dsn, database):
    import psycopg

    from benchmarks.public_postgres_pilot import setup

    batch = hashlib.sha256(MANIFEST.read_bytes()).hexdigest()[:20]
    with psycopg.connect(reader_dsn, connect_timeout=3) as reader:
        selected, role = reader.execute(
            "SELECT current_database(), current_user"
        ).fetchone()
        if selected != database:
            raise ValueError("Reader selected another database")
    rep = {
        "representation_id": REPRESENTATION,
        "revision": REVISION,
        "dimension": DIMENSION,
    }
    entries, queries = [], []
    for row in manifest["files"]:
        name = row["file"]
        if row["fold"] == 5:
            queries.append(row)
            continue
        entries.append(
            {
                "candidate": {
                    "id": name,
                    "derivation": "direct_observation",
                    "representation": rep,
                    "embedding_processing": PROCESSING,
                    "source": {
                        "source_id": name,
                        "modality": "audio",
                        "timestamp_start": 0,
                        "timestamp_end": 5,
                        "revision": row["sha256"],
                    },
                    "metadata": {"topic": row["label"], "evaluation_batch": batch},
                },
                "vector": vectors[name]["combined"].tolist(),
            }
        )
    tables = {RELATION: entries}
    with psycopg.connect(admin_dsn, connect_timeout=3) as writer:
        writer.execute("SET LOCAL lock_timeout = '2s'")
        writer.execute("SET LOCAL statement_timeout = '10s'")
        setup(writer, database, role, tables, relations={RELATION: DIMENSION})
    results = asyncio.run(lookup(folder, reader_dsn, tables, queries, batch))
    return {
        "index_rows": len(entries),
        "query_fold": 5,
        "representation": rep,
        "mismatch_rejected": True,
        "metrics": {
            key: mean(row[key] for row in results)
            for key in ("recall", "precision", "mrr", "ndcg")
        },
        "cases": results,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--admin-dsn-file", type=Path)
    parser.add_argument("--reader-dsn-file", type=Path)
    parser.add_argument("--expected-database")
    args = parser.parse_args()
    scope = (args.admin_dsn_file, args.reader_dsn_file, args.expected_database)
    if any(scope) and not all(scope):
        parser.error(
            "Provide both DSN files and the expected database for a live evaluation"
        )
    manifest = json.loads(MANIFEST.read_text())
    vectors, elapsed = samples(args.assets, manifest)
    metrics, results = evaluate(manifest, vectors)
    limited, _ = samples(args.assets, manifest, lowpass_hz=3500)
    limited_metrics, _ = evaluate(manifest, limited)
    result = {
        "schema_version": 1,
        "revision": manifest["revision"],
        "queries": len(vectors),
        "k": 3,
        "metrics": metrics,
        "common_lowpass_hz": 3500,
        "common_lowpass_metrics": limited_metrics,
        "feature_wall_ms": {
            "p50": float(np.quantile(elapsed, 0.5)),
            "p95": float(np.quantile(elapsed, 0.95)),
        },
        "cases": results,
    }
    if all(scope):
        result["postgres_mcp"] = live(
            args.assets,
            manifest,
            vectors,
            args.admin_dsn_file.read_text().strip(),
            args.reader_dsn_file.read_text().strip(),
            args.expected_database,
        )
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
