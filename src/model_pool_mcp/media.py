"""Incremental visual sampling and time-aligned local evidence."""

import itertools
import subprocess
import tempfile
import time
from pathlib import Path

import numpy as np

from .contracts import PoolError
from .extended import _file

VIDEO = {"mp4", "mkv", "mov", "webm"}
MAX_EVENTS = 24


def speech(path, directory, language, threads, seconds, *, clip=False):
    import av
    from faster_whisper import WhisperModel

    # Decode into a bounded mono waveform. Use presentation timestamps for
    # gaps and delayed audio. Ignore container-supplied duration estimates.
    pcm = np.zeros(16000 * seconds, np.float32)
    used = 0
    with path.open("rb") as stream, av.open(stream, options={"protocol_whitelist": "pipe"}) as media:
        if not media.streams.audio:
            raise PoolError("invalid_input", "No audio stream")
        origin = (media.start_time or 0) / av.time_base
        resampler = av.AudioResampler(format="flt", layout="mono", rate=16000)
        for frame in itertools.chain(media.decode(audio=0), [None]):
            for sample in resampler.resample(frame):
                start = round((sample.time - origin) * 16000) if sample.time is not None else used
                end = start + sample.samples
                if end > len(pcm) and not clip:
                    raise PoolError("invalid_input", "Audio exceeds 300 seconds")
                if start >= len(pcm) and clip:
                    used = len(pcm)
                    break
                if end <= 0 or start >= len(pcm):
                    continue
                pcm[max(start, 0) : min(end, len(pcm))] = sample.to_ndarray().reshape(-1)[
                    max(-start, 0) : min(sample.samples, len(pcm) - start)
                ]
                used = max(used, min(len(pcm), end))
            if used == len(pcm) and clip:
                break
    if not used:
        raise PoolError("invalid_input", "No decodable samples")
    model = WhisperModel(
        str(directory), device="cpu", compute_type="int8", cpu_threads=threads, local_files_only=True
    )
    loaded = time.monotonic()
    segments, info = model.transcribe(
        pcm[:used], language=None if language == "multilingual" else language, vad_filter=False
    )
    return [{"start": s.start, "end": s.end, "text": s.text} for s in segments], info.language, loaded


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


def video(job, path):
    import av

    from .vision import Vision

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

    def fail(task, code):
        errors.append({"component": task, "code": code})
        models.pop(task, None)

    with path.open("rb") as source, av.open(source, options={"protocol_whitelist": "pipe"}) as media:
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
                models[task] = (
                    Vision(providers[task], threads, task, data["query"]) if task != "ocr" else None
                )
            except Exception as exc:
                fail(task, getattr(exc, "code", "load_failed"))
        previous = None
        last_probe = -1
        last_cut = -1
        decoded = 0
        truncated = False
        interval = max(2, min(seconds, meta["duration"] or seconds) / 12)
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
            thumb = frame.reformat(width=64, height=36, format="rgb24").to_ndarray().astype(np.float32)
            delta = float(np.abs(thumb - previous).mean() / 255) if previous is not None else 0
            previous = thumb
            cut = delta >= 0.20 and at - last_cut >= 0.7
            if cut:
                last_cut = at
                cuts.append(at)
            if events and not cut and at - events[-1]["at"] < interval:
                continue
            if len(events) >= MAX_EVENTS:
                continue
            image = frame.to_image()
            image.thumbnail((1280, 960))
            event = {"at": at, "observed": {"mean_rgb_change": delta}, "inferred_cut": cut}
            for task in list(models):
                try:
                    if task == "ocr":
                        event["ocr"] = recognize(image, providers[task], language)
                    elif task == "detect_objects":
                        event["classified"] = models[task](image)["objects"]
                    else:
                        event["cosine"] = models[task](image)["similarity"]
                except Exception as exc:
                    fail(task, getattr(exc, "code", "inference_failed"))
            events.append(event)
    if not events:
        raise PoolError("invalid_input", "No timestamped frames")
    models.clear()
    segments = []
    if has_audio:
        if "transcribe" not in providers:
            fail("transcribe", "provider_unavailable")
        else:
            try:
                segments, language, _ = speech(
                    path, providers["transcribe"], language, threads, seconds, clip=True
                )
            except Exception as exc:
                fail("transcribe", getattr(exc, "code", "transcription_failed"))
    for event in events:
        event["speech_indices"] = [i for i, s in enumerate(segments) if s["start"] <= event["at"] < s["end"]]
    return {
        "metadata": meta,
        "decoded": decoded,
        "truncated": truncated,
        "last_probe": last_probe,
        "cuts": cuts,
        "events": events,
        "transcribed": segments,
        "speech_language": language if segments else None,
        "ranking": sorted(
            [i for i, e in enumerate(events) if "cosine" in e], key=lambda i: -events[i]["cosine"]
        ),
        "errors": errors,
        "limitations": [
            "First 24 adaptive samples only. RGB differences can miss cuts or flag movement.",
            "OCR and ASR can be wrong. Speech indices link overlapping timestamps only.",
        ],
    }


def analyze(job):
    from PIL import Image, ImageOps

    from .vision import Vision

    task = job["capability"]
    with tempfile.TemporaryDirectory() as tmp:
        if task == "analyze_video":
            path = Path(job["local_file"]) if job.get("local_file") else _file(job["inputs"], tmp, VIDEO)
            return video(job, path)
        path = _file(job["inputs"], tmp, {"jpg", "jpeg", "png", "tiff"})
        with Image.open(path) as image:
            if image.width * image.height > 24000000:
                raise PoolError("invalid_input", "Image exceeds 24 MP")
            model = Vision(job["directory"], job["threads"], task, job["inputs"]["query"])
            job["loaded"] = time.monotonic()
            return model(ImageOps.exif_transpose(image))
