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


def speech(
    path,
    directory,
    language,
    threads,
    seconds,
    *,
    clip=False,
    compute_type="int8",
    provider=None,
    fixed=False,
    guard=False,
):
    import av
    from faster_whisper import WhisperModel

    # Decode into a bounded mono waveform. Use presentation timestamps for
    # gaps and delayed audio. Ignore container-supplied duration estimates.
    pcm = np.zeros(16000 * seconds, np.float32)
    used = 0
    with (
        path.open("rb") as stream,
        av.open(stream, options={"protocol_whitelist": "pipe"}) as media,
    ):
        if not media.streams.audio:
            raise PoolError("invalid_input", "No audio stream")
        origin = (media.start_time or 0) / av.time_base
        resampler = av.AudioResampler(format="flt", layout="mono", rate=16000)
        for frame in itertools.chain(media.decode(audio=0), [None]):
            for sample in resampler.resample(frame):
                start = (
                    round((sample.time - origin) * 16000)
                    if sample.time is not None
                    else used
                )
                end = start + sample.samples
                if end > len(pcm) and not clip:
                    raise PoolError("invalid_input", "Audio exceeds 300 seconds")
                if start >= len(pcm) and clip:
                    used = len(pcm)
                    break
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
        pcm[:used],
        language=None if language == "multilingual" else language,
        vad_filter=language == "pt",
        without_timestamps=regional,
        word_timestamps=regional,
        condition_on_previous_text=not regional,
        **decoding,
        vad_parameters={"min_silence_duration_ms": 500} if language == "pt" else None,
    )
    duration = used / 16000
    timed = []
    for segment in segments:
        if regional and segment.words:
            # EP-X was trained on normalized text. Group aligned words at
            # natural pauses instead of inventing punctuation or time codes.
            chunk = None
            for word in segment.words:
                start = max(0.0, word.start)
                end = min(duration, word.end)
                if start >= duration or end < start:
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
    if mode == "uniform":
        width = span / MAX_EVENTS
        return int(max(0, at) / width) > int(max(0, previous) / width)
    return cut or at - previous >= max(2, span / 12)


def video(job, path):
    import av

    data = job["inputs"]
    seconds = data["video_seconds"]
    providers = job["providers"]
    events = []
    errors = []
    cuts = []
    models = {}
    language = job["language"]
    threads = job["threads"]
    tasks = ["ocr", "detect_objects"]
    if data["query"]:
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
        span = min(seconds, meta["duration"] or seconds)
        if not 0 < span <= seconds:
            span = seconds
        sampling = data.get("video_sampling", "adaptive")
        first_skipped = None
        for frame in media.decode(video=0):
            if frame.time is None:
                raise PoolError("invalid_input", "Missing video timestamps")
            at = round(frame.time - origin, 4)
            if at >= seconds or decoded >= 18000:
                truncated = True
                break
            decoded += 1
            if at - last_probe < 0.24:
                continue
            last_probe = at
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
            cut = delta >= 0.20 and at - last_cut >= 0.7
            if cut:
                last_cut = at
                cuts.append(at)
            if not sample_frame(events, at, cut, span, sampling):
                continue
            if len(events) >= MAX_EVENTS:
                if first_skipped is None:
                    first_skipped = at
                continue
            if models or options.get("frames"):
                image = frame.to_image()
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
                        event["ocr"] = recognize(
                            image, providers[task], data.get("ocr_language") or language
                        )
                    elif task == "detect_objects":
                        event["classified"] = models[task](image)["objects"]
                    else:
                        event["cosine"] = models[task](image)["similarity"]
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
        "sampling": {
            "mode": sampling,
            "span_seconds": span,
            "limit": MAX_EVENTS,
            "first_skipped_at_limit": first_skipped,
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

        path = _file(job["inputs"], tmp, {"jpg", "jpeg", "png", "tiff"})
        with Image.open(path) as image:
            if image.width * image.height > 24000000:
                raise PoolError("invalid_input", "Image exceeds 24 MP")
            model = Vision(
                job["directory"], job["threads"], task, job["inputs"]["query"]
            )
            job["loaded"] = time.monotonic()
            return model(ImageOps.exif_transpose(image))
