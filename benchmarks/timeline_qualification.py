"""Source-clock checks and timed PT/EN retrieval on three pinned public clips.

A reference cue is a position, not a full scene annotation. The coarse
tolerance applies to all sampling arms. OCR text retrieval projects back to
the observed frame via the supplied related ID before late rank fusion.
"""

import argparse
import asyncio
import hashlib
import json
import math
import time
from pathlib import Path

from benchmarks.campaign_report import timing
from benchmarks.crossmodal_images import summarize
from benchmarks.independent_multimodal import ASSETS as ARCHIVE
from benchmarks.independent_multimodal import (
    CUT_WINDOWS,
    OCR_LABELS,
    registered_mcp_session,
)
from benchmarks.multimodal_pilot import POLICY, query_vector
from benchmarks.paired_documents import normalized
from benchmarks.parallel_qa import batch_queries, checked_call, groups, scoring
from benchmarks.resource_probe import measured
from benchmarks.video_qualification import ASSETS, TOLERANCE_SECONDS
from model_pool_mcp.references import grant, revoke

ORIGIN = 10
DURATIONS = {"brazil-campaign": 30, "brazil-news": 62, "award-pt": 27}
TOLERANCE = 0.9
# Same question set across all arms. Paired languages describe the same cue.
PROMPTS = {
    "brazil-campaign": [
        ("o mundo precisa de conhecer o Brasil", "the world should know about Brazil"),
        ("muitas oportunidades", "a large number of opportunities"),
        ("acordo de comércio", "an agreement on international trade"),
        ("expansão de acordos comerciais", "expansion of commercial agreements"),
        ("regras da economia de mercado", "rules for a market economy"),
        ("lei da liberdade económica", "law on economic freedom"),
        ("um país aberto ao mundo", "a country open to the world"),
        ("conhecer o Brasil", "meet Brazil"),
    ],
    "brazil-news": [
        ("Minuto Brasil", "Brazil minute"),
        ("EBC na rede", "EBC online"),
    ],
    "award-pt": [
        ("reportagens jornalísticas", "news reports"),
        ("trabalhos académicos", "academic works"),
        ("inscrições", "applications"),
        ("AMAERJ", "AMAERJ"),
    ],
}


def references(key):
    if key == "award-pt":
        return OCR_LABELS, CUT_WINDOWS[key]
    return (
        [
            (t - TOLERANCE, t + TOLERANCE, phrase)
            for t, phrase in ASSETS[key]["phrases"]
        ],
        [(t - TOLERANCE_SECONDS, t + TOLERANCE_SECONDS) for t in ASSETS[key]["cuts"]],
    )


def source(folder, key):
    if key == "award-pt":
        name, checksum, link = ARCHIVE[key]
        path = folder / "independent-mm" / name
    else:
        checksum, link = ASSETS[key]["sha256"], ASSETS[key]["source"]
        path = folder / "qualification-pt-en" / (key + ".webm")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != checksum:
            raise ValueError("Unexpected video source revision")
    return path, {
        "source_id": key,
        "modality": "video",
        "revision": checksum,
        "locator": link,
        "timestamp_start": ORIGIN,
        "timestamp_end": ORIGIN + DURATIONS[key],
    }


def at(item):
    return round(item["source"]["timestamp_start"] - ORIGIN, 6)


def measure_cuts(cuts, windows):
    remaining = list(windows)
    matched = 0
    for t in sorted(cuts):
        target = next((x for x in remaining if x[0] <= t <= x[1]), None)
        if target is not None:
            matched += 1
            remaining.remove(target)
    return {
        "detected": len(cuts),
        "matched": matched,
        "reference": len(windows),
        "precision": matched / len(cuts) if cuts else None,
        "recall": matched / len(windows) if windows else None,
    }


def measure_ocr(frames, excerpts, windows):
    # Word-level substring matching is separate from edit distance on full captions.
    sampled = recognized = 0
    for start, end, phrase in windows:
        sampled += int(any(start <= at(frame) < end for frame in frames))
        recognized += int(
            any(
                start <= at(piece) < end
                and normalized(phrase) in normalized(piece["text"])
                for piece in excerpts
            )
        )
    return {"reference": len(windows), "sampled": sampled, "recognized": recognized}


async def observe(session, src, token, op, lower, upper, **inputs):
    begin = time.perf_counter()
    request = {
        "source": src,
        "analysis": {
            "capabilities": [op],
            "file_ref": token,
            "language": "en" if src["source_id"] == "brazil-campaign" else "pt",
            "policy": {
                **POLICY.model_dump(),
                "exclude": ["detect_objects", "transcribe"]
                if op == "analyze_video"
                else [],
            },
            "inputs": {"media_window_ms": [1000 * lower, 1000 * upper], **inputs},
        },
        "include_scene_evidence": op == "analyze_video",
    }
    out = await checked_call(session, "observe_media_v1", request)
    elapsed = round((time.perf_counter() - begin) * 1000, 3)
    if out["coverage"]["source_time_origin"] != ORIGIN + lower:
        raise ValueError("Unexpected source clock")
    for item in out["items"]:
        s = item["candidate"]["source"]
        if (
            s["revision"] != src["revision"]
            or not ORIGIN + lower <= s["timestamp_start"] < ORIGIN + upper
            or s.get("timestamp_end", 0) > ORIGIN + upper
        ):
            raise ValueError("Media evidence escapes the requested interval")
    return out, elapsed


async def aligned(session, frames, clips):
    # The independent reference uses one-second bins, never the MCP linker.
    counter = 0
    for batch in groups(frames, 7):
        indices = sorted({math.floor(at(frame)) for frame in batch})
        chosen = [clips[i] for i in indices if i in clips]
        control = chosen[0] if chosen else batch[0]
        wrong = {
            **control,
            "id": "different-revision",
            "source": {**control["source"], "revision": "other"},
        }
        rows = batch + chosen + [wrong]
        out = await checked_call(
            session,
            "knowledge_v1",
            {
                "rankings": [
                    {
                        "id": "evidence",
                        "channel": "provided",
                        "hits": [{"candidate": c} for c in rows],
                    }
                ],
                "temporal_alignment": True,
                "limit": len(rows),
            },
        )
        pairs = {
            tuple(link["candidate_ids"])
            for link in out["stages"]["temporal_alignment"]["links"]
        }
        expected = {
            (f["id"], clips[math.floor(at(f))]["id"])
            for f in batch
            if math.floor(at(f)) in clips
        }
        if pairs != expected or out["abstained"] != (not expected):
            raise ValueError("Frame linked to an incorrect source interval")
        counter += len(pairs)
    return counter


async def questions(session, key):
    records = []
    for texts, window in zip(PROMPTS[key], references(key)[0], strict=True):
        for lang, text in zip(("pt", "en"), texts, strict=True):
            records.append(
                {
                    "language": lang,
                    "query": text,
                    "alternative": None,
                    "window": window[:2],
                }
            )
    start = time.perf_counter()
    await batch_queries(session, records)
    for row in records:
        out = await checked_call(
            session,
            "analyze",
            {
                "capabilities": ["embed_visual_query"],
                "language": row["language"],
                "inputs": {"query": row["query"]},
                "policy": POLICY.model_dump(),
            },
        )
        row["visual"] = query_vector(out, "text")
    return records, round((time.perf_counter() - start) * 1000, 3)


async def rank(session, items, query):
    if not items:
        return [], 0
    route = {
        "queries": [{"modality": query["modality"], "processing": query["processing"]}],
        "indexed": [
            {
                "modality": "video",
                "processing": items[0]["candidate"]["embedding_processing"],
            }
        ],
    }
    begin = time.perf_counter()
    out = await checked_call(
        session,
        "knowledge_v1",
        {
            "limit": 16,
            "collections": [
                {"id": "local", "items": items, "query": query, "vector_profile": route}
            ],
        },
    )
    return [h["candidate"] for h in out["hits"]], (time.perf_counter() - begin) * 1000


async def retrieve(session, frames, ocr, prompts):
    begin = time.perf_counter()
    index = {r["candidate"]["id"]: r["candidate"] for r in frames}
    texts = []
    for group in groups(ocr, 64):
        out = await checked_call(
            session, "embed_chunks_v1", {"chunks": group, "policy": POLICY.model_dump()}
        )
        texts.extend(out["items"])
    if len(texts) > 64:
        raise ValueError("Split the media source into shorter intervals")
    indexing = round((time.perf_counter() - begin) * 1000, 3)
    rows = []
    for record in prompts:
        visual, first = await rank(session, frames, record["visual"])
        extracted, second = await rank(session, texts, record["query_vector"])
        # Keep the best independent rank of an OCR fragment per original frame.
        ids = dict.fromkeys(c["related_ids"][0] for c in extracted)
        linked = [index[key] for key in ids]
        start = time.perf_counter()
        rankings = [
            {
                "id": name,
                "channel": "provided",
                "hits": [{"candidate": c} for c in candidates],
            }
            for name, candidates in (("ocr_projection", linked), ("visual", visual))
        ]
        result = await checked_call(
            session, "knowledge_v1", {"rankings": rankings, "limit": 3}
        )
        fused = [r["candidate"] for r in result["hits"]]
        third = first + second + (time.perf_counter() - start) * 1000
        lower, upper = record["window"]
        for name, candidates, elapsed in (
            ("clip", visual, first),
            ("ocr_e5", linked, second),
            ("rrf", fused, third),
        ):
            scored = [
                "event" if lower <= at(c) < upper else c["id"] for c in candidates
            ]
            rows.append(
                {
                    "arm": name,
                    "language": record["language"],
                    "elapsed_ms": round(elapsed, 3),
                    "returned": min(len(scored), 3),
                    "k": 3,
                    **scoring(scored, ["event"], 3),
                }
            )
    return summarize(rows), indexing


async def evaluate(folder, selected=None):
    results = {}
    async with registered_mcp_session() as session:
        for key, duration in DURATIONS.items():
            if selected and selected != key:
                continue
            path, src = source(folder, key)
            token = grant(path, ttl=1800)["file_ref"]
            try:
                clips = {}
                gaps = []
                clip_ms = 0
                for lower in range(0, duration, 32):
                    upper = min(duration, lower + 32)
                    audio, ms = await observe(
                        session,
                        src,
                        token,
                        "embed_acoustic",
                        lower,
                        upper,
                        acoustic_segment_ms=1000,
                        acoustic_gap_policy="report",
                    )
                    clip_ms += ms
                    for row in audio["items"]:
                        item = row["candidate"]
                        if at(item) in clips:
                            raise ValueError("Repeated acoustic segment")
                        clips[at(item)] = item
                    for gap in audio["coverage"]["gaps"]:
                        if (
                            gap["timestamp_end"] - gap["timestamp_start"] != 1
                            or gap["reason"] != "no_usable_signal"
                        ):
                            raise ValueError("Unexplained gap")
                        gaps.append(gap["timestamp_start"] - ORIGIN)
                if sorted([*clips, *gaps]) != list(range(duration)):
                    raise ValueError("Missing or repeated audio windows")
                prompts, prepare_ms = await questions(session, key)
                result = {
                    "sha256": src["revision"],
                    "seconds": duration,
                    "audio_segments": len(clips),
                    "unavailable_seconds": gaps,
                    "audio_ms": round(clip_ms, 3),
                    "prompts": len(prompts),
                    "prepare_queries_ms": prepare_ms,
                    "sampling": {},
                }
                for strategy in ("uniform", "scene", "adaptive", "adaptive_dedup"):
                    extra = (
                        {"video_ocr_region": ASSETS[key]["region"]}
                        if key == "brazil-campaign"
                        else {}
                    )
                    out, elapsed = await observe(
                        session,
                        src,
                        token,
                        "analyze_video",
                        0,
                        duration,
                        video_sampling=strategy.split("_")[0],
                        video_cut_mode="sensitive",
                        video_deduplicate=strategy == "adaptive_dedup",
                        video_embeddings=True,
                        **extra,
                    )
                    items = out["items"]
                    frames = [
                        r
                        for r in items
                        if r["candidate"]["derivation"] == "direct_observation"
                    ]
                    candidates = [r["candidate"] for r in frames]
                    ocr = [
                        r["candidate"]
                        for r in items
                        if r["candidate"]["derivation"] == "ocr"
                    ]
                    if not frames or any("vector" not in r for r in frames):
                        raise ValueError("Frame encoding unavailable")
                    cuts = [
                        at(r["candidate"])
                        for r in items
                        if r["candidate"]["source"]
                        .get("segment_id", "")
                        .startswith("cut-")
                    ]
                    cues, bounds = references(key)
                    count = await aligned(session, candidates, clips)
                    ranked, index_ms = await retrieve(session, frames, ocr, prompts)
                    receipt = out["coverage"]
                    summary = {
                        "frames": len(frames),
                        "matched_audio_windows": count,
                        "decoded": receipt["decoded"],
                        "probes": receipt["sampling"]["probes"],
                        "deduplicated": receipt["sampling"]["deduplicated"],
                        "budget_exhausted": receipt["window_decoding"][
                            "frame_budget_exhausted"
                        ],
                        "truncated": receipt["truncated"],
                        "ocr": measure_ocr(candidates, ocr, cues),
                        "cuts": measure_cuts(cuts, bounds),
                        "observe_ms": elapsed,
                        "index_ocr_ms": index_ms,
                        "seconds_per_minute": round(0.06 * elapsed / duration, 3),
                        "worker_tree_peak_kib": out["execution"]["peak_tree_rss_kib"],
                        "search": ranked,
                    }
                    result["sampling"][strategy] = summary
                    print(
                        key,
                        strategy,
                        len(frames),
                        count,
                        summary["ocr"]["recognized"],
                        flush=True,
                    )
                results[key] = result
            finally:
                revoke(token)
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--asset", choices=sorted(DURATIONS))
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        assets = asyncio.run(evaluate(args.folder, args.asset))
    observations = [
        arm for data in assets.values() for arm in data["sampling"].values()
    ]
    report = {
        "schema_version": 1,
        "cue_tolerance_s": TOLERANCE,
        "assets": assets,
        "resources": resources,
        "observe": timing([arm["observe_ms"] for arm in observations]),
        "frames": sum(arm["frames"] for arm in observations),
        "matches": sum(arm["matched_audio_windows"] for arm in observations),
    }
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
