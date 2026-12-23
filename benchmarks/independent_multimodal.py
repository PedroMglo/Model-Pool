"""Measure standalone PT/EN media and read-only multimodal MCP retrieval."""

import argparse
import asyncio
import hashlib
import json
import os
import re
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
from io import BytesIO
from pathlib import Path
from threading import Barrier

from benchmarks.multimodal_derivatives import word_error
from benchmarks.multimodal_pilot import POLICY, observe, query_vector, run
from benchmarks.public_postgres_pilot import SCHEMA, metrics, setup
from model_pool_mcp.knowledge import encode_chunks
from model_pool_mcp.knowledge_contracts import (
    Candidate,
    EncodeChunksRequest,
    SearchFilter,
)

RELATIONS = {"independent_text": 384, "independent_visual": 512}
ASSETS = {
    "udhr-pt": (
        "udhr-pt.ogg",
        "5ae63cacc022e98c4f2564af646810983de280ba12f9442dacc054b04a35d0f6",
        "https://commons.wikimedia.org/wiki/File:Universal_Declaration_of_Human_Rights_-_por_-_as_-_Art1.ogg",
    ),
    "udhr-en": (
        "udhr-en.ogg",
        "df4405833160eba107abf37021cfa46391e8284b1b26cee990bfb1068a3dbe44",
        "https://commons.wikimedia.org/wiki/File:Universal_Declaration_of_Human_Rights_-_eng_-_ks_-_Article_1.ogg",
    ),
    "award-pt": (
        "award-pt.webm",
        "1ca4ff605c41a54a4f277f40a1fefe6f480b139beca5293062c8650b1031054d",
        "https://commons.wikimedia.org/wiki/File:Comercial_Pr%C3%AAmio_AMAERJ_Patr%C3%ADcia_Acioli_de_Direitos_Humanos.webm",
    ),
    "apollo-en": (
        "apollo-plaque.mpg",
        "44b579abe18f3c1d4e87e0c840ee52f4b069c51bd0450a259b0fb0d1789128bc",
        "https://www.nasa.gov/wp-content/uploads/static/history/alsj/a11/video11.html",
    ),
}
SPEECH_REFERENCES = {
    "udhr-pt": (
        "Todos os seres humanos nascem livres e iguais em dignidade e direitos. "
        "Dotados de razão e de consciência, devem agir uns para com os outros em espírito de fraternidade."
    ),
    "udhr-en": (
        "All human beings are born free and equal in dignity and rights. "
        "They are endowed with reason and conscience and should act towards one another in a spirit of brotherhood."
    ),
}
RECORDS = {
    "record-award": (
        "award-pt",
        (
            "O Prêmio AMAERJ Patrícia Acioli de Direitos Humanos recebe inscrições. "
            "O comercial apresenta as categorias de reportagens jornalísticas e trabalhos acadêmicos."
        ),
    ),
    "record-apollo": (
        "apollo-en",
        (
            "Apollo 11 astronauts unveil the plaque on the west strut of the lunar module. "
            "Armstrong reads the inscription about coming in peace for all mankind."
        ),
    ),
    "record-udhr": (
        "udhr-en",
        (
            "The first article of the Universal Declaration of Human Rights concerns "
            "equality in dignity and rights, reason, conscience and fraternity."
        ),
    ),
}
OCR_LABELS = [
    (9, 12, "reportagens jornalísticas"),
    (12, 14, "trabalhos acadêmicos"),
    (15.5, 20, "inscrições"),
    (24, 28, "amaerj"),
]
# Wide bounds accommodate dissolves and hand labels read at 2 fps.
CUT_WINDOWS = {
    "award-pt": [(16.0, 17.0), (22.5, 23.5), (24.5, 25.5)],
    "apollo-en": [],
}


def inspect_asset(folder, source_id):
    import subprocess

    name, checksum, link = ASSETS[source_id]
    path = folder / name
    if path.stat().st_size > 10_000_000:
        raise ValueError(f"Oversize benchmark asset: {name}")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError(f"Unexpected revision of {name}")
    if path.suffix == ".mpg":
        # The source MPEG is verified before conversion to an accepted format.
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "clip.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-nostdin",
                    "-v",
                    "error",
                    "-i",
                    path,
                    "-map",
                    "0:v:0",
                    "-map",
                    "0:a:0",
                    "-c:v",
                    "libx264",
                    "-preset",
                    "fast",
                    "-crf",
                    "20",
                    "-c:a",
                    "aac",
                    "-threads",
                    "2",
                    output,
                ],
                timeout=60,
                check=True,
            )
            data, name = output.read_bytes(), output.name
    return data, Path(name).suffix[1:], link


def cut_study(folder):
    import av
    import numpy as np

    observations = []
    for source_id, windows in CUT_WINDOWS.items():
        data, _, _ = inspect_asset(folder, source_id)
        probes = []
        with av.open(BytesIO(data), options={"protocol_whitelist": "pipe"}) as media:
            origin = (media.start_time or 0) / av.time_base
            last_probe = -1
            previous = None
            for frame in media.decode(video=0):
                at = round(frame.time - origin, 4)
                if at < 0 or at - last_probe < 0.24:
                    continue
                last_probe = at
                thumb = frame.reformat(width=64, height=36, format="rgb24")
                thumb = thumb.to_ndarray().astype(np.float32)
                if previous is not None:
                    probes.append((at, float(np.abs(thumb - previous).mean() / 255)))
                previous = thumb
        for threshold in (0.08, 0.16, 0.20):
            cuts = []
            last = -1
            for at, delta in probes:
                if at - last >= 0.7 and delta >= threshold:
                    cuts.append(at)
                    last = at
            correct = sum(
                any(first <= cut < end for cut in cuts) for first, end in windows
            )
            observations.append(
                {
                    "source_id": source_id,
                    "threshold": threshold,
                    "cuts": cuts,
                    "annotated_windows": windows,
                    "matched_windows": correct,
                    "extraneous_detections": len(cuts) - correct,
                }
            )
    return observations


def admission_study(folder):
    audio = [
        (source_id, inspect_asset(folder, source_id)) for source_id in SPEECH_REFERENCES
    ]

    def recognize(sample, gate=None):
        source_id, (data, kind, link) = sample
        if gate is not None:
            gate.wait(timeout=10)
        _, info = observe(
            {"source_id": source_id, "modality": "audio", "locator": link},
            "transcribe",
            source_id[-2:],
            kind,
            data,
        )
        return {
            "source_id": source_id,
            **{
                key: info[key]
                for key in ("status", "errors", "elapsed_ms", "peak_tree_rss_kib")
            },
        }

    alone = [recognize(sample) for sample in audio]
    with ThreadPoolExecutor(max_workers=2) as pool:
        paired = []
        for _ in range(3):
            start = Barrier(2)
            trials = [pool.submit(recognize, sample, start) for sample in audio]
            paired.append([trial.result() for trial in trials])
    return {"solo": alone, "pairs": paired, "policy": POLICY.model_dump()}


def comparison(artifact, source_id, mode, deduplicate, summary, duration):
    from unicodedata import normalize

    items = [row["candidate"] for row in artifact.get("items", [])]
    frames = [row for row in artifact.get("items", []) if "vector" in row]
    cuts = [
        item["source"]["timestamp_start"]
        for item in items
        if item.get("quality", {}).get("signal") == "mean_rgb_threshold"
    ]
    text = [
        (item["source"]["timestamp_start"], normalize("NFC", item["text"]).casefold())
        for item in items
        if item["derivation"] == "ocr"
    ]
    people = {
        item["source"]["timestamp_start"]
        for item in items
        if item["derivation"] == "detection" and item["text"] == "person"
    }
    speech_ids = {
        item["id"]: item["source"]
        for item in items
        if item["derivation"] == "transcript"
    }
    linked = [
        (item["source"]["timestamp_start"], speech_ids[key])
        for item in items
        if item["derivation"] == "direct_observation"
        for key in item.get("related_ids", [])
        if key in speech_ids
    ]
    report = {
        **summary,
        "source_id": source_id,
        "sampling": mode,
        "deduplicated": deduplicate,
        "encoded_frames": len(frames),
        "cuts": cuts,
        "coverage": artifact.get("coverage"),
        "wall_seconds_per_video_minute": round(
            summary["elapsed_ms"] * 0.06 / duration, 3
        ),
        "time_links": len(linked),
        "valid_time_links": sum(
            span["timestamp_start"] <= at < span["timestamp_end"] for at, span in linked
        ),
    }
    if source_id == "award-pt":
        report["ocr_labels"] = [
            {
                "label": phrase,
                "found": any(
                    first <= at < end and phrase in re.sub(r"\s+", " ", content)
                    for at, content in text
                ),
            }
            for first, end, phrase in OCR_LABELS
        ]
        labeled = [row["candidate"]["source"]["timestamp_start"] for row in frames]
        positive = [at for at in labeled if 0 <= at < 14 or 22 <= at < 24]
        negative = [at for at in labeled if 16 <= at < 20 or 26 <= at < 28]
        report["person_detection"] = {
            "positive_frames": len(positive),
            "negative_frames": len(negative),
            "true_positive": sum(at in people for at in positive),
            "false_positive": sum(at in people for at in negative),
        }
    elif source_id == "apollo-en":
        report["confirmed_static_camera"] = True
    return report, frames


def prepare(folder):
    text, visual, speech, video = [], [], [], []
    video_text = {}
    for source_id in ASSETS:
        lang = source_id.rsplit("-", 1)[1]
        data, kind, link = inspect_asset(folder, source_id)
        audio = source_id.startswith("udhr")
        source = {
            "source_id": source_id,
            "modality": "audio" if audio else "video",
            "locator": link,
            "revision": ASSETS[source_id][1],
        }
        if audio:
            out, info = observe(source, "transcribe", lang, kind, data)
            transcripts = [item["candidate"] for item in out.get("items", [])]
            predicted = " ".join(item["text"] for item in transcripts)
            speech.append(
                {
                    **info,
                    "source_id": source_id,
                    **word_error(SPEECH_REFERENCES[source_id], predicted),
                    "segments": len(transcripts),
                }
            )
            text.extend(transcripts)
            continue
        for mode, deduplicate in (
            ("uniform", False),
            ("scene", False),
            ("adaptive", False),
            ("adaptive", True),
        ):
            out, info = observe(
                source,
                "analyze_video",
                lang,
                kind,
                data,
                video_seconds=60,
                video_sampling=mode,
                video_embeddings=True,
                video_deduplicate=deduplicate,
            )
            if not out.get("items"):
                raise RuntimeError(
                    f"No media recovered from {source_id}: {info['errors']}"
                )
            duration = out["coverage"]["metadata"]["duration"]
            report, frames = comparison(
                out, source_id, mode, deduplicate, info, duration
            )
            video.append(report)
            if mode == "adaptive" and not deduplicate:
                visual.extend(frames)
                derivatives = [
                    item["candidate"]
                    for item in out["items"]
                    if item["candidate"]["derivation"] in ("ocr", "transcript")
                ]
                text.extend(derivatives)
                video_text[source_id] = " ".join(
                    dict.fromkeys(
                        item["text"]
                        for item in derivatives
                        if item["derivation"] == "transcript"
                    )
                ).strip()

    for identifier, (source_id, body) in RECORDS.items():
        text.append(
            {
                "id": identifier,
                "text": body,
                "derivation": "structured_record",
                "source": {
                    "source_id": identifier,
                    "modality": "structured",
                    "locator": ASSETS[source_id][2],
                },
            }
        )
    for item in text:
        if item["id"].startswith("record-"):
            item["quality"] = {"reference": "human_summary_of_public_source"}
    entries = []
    for pos in range(0, len(text), 64):
        result = encode_chunks(
            EncodeChunksRequest(chunks=text[pos : pos + 64], policy=POLICY)
        )
        if result["status"] != "ok":
            raise RuntimeError(result["errors"])
        entries.extend(result["items"])
    cases = []
    for key, query, record, source, times in (
        (
            "award",
            "Cartaz de inscrições para o prêmio AMAERJ de direitos humanos",
            "record-award",
            "award-pt",
            (15.5, 23),
        ),
        (
            "apollo",
            "Astronauts beside the Apollo 11 lunar module unveiling a plaque",
            "record-apollo",
            "apollo-en",
            (0, 49),
        ),
    ):
        time_filter = SearchFilter(time_window={"start": times[0], "end": times[1]})
        gold = [
            item["candidate"]["id"]
            for item in visual
            if item["candidate"]["source"]["source_id"] == source
            and time_filter.matches(Candidate.model_validate(item["candidate"]))
        ]
        if not gold:
            raise RuntimeError(f"No frame intersects the annotated window for {key}")
        derivative = video_text[source]
        if len(derivative) > 400:
            derivative = derivative[:400].rsplit(" ", 1)[0]
        cases.append(
            {
                "key": key,
                "query": query,
                "record": record,
                "source": source,
                "times": times,
                "gold_visual": gold,
                "text_vector": query_vector(
                    run("embed", texts=[query], embedding_role="query"), "text"
                ),
                "visual_vector": query_vector(
                    run("embed_visual_query", query=query), "text"
                ),
                "derivative_vector": query_vector(
                    run("embed", texts=[derivative], embedding_role="query"), "text"
                )
                if derivative
                else None,
            }
        )
    return {
        "assets": ASSETS,
        "video": video,
        "speech": speech,
        "cases": cases,
        "entries": {"independent_text": entries, "independent_visual": visual},
    }


def search_arms(case, batch):
    query = case["query"]
    scope = {"evaluation_batch": batch}
    text = {
        "strategy": "hybrid",
        "query": query,
        "vector": case["text_vector"],
        "filters": {"modality": "structured", "metadata": scope},
        "pool_size": 8,
    }
    video = {
        "strategy": "dense",
        "query": query,
        "vector": case["visual_vector"],
        "filters": {"modality": "video", "metadata": scope},
        "pool_size": 8,
    }
    return {
        "e5_hybrid": {"provider_id": "independent_text", "search": text},
        "clip_dense": {"provider_id": "independent_visual", "search": video},
        "mixed": {
            "fusion": "independent_rankings",
            "searches": [
                {"id": "records", "provider_id": "independent_text", "search": text},
                {"id": "video", "provider_id": "independent_visual", "search": video},
            ],
        },
    }


@asynccontextmanager
async def registered_mcp_session(
    reader_dsn=None, tables=None, *, profiles=None, queue_ms=None,
    lexical_query_mode="any_terms",
):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    with tempfile.TemporaryDirectory(prefix="model-pool-independent-") as directory:
        path = Path(directory) / "providers.json"
        config = []
        if bool(reader_dsn) != bool(tables):
            raise ValueError(
                "Both reader and evaluation tables are required for providers"
            )
        if isinstance(reader_dsn, dict) and (
            set(reader_dsn) != set(tables or {})
            or not all(isinstance(dsn, str) and dsn for dsn in reader_dsn.values())
        ):
            raise ValueError("Provide one explicit reader connection per relation")
        for name, rows in (tables or {}).items():
            rep = rows[0]["candidate"]["representation"]
            if any(row["candidate"]["representation"] != rep for row in rows):
                raise ValueError(
                    "Mixed representation in independent evaluation relation"
                )
            config.append(
                {
                    "id": name,
                    "dsn": reader_dsn[name] if isinstance(reader_dsn, dict) else reader_dsn,
                    "schema_name": SCHEMA,
                    "relation": name,
                    "representation": rep,
                    "projected_annotations": True,
                    "lexical_query_mode": lexical_query_mode,
                    "vector_profile": (profiles or {}).get(name),
                }
            )
        if config:
            path.write_text(json.dumps(config))
            path.chmod(0o600)
        overrides = {}
        if queue_ms is not None:
            if type(queue_ms) is not int or not 0 <= queue_ms <= 20000:
                raise ValueError("Invalid benchmark admission window")
            overrides = {
                "MODEL_POOL_WAIT_MS": "0",
                "MODEL_POOL_QUEUE_MS": str(queue_ms),
                "MODEL_POOL_QUEUE_PER_CONSUMER": "0",
            }
        params = StdioServerParameters(
            command=sys.executable,
            args=["-m", "model_pool_mcp.server"],
            env={
                **{
                    key: value
                    for key, value in os.environ.items()
                    if key
                    in {
                        "HOME",
                        "PATH",
                        "PYTHONPATH",
                        "XDG_RUNTIME_DIR",
                        "OMP_NUM_THREADS",
                        "OPENBLAS_NUM_THREADS",
                        "HF_HUB_OFFLINE",
                        "TRANSFORMERS_OFFLINE",
                    }
                    or (
                        key.startswith("MODEL_POOL_")
                        and not key.startswith(
                            ("MODEL_POOL_TEST_", "MODEL_POOL_EVAL_", "MODEL_POOL_PG_")
                        )
                    )
                },
                **({"MODEL_POOL_PG_CONFIG": str(path)} if config else {}),
                **overrides,
            },
        )
        async with (
            stdio_client(params) as (read, write),
            ClientSession(read, write) as mcp,
        ):
            await mcp.initialize()
            yield mcp


async def evaluate(reader_dsn, bundle, batch):
    samples, reviews = [], []
    async with registered_mcp_session(reader_dsn, bundle["entries"]) as mcp:
        for case in bundle["cases"]:
            for arm, route in search_arms(case, batch).items():
                request = {"query": case["query"], "limit": 3, **route}
                start = time.perf_counter()
                response = (
                    await mcp.call_tool("knowledge_v1", {"request": request})
                ).structuredContent
                elapsed = round((time.perf_counter() - start) * 1000, 3)
                if response["status"] != "ok":
                    raise RuntimeError(response)
                hits = [hit["candidate"]["id"] for hit in response["hits"]]
                gold = {case["record"], *case["gold_visual"]}
                samples.append(
                    {
                        **metrics(response, gold, case["key"], 3),
                        "arm": arm,
                        "elapsed_ms": elapsed,
                        "record_found": case["record"] in hits,
                        "frame_in_reference_interval": bool(
                            set(hits).intersection(case["gold_visual"])
                        ),
                    }
                )
            route = search_arms(case, batch)["mixed"]
            video = route["searches"][1]["search"]
            start, end = case["times"]
            video["filters"].update(
                source_id=case["source"], time_window={"start": start, "end": end}
            )
            route["searches"].append(
                {
                    "id": "video_text",
                    "provider_id": "independent_text",
                    "search": {
                        "strategy": "dense",
                        "query": case["query"],
                        "vector": case["text_vector"],
                        "pool_size": 2,
                        "filters": video["filters"],
                    },
                }
            )
            claim = {
                "award": "O prêmio AMAERJ recebe inscrições para trabalhos acadêmicos.",
                "apollo": "Apollo 11 astronauts unveiled a plaque on the lunar module.",
            }[case["key"]]
            before_review = time.perf_counter()
            response = (
                await mcp.call_tool(
                    "knowledge_v1",
                    {
                        "request": {
                            "query": case["query"],
                            "limit": 6,
                            "rerank": True,
                            "claims": [
                                {"id": "stated", "text": claim},
                                {
                                    "id": "unknown",
                                    "text": "The original recording was released in 2042.",
                                },
                            ],
                            "policy": POLICY.model_dump(),
                            **route,
                        }
                    },
                )
            ).structuredContent
            review_ms = round((time.perf_counter() - before_review) * 1000, 3)
            frames = [
                hit["candidate"]
                for hit in response["hits"]
                if hit["candidate"]["source"]["modality"] == "video"
                and hit["candidate"]["derivation"] == "direct_observation"
            ]
            if not frames or any(
                frame["id"] not in case["gold_visual"] for frame in frames
            ):
                raise AssertionError(
                    "MCP temporal filter returned an out-of-scope frame"
                )
            linked = None
            if case["derivative_vector"]:
                result = (
                    await mcp.call_tool(
                        "knowledge_v1",
                        {
                            "request": {
                                "provider_id": "independent_text",
                                "limit": 1,
                                "search": {
                                    "strategy": "dense",
                                    "vector": case["derivative_vector"],
                                    "filters": {
                                        "modality": "structured",
                                        "metadata": {"evaluation_batch": batch},
                                    },
                                },
                            }
                        },
                    )
                ).structuredContent
                linked = bool(
                    result["hits"]
                    and result["hits"][0]["candidate"]["id"] == case["record"]
                )
            reviews.append(
                {
                    "case": case["key"],
                    "video_derivative_to_record_at_1": linked,
                    "status": response["status"],
                    "elapsed_ms": review_ms,
                    "temporal_hits": len(frames),
                    "rerank": response["stages"].get("rerank"),
                    "nli": response["stages"].get("nli"),
                    "claims": [
                        {
                            "id": item["claim"]["id"],
                            "status": item["status"],
                            "checked_derivations": sorted(
                                {row["basis"] for row in item["checks"]}
                            ),
                        }
                        for item in response["claims"]
                    ],
                }
            )
    return samples, reviews


def live(admin_dsn, reader_dsn, database, bundle):
    import psycopg

    with psycopg.connect(reader_dsn, connect_timeout=3) as reader:
        selected, role = reader.execute(
            "SELECT current_database(), current_user"
        ).fetchone()
        if selected != database:
            raise ValueError("Reader selected another database")
    batch = hashlib.sha256(
        json.dumps(bundle["entries"], sort_keys=True).encode()
    ).hexdigest()[:20]
    for rows in bundle["entries"].values():
        for row in rows:
            row["candidate"]["metadata"]["evaluation_batch"] = batch
    with psycopg.connect(admin_dsn, connect_timeout=3) as admin:
        admin.execute("SET LOCAL lock_timeout = '2s'")
        admin.execute("SET LOCAL statement_timeout = '10s'")
        setup(admin, database, role, bundle["entries"], relations=RELATIONS)
    samples, reviews = asyncio.run(evaluate(reader_dsn, bundle, batch))
    return {
        **{key: bundle[key] for key in ("assets", "speech", "video")},
        "evaluation_batch": batch,
        "mcp_temporal_filter_cases": len(bundle["cases"]),
        "rows": {name: len(rows) for name, rows in bundle["entries"].items()},
        "samples": samples,
        "reviews": reviews,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--assets", required=True, type=Path)
    study = sub.add_parser("study")
    study.add_argument("--assets", required=True, type=Path)
    db = sub.add_parser("live")
    db.add_argument("--bundle", type=Path, required=True)
    db.add_argument("--admin-dsn-file", type=Path, required=True)
    db.add_argument("--reader-dsn-file", type=Path, required=True)
    db.add_argument("--expected-database", required=True)
    for subparser in (prep, study, db):
        subparser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    if args.action == "prepare":
        result = prepare(args.assets)
    elif args.action == "study":
        result = {
            "cut_study": cut_study(args.assets),
            "admission": admission_study(args.assets),
        }
    else:
        result = live(
            args.admin_dsn_file.read_text().strip(),
            args.reader_dsn_file.read_text().strip(),
            args.expected_database,
            json.loads(args.bundle.read_text()),
        )
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
