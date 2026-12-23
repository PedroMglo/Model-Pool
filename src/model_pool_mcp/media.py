"""Incremental visual sampling and time-aligned local evidence."""

import itertools
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np

from .decisions import AUDIO, VIDEO
from .errors import PoolError
from .extended import _file
from .speech_quality import has_speech, rapid_repetition

MAX_EVENTS = 24
CUT_THRESHOLDS = {"standard": 0.20, "sensitive": 0.16}


def _seek(media, origin, offset):
    """Seek from the closest preceding keyframe, then trim by actual PTS."""
    import av

    if offset > 1:
        try:
            media.seek(int((origin + offset - 1) * av.time_base), backward=True)
        except (OSError, ValueError, av.error.FFmpegError) as exc:
            raise PoolError("unsupported_format", "Could not seek to the selected interval") from exc


def window_bounds(data, default_seconds):
    window = data.get("media_window_ms")
    if window is None:
        return 0, default_seconds
    start, end = window
    if not 0 <= start < end <= start + 1000 * default_seconds:
        raise PoolError("input_limit", "Media interval exceeds the operation budget")
    return start / 1000, (end - start) / 1000


def audio_samples(path, seconds, rate, *, clip=False, offset=0):
    import av

    # Decode into a bounded mono waveform. Use presentation timestamps for
    # gaps and delayed audio. Ignore container-supplied duration estimates.
    pcm = np.zeros(int(rate * seconds + 1e-6), np.float32)
    used = 0
    with (
        path.open("rb") as stream,
        av.open(stream, options={"protocol_whitelist": "pipe"}) as media,
    ):
        if not media.streams.audio:
            raise PoolError("invalid_input", "No audio stream")
        origin = (media.start_time or 0) / av.time_base
        _seek(media, origin, offset)
        resampler = av.AudioResampler(format="flt", layout="mono", rate=rate)
        for frame in itertools.chain(media.decode(audio=0), [None]):
            for sample in resampler.resample(frame):
                if offset and sample.time is None:
                    raise PoolError("invalid_input", "Missing timestamps for audio interval")
                start = (
                    round((sample.time - origin - offset) * rate)
                    if sample.time is not None
                    else used
                )
                end = start + sample.samples
                if end > len(pcm) and not clip:
                    raise PoolError("invalid_input", f"Audio exceeds {seconds} seconds")
                if start >= len(pcm) and clip:
                    if not used:
                        raise PoolError("empty_result", "No audio in the selected interval")
                    return pcm[:used]
                if end <= 0 or start >= len(pcm):
                    continue
                pcm[max(start, 0) : min(end, len(pcm))] = sample.to_ndarray().reshape(
                    -1
                )[max(-start, 0) : min(sample.samples, len(pcm) - start)]
                used = max(used, min(len(pcm), end))
            if used == len(pcm) and clip:
                break
    if not used:
        raise PoolError("invalid_input", "No decodable samples")
    return pcm[:used]


def speech(
    path,
    directory,
    language,
    threads,
    seconds,
    *,
    clip=False,
    offset=0,
    compute_type="int8",
    provider=None,
    fixed=False,
    guard=False,
):
    from faster_whisper import WhisperModel

    rate = 16000
    pcm = audio_samples(path, seconds, rate, clip=clip, offset=offset)
    if compute_type not in ("int8", "float32"):
        raise PoolError("invalid_config", "Unsupported speech precision")
    model = WhisperModel(
        str(directory),
        device="cpu",
        compute_type=compute_type,
        cpu_threads=threads,
        local_files_only=True,
    )
    loaded = time.monotonic()
    regional = provider == "whisper-ep-x"
    decoding = {"temperature": 0.0} if fixed or regional else {}
    if regional:
        decoding["beam_size"] = 1
    segments, info = model.transcribe(
        pcm,
        language=None if language == "multilingual" else language,
        vad_filter=language == "pt",
        without_timestamps=regional,
        word_timestamps=regional,
        condition_on_previous_text=not regional,
        **decoding,
        vad_parameters={"min_silence_duration_ms": 500} if language == "pt" else None,
    )
    duration = len(pcm) / rate
    timed = []
    for segment in segments:
        if regional and segment.words:
            # EP-X was trained on normalized text. Group aligned words at
            # natural pauses instead of inventing punctuation or time codes.
            chunk = None
            for word in segment.words:
                start = max(0.0, word.start)
                end = min(duration, word.end)
                if start >= duration or end <= start:
                    continue
                if (
                    chunk is None
                    or start - chunk["end"] >= 0.65
                    or start - chunk["start"] >= 8
                ):
                    chunk = {"start": start, "end": end, "text": ""}
                    timed.append(chunk)
                chunk["end"] = max(chunk["end"], end)
                chunk["text"] += word.word
            continue
        start = max(0.0, segment.start)
        end = min(duration, segment.end)
        if start < end and segment.text.strip():
            timed.append({"start": start, "end": end, "text": segment.text})
    timed = [s for s in timed if s["text"].strip()]
    if timed and not has_speech(timed):
        raise PoolError("empty_result", "Transcript contains no letters or numbers")
    if guard and rapid_repetition(timed):
        raise PoolError("speech_repetition", "Rapid repetition in transcript")
    return timed, info.language, loaded


def speech_activity(pcm):
    from faster_whisper.vad import VadOptions, get_speech_timestamps

    rate = 16000
    spans = get_speech_timestamps(
        pcm,
        VadOptions(min_silence_duration_ms=300, speech_pad_ms=40),
        sampling_rate=rate,
    )
    return [
        {"start": span["start"] / rate, "end": span["end"] / rate} for span in spans
    ]


def recognize(image, directory, language, limit=2000):
    lang = {"pt": "por", "en": "eng", "multilingual": "por+eng"}[language]
    import io

    buf = io.BytesIO()
    image.save(buf, format="PNG")
    out = subprocess.run(
        ["tesseract", "stdin", "stdout", "--tessdata-dir", directory, "-l", lang],
        capture_output=True,
        input=buf.getvalue(),
        timeout=12,
        check=True,
    )
    return out.stdout.decode().strip()[:limit]


def sample_frame(events, at, cut, span, mode):
    """Keep cut detection independent of the frame budget."""
    if not events:
        return True
    previous = events[-1]["at"]
    if mode == "scene":
        return cut
    if mode == "uniform":
        width = span / MAX_EVENTS
        return int(max(0, at) / width) > int(max(0, previous) / width)
    return cut or at - previous >= max(2, span / 12)


def video(job, path):
    import av

    data = job["inputs"]
    offset, seconds = window_bounds(data, data["video_seconds"])
    providers = job["providers"]
    events = []
    errors = []
    cuts = []
    models = {}
    language = job["language"]
    threads = job["threads"]
    tasks = ["ocr", "detect_objects"]
    if data["query"] or data.get("video_embeddings"):
        tasks.append("embed_image")

    options = job.get("options", {})
    requested = options.get("tasks", [*tasks, "transcribe"])
    tasks = [task for task in requested if task != "transcribe"]
    used = job["used"] = []

    # Optional runtimes can raise provider-specific exception classes. Keep
    # successful independent components and expose only a bounded issue code.
    def fail(task, code):
        errors.append({"component": task, "code": code})
        models.pop(task, None)

    with (
        path.open("rb") as source,
        av.open(source, options={"protocol_whitelist": "pipe"}) as media,
    ):
        if not media.streams.video:
            raise PoolError("invalid_input", "No video stream")
        stream = media.streams.video[0]
        stream.thread_count = threads
        if (
            not (0 < stream.width <= 4096 and 0 < stream.height <= 4096)
            or stream.width * stream.height > 4096 * 2160
        ):
            raise PoolError("invalid_input", "Video resolution exceeds limit")
        has_audio = bool(media.streams.audio)
        meta = {
            "width": stream.width,
            "height": stream.height,
            "audio": has_audio,
            "codec": stream.codec_context.name,
            "duration": media.duration / av.time_base if media.duration else None,
        }
        origin = (media.start_time or 0) / av.time_base
        _seek(media, origin, offset)
        for task in tasks:
            if task not in providers:
                fail(task, "provider_unavailable")
                continue
            try:
                if task != "ocr":
                    from .vision import Vision
                models[task] = (
                    Vision(providers[task], threads, task, data["query"])
                    if task != "ocr"
                    else None
                )
                used.append(task)
            except Exception as exc:  # noqa: BLE001
                fail(task, getattr(exc, "code", "load_failed"))
        previous = None
        last_probe = -1
        last_cut = -1
        decoded = 0
        truncated = False
        span = min(seconds, meta["duration"] - offset if meta["duration"] else seconds)
        if not 0 < span <= seconds:
            span = seconds
        sampling = data.get("video_sampling", "adaptive")
        cut_mode = data.get("video_cut_mode", "standard")
        ocr_region = data.get("video_ocr_region")
        first_skipped = None
        last_selected = None
        first_frame = None
        last_frame_end = None
        probes = duplicates = preroll = 0
        reached_end = False
        for frame in media.decode(video=0):
            if frame.time is None:
                raise PoolError("invalid_input", "Missing video timestamps")
            at = round(frame.time - origin - offset, 4)
            if at >= seconds:
                reached_end = True
                truncated = data.get("media_window_ms") is None
                break
            if decoded >= 18000:
                truncated = True
                break
            if at < 0:
                preroll += 1
                if preroll > 1800:
                    raise PoolError("input_limit", "Video seek exceeds the preroll budget")
                continue
            decoded += 1
            if first_frame is None:
                first_frame = at
            frame_duration = float(
                (getattr(frame, "duration", 0) or 0) * frame.time_base
            )
            last_frame_end = min(seconds, round(at + max(0, frame_duration), 4))
            if at - last_probe < 0.24:
                continue
            last_probe = at
            probes += 1
            thumb = (
                frame.reformat(width=64, height=36, format="rgb24")
                .to_ndarray()
                .astype(np.float32)
            )
            delta = (
                float(np.abs(thumb - previous).mean() / 255)
                if previous is not None
                else 0
            )
            previous = thumb
            cut = delta >= CUT_THRESHOLDS[cut_mode] and at - last_cut >= 0.7
            if cut:
                last_cut = at
                cuts.append(at)
            if not sample_frame(events, at, cut, span, sampling):
                continue
            if (
                data.get("video_deduplicate")
                and not cut
                and last_selected is not None
                and np.array_equal(thumb, last_selected)
            ):
                duplicates += 1
                continue
            if len(events) >= MAX_EVENTS:
                if first_skipped is None:
                    first_skipped = at
                continue
            last_selected = thumb
            ocr_image = None
            if models or options.get("frames"):
                image = frame.to_image()
                if "ocr" in models and ocr_region is not None:
                    width, height = image.size
                    left, top, right, bottom = ocr_region
                    x0, x1 = round(left * width), round(right * width)
                    y0, y1 = round(top * height), round(bottom * height)
                    if x0 >= x1 or y0 >= y1:
                        fail("ocr", "invalid_input")
                    else:
                        ocr_image = image.crop((x0, y0, x1, y1))
                        ocr_image.thumbnail((1280, 960))
                image.thumbnail((1280, 960))
            event = {
                "at": at,
                "observed": {"mean_rgb_change": delta},
                "inferred_cut": cut,
            }
            if options.get("frames"):
                import base64
                import io

                buf = io.BytesIO()
                image.save(buf, format="JPEG", quality=75)
                event["jpeg_b64"] = base64.b64encode(buf.getvalue()).decode()
            for task in list(models):
                try:
                    if task == "ocr":
                        text = recognize(
                            ocr_image if ocr_image is not None else image,
                            providers[task],
                            data.get("ocr_language") or language,
                            limit=2001,
                        )
                        event["ocr"] = text[:2000]
                        if ocr_region is not None:
                            event["ocr_region"] = ocr_region
                        if len(text) > 2000:
                            event["ocr_truncated"] = True
                    elif task == "detect_objects":
                        event["classified"] = models[task](image)["objects"]
                    else:
                        encoded = models[task](image)
                        if encoded["similarity"] is not None:
                            event["cosine"] = encoded["similarity"]
                        if data.get("video_embeddings"):
                            event["vector"] = encoded["vector"]
                except Exception as exc:  # noqa: BLE001
                    fail(task, getattr(exc, "code", "inference_failed"))
            events.append(event)
    if not events:
        raise PoolError("invalid_input", "No timestamped frames")
    models.clear()
    segments = []
    if has_audio and "transcribe" in requested:
        if "transcribe" not in providers:
            fail("transcribe", "provider_unavailable")
        else:
            try:
                used.append("transcribe")
                segments, language, _ = speech(
                    path,
                    providers["transcribe"],
                    language,
                    threads,
                    seconds,
                    clip=True,
                    offset=offset,
                    provider=job.get("asr_provider"),
                    fixed=job.get("fixed_speech", False),
                    guard=job.get("speech_repetition_guard", False),
                )
            except Exception as exc:  # noqa: BLE001
                fail("transcribe", getattr(exc, "code", "transcription_failed"))
    if (
        "transcribe" in requested
        and (has_audio or not options.get("optional_audio"))
        and not any(s["text"].strip() for s in segments)
        and not any(err["component"] == "transcribe" for err in errors)
    ):
        fail("transcribe", "empty_result" if has_audio else "no_audio")
    for event in events:
        event["speech_indices"] = [
            i for i, s in enumerate(segments) if s["start"] <= event["at"] < s["end"]
        ]
    return {
        "metadata": meta,
        "decoded": decoded,
        "truncated": truncated,
        "last_probe": last_probe,
        "video_coverage": {"start": first_frame, "end": last_frame_end},
        **({"window_decoding": {
            "preroll_frames": preroll,
            "reached_window_end": reached_end,
            "frame_budget_exhausted": first_skipped is not None,
        }} if data.get("media_window_ms") else {}),
        "sampling": {
            "mode": sampling,
            "cut_mode": cut_mode,
            "span_seconds": span,
            "limit": MAX_EVENTS,
            "first_skipped_at_limit": first_skipped,
            "probes": probes,
            "deduplicated": duplicates,
        },
        "cuts": cuts,
        "events": events,
        "transcribed": segments,
        "speech_language": language if segments else None,
        "ranking": sorted(
            [i for i, e in enumerate(events) if "cosine" in e],
            key=lambda i: -events[i]["cosine"],
        ),
        "errors": errors,
        "limitations": [
            "At most 24 sampled frames. RGB differences can miss cuts or flag movement.",
            "OCR and ASR can be wrong. Speech indices link overlapping timestamps only.",
        ],
    }


def stream_info(stream):
    codec = stream.codec_context
    info = {"type": stream.type, "codec": codec.name}
    # Keep the original decoder label for existing structured consumers.
    canonical = getattr(getattr(codec, "codec", None), "canonical_name", None)
    if canonical and canonical != codec.name:
        info["canonical_codec"] = canonical
    if stream.type == "audio":
        info.update(
            sample_rate_hz=codec.sample_rate or None, channels=codec.channels or None
        )
    return info


def analyze(job):
    task = job["capability"]
    with tempfile.TemporaryDirectory() as tmp:
        if task == "detect_speech_activity":
            path = (
                Path(job["local_file"])
                if job.get("local_file")
                else _file(job["inputs"], tmp, AUDIO | VIDEO)
            )
            offset, seconds = window_bounds(job["inputs"], 300)
            pcm = audio_samples(path, seconds, 16000, clip=bool(job["inputs"].get("media_window_ms")), offset=offset)
            if not np.isfinite(pcm).all():
                raise PoolError("invalid_input", "Audio must contain finite samples")
            spans = speech_activity(pcm)
            return {
                "intervals": spans,
                "duration_seconds": len(pcm) / 16000,
                "limitations": [
                    "Detected voice activity can miss quiet or overlapping speech."
                ],
            }
        if task == "embed_acoustic":
            from .acoustics import LIMIT_SECONDS, projector

            path = (
                Path(job["local_file"])
                if job.get("local_file")
                else _file(job["inputs"], tmp, AUDIO | VIDEO)
            )
            width = job["inputs"].get("acoustic_segment_ms")
            offset, seconds = window_bounds(
                job["inputs"], LIMIT_SECONDS * (32 if width else 1)
            )
            rate, dimension, project = projector(job)
            samples = audio_samples(
                path, seconds, rate,
                clip=bool(job["inputs"].get("media_window_ms")), offset=offset,
            )
            if width:
                size = width * rate // 1000
                if len(samples) != round(seconds * rate) or len(samples) % size:
                    raise PoolError("coverage_conflict", "Not all requested audio windows were decoded")
                windows = []
                report_gaps = job["inputs"].get("acoustic_gap_policy") == "report"
                for index, window in enumerate(samples.reshape(-1, size)):
                    record = {"start_ms": index * width, "end_ms": (index + 1) * width}
                    try:
                        record["vector"] = project(window)
                    except PoolError as exc:
                        if exc.code != "empty_result" or not report_gaps:
                            raise
                        record["unavailable"] = "no_usable_signal"
                    windows.append(record)
                return {
                    "dimension": dimension,
                    "duration_seconds": len(samples) / rate,
                    "vector_windows": windows,
                }
            return {
                "dimension": dimension,
                "vector": project(samples),
                "duration_seconds": len(samples) / rate,
            }
        if task in ("media_info", "analyze_video"):
            allowed = VIDEO if task == "analyze_video" else VIDEO | AUDIO
            path = (
                Path(job["local_file"])
                if job.get("local_file")
                else _file(job["inputs"], tmp, allowed)
            )
            if task == "media_info":
                import av

                with (
                    path.open("rb") as source,
                    av.open(source, options={"protocol_whitelist": "pipe"}) as media,
                ):
                    duration = media.duration / av.time_base if media.duration else None
                    return {
                        "duration_seconds": duration,
                        "streams": [
                            stream_info(stream)
                            for stream in media.streams
                            if stream.type in ("video", "audio")
                        ],
                    }
            return video(job, path)
        from PIL import Image, ImageOps

        from .vision import Vision

        if task == "embed_visual_query":
            query = job["inputs"]["query"]
            if not query or not query.strip():
                raise PoolError("invalid_input", "CLIP query requires text")
            model = Vision(job["directory"], job["threads"], task, query)
            job["loaded"] = time.monotonic()
            return {
                "vector": model.query.tolist(),
                "dimension": len(model.query),
                "limitations": [
                    "Shared CLIP image/text space. English queries are the baseline."
                ],
            }

        path = _file(job["inputs"], tmp, {"jpg", "jpeg", "png", "tiff"})
        with Image.open(path) as image:
            if image.width * image.height > 24000000:
                raise PoolError("invalid_input", "Image exceeds 24 MP")
            model = Vision(
                job["directory"], job["threads"], task, job["inputs"]["query"]
            )
            job["loaded"] = time.monotonic()
            return model(ImageOps.exif_transpose(image))
