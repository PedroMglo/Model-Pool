"""Validate media bounds and encoded representations before evidence projection."""

from itertools import pairwise
from math import isfinite

from .native import require
from .speech_quality import has_speech


def _unit_vector(vector, dimension):
    # Bound components before squaring, including very large JSON integers.
    return (
        isinstance(vector, list)
        and len(vector) == dimension
        and all(type(x) in (float, int) and -1.00001 <= x <= 1.00001 for x in vector)
        and abs(sum(x * x for x in vector) - 1) <= 1e-4
    )


def _validate_embedding(cap, result, data):
    # Check the representation promised by the current adapters independently
    # of the worker's own dimension field, before attaching its representation ID.
    dimension = {
        "embed": 384,
        "embed_code": 768,
        "embed_image": 512,
        "embed_visual_query": 512,
    }[cap]
    require(
        type(result["dimension"]) is int and result["dimension"] == dimension,
        "invalid_output",
    )
    if cap == "embed_visual_query":
        require(_unit_vector(result["vector"], dimension), "invalid_output")
        return
    if cap == "embed_image":
        score = result["similarity"]
        require(_unit_vector(result["vector"], dimension), "invalid_output")
        require(
            (type(score) in (float, int) and -1.00001 <= score <= 1.00001)
            if data.query
            else score is None,
            "invalid_output",
        )
        return
    vectors = result["vectors"]
    groups = data.embedding_batches if cap == "embed" else []
    if groups:
        sizes = result["batch_sizes"]
        require(
            isinstance(sizes, list)
            and all(type(n) is int for n in sizes)
            and sizes == list(map(len, groups)),
            "invalid_output",
        )
    else:
        require("batch_sizes" not in result, "invalid_output")
    require(
        result["role"] == data.embedding_role
        and result["role"] in ("passage", "query")
        and result["pooling"] == "masked_mean_l2"
        and isinstance(vectors, list)
        and len(vectors) == (sum(map(len, groups)) if groups else len(data.texts))
        and all(_unit_vector(v, dimension) for v in vectors),
        "invalid_output",
    )


def validate_media(cap, result, data):
    media_window = getattr(data, "media_window_ms", None)
    window_seconds = (
        (media_window[1] - media_window[0]) / 1000 if media_window else None
    )
    if window_seconds is not None:
        if cap in ("embed_acoustic", "detect_speech_activity"):
            require(0 < result["duration_seconds"] <= window_seconds, "invalid_output")
        if cap == "transcribe":
            require(
                all(
                    0 <= s["start"] < s["end"] <= window_seconds
                    for s in result["segments"]
                ),
                "invalid_output",
            )
    if cap == "media_info":
        streams = result["streams"]
        duration = result.get("duration_seconds")
        require(
            isinstance(streams, list)
            and all(
                isinstance(s, dict)
                and s.get("type") in ("audio", "video")
                and isinstance(s.get("codec"), str)
                and s["codec"].strip()
                and (
                    "canonical_codec" not in s
                    or (
                        isinstance(s["canonical_codec"], str)
                        and s["canonical_codec"].strip()
                    )
                )
                and all(
                    s.get(k) is None
                    or (s["type"] == "audio" and type(s[k]) is int and s[k] > 0)
                    for k in ("channels", "sample_rate_hz")
                )
                for s in streams
            )
            and (
                duration is None
                or (
                    type(duration) in (float, int)
                    and isfinite(duration)
                    and duration > 0
                )
            ),
            "invalid_output",
        )
    if cap == "detect_speech_activity":
        duration = result["duration_seconds"]
        require(
            type(duration) in (float, int) and 0 < duration <= 300, "invalid_output"
        )
        intervals = result["intervals"]
        require(
            isinstance(intervals, list) and len(intervals) <= 1024, "invalid_output"
        )
        previous = 0
        for span in intervals:
            require(
                previous <= span["start"] < span["end"] <= duration, "invalid_output"
            )
            previous = span["end"]
    if cap == "analyze_video":
        end = window_seconds or data.video_seconds
        sampling = result["sampling"]
        events = result["events"]
        speech = result["transcribed"]
        coverage = result.get("video_coverage")
        cuts = result.get("cuts", [])
        require(
            isinstance(cuts, list)
            and all(type(t) in (float, int) and 0 <= t < end for t in cuts)
            and all(a < b for a, b in pairwise(cuts)),
            "invalid_output",
        )
        if media_window is not None:
            window = result.get("window_decoding")
            skipped = sampling.get("first_skipped_at_limit")
            require(
                isinstance(coverage, dict)
                and isinstance(window, dict)
                and type(window.get("preroll_frames")) is int
                and 0 <= window["preroll_frames"] <= 1800
                and isinstance(window.get("reached_window_end"), bool)
                and window.get("frame_budget_exhausted") is (skipped is not None)
                and (
                    skipped is None
                    or (
                        len(events) == 24
                        and type(skipped) in (float, int)
                        and events[-1]["at"] < skipped < end
                    )
                ),
                "invalid_output",
            )
        require(not speech or has_speech(speech), "empty_result")
        require(
            sampling["mode"] == data.video_sampling
            and sampling.get("cut_mode", "standard") == data.video_cut_mode
            and 0 < sampling["span_seconds"] <= end
            and len(events) <= sampling["limit"] == 24
            and all(0 <= s["start"] < s["end"] <= end for s in speech),
            "invalid_output",
        )
        if coverage is not None:
            require(
                0 <= coverage["start"] <= coverage["end"] <= end
                and all(
                    coverage["start"] <= event["at"] <= coverage["end"]
                    for event in events
                )
                and all(coverage["start"] <= cut <= coverage["end"] for cut in cuts),
                "invalid_output",
            )
        previous = -1
        for event in events:
            at = event["at"]
            require(
                type(at) in (float, int)
                and previous < at < end
                and at >= 0
                and event["speech_indices"]
                == [i for i, s in enumerate(speech) if s["start"] <= at < s["end"]],
                "invalid_output",
            )
            if "vector" in event:
                require(
                    data.video_embeddings and _unit_vector(event["vector"], 512),
                    "invalid_output",
                )
            if "ocr" in event:
                require(
                    event.get("ocr_region")
                    == (
                        list(data.video_ocr_region)
                        if data.video_ocr_region is not None
                        else None
                    ),
                    "invalid_output",
                )
            previous = at
        if data.video_embeddings:
            failed = any(err["component"] == "embed_image" for err in result["errors"])
            require(
                failed or all("vector" in event for event in events), "invalid_output"
            )
    if "segments" in result:
        require(has_speech(result["segments"]), "empty_result")
        require(
            all(0 <= s["start"] <= s["end"] for s in result["segments"]),
            "invalid_output",
        )
    if cap in ("embed", "embed_code", "embed_image", "embed_visual_query"):
        _validate_embedding(cap, result, data)
    if cap == "image_signature":
        require(
            result.get("dimension") == 64
            and _unit_vector(result["vector"], 64)
            and all(abs(x) == 0.125 for x in result["vector"]),
            "invalid_output",
        )
    if cap == "embed_acoustic":
        from .acoustics import DIMENSION, ENCODER_DIMENSION, FRAME, LIMIT_SECONDS, RATE

        learned = getattr(data, "acoustic_representation", "texture") == "encoder_mean"
        dimension = ENCODER_DIMENSION if learned else DIMENSION
        require(
            type(result["dimension"]) is int and result["dimension"] == dimension,
            "invalid_output",
        )

        if width := getattr(data, "acoustic_segment_ms", None):
            windows = result["vector_windows"]
            require(
                isinstance(windows, list)
                and "vector" not in result
                and (not learned or width == LIMIT_SECONDS * 1000)
                and result["duration_seconds"] == window_seconds
                and 1 <= len(windows) <= 32
                and len(windows) * width == media_window[1] - media_window[0]
                and all(
                    type(item["start_ms"]) is type(item["end_ms"]) is int
                    and item["start_ms"] == i * width
                    and item["end_ms"] == (i + 1) * width
                    and (
                        set(item) == {"start_ms", "end_ms", "vector"}
                        and _unit_vector(item["vector"], dimension)
                        or getattr(data, "acoustic_gap_policy", "reject") == "report"
                        and set(item) == {"start_ms", "end_ms", "unavailable"}
                        and item["unavailable"] == "no_usable_signal"
                    )
                    for i, item in enumerate(windows)
                ),
                "invalid_output",
            )
            return
        require(
            "vector_windows" not in result
            and _unit_vector(result["vector"], dimension)
            and (not learned or result["duration_seconds"] == LIMIT_SECONDS)
            and FRAME / RATE <= result["duration_seconds"] <= LIMIT_SECONDS,
            "invalid_output",
        )
    if cap == "detect_objects":
        require(all(len(x["cxcywh"]) == 4 for x in result["objects"]), "invalid_output")
