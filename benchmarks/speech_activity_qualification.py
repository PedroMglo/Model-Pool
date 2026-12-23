"""Measure speech activity and oracle-window speaker clustering on AMI."""

import argparse
import hashlib
import json
import wave
from io import BytesIO
from itertools import permutations
from pathlib import Path
from statistics import median
from time import perf_counter
from xml.etree import ElementTree
from zipfile import ZipFile

import numpy as np
from scipy.fft import dct
from sklearn.cluster import KMeans

from benchmarks.multimodal_pilot import observe
from model_pool_mcp.media import speech_activity

RATE = 16000
SPEAKERS = "ABCD"
STEP = 320
MINUTES = ((40, 100), (145, 205), (250, 310), (360, 420))
AMI_SHA256 = "3e2560b19bee6952c7c7ce041b0f1ea8a7ea9468044c4eea79d2a2c67e24ab0f"


def references(archive):
    result = []
    with ZipFile(archive) as annotations:
        for index, speaker in enumerate(SPEAKERS):
            raw = annotations.read(f"segments/ES2004a.{speaker}.segments.xml")
            root = ElementTree.fromstring(raw)
            for section in root.findall("segment"):
                if (
                    "transcriber_start" in section.attrib
                    and "transcriber_end" in section.attrib
                ):
                    result.append(
                        (
                            index,
                            float(section.attrib["transcriber_start"]),
                            float(section.attrib["transcriber_end"]),
                        )
                    )
    return result


def signals(wave_file, reference, first, last):
    with wave.open(str(wave_file), "rb") as stream:
        if (stream.getframerate(), stream.getnchannels(), stream.getsampwidth()) != (
            RATE,
            1,
            2,
        ):
            raise ValueError("Expected 16 kHz mono 16-bit AMI mix")
        stream.setpos(first * RATE)
        data = np.frombuffer(stream.readframes((last - first) * RATE), dtype="<i2")
        if len(data) != (last - first) * RATE:
            raise ValueError("Incomplete AMI interval")
    audio = data.astype(np.float32) / 32768
    points = first + (np.arange(len(audio) // STEP) + 0.5) * STEP / RATE
    annotations = np.zeros((len(points), len(SPEAKERS)), dtype=bool)
    for index, start, end in reference:
        annotations[:, index] |= (points >= start) & (points < end)
    return audio, annotations


def activity_metrics(gold, pred, elapsed):
    support = np.count_nonzero(gold)
    found = np.count_nonzero(pred)
    hit = int(np.count_nonzero(gold & pred))
    return {
        "reference_frames": int(support),
        "predicted_frames": int(found),
        "correct_frames": hit,
        "recall": hit / support if support else 0,
        "precision": hit / found if found else 0,
        "f1": 2 * hit / (support + found) if support + found else 0,
        "elapsed_ms": round(elapsed * 1000, 3),
    }


def measures(audio, labels):
    gold = np.any(labels, axis=1)
    started = perf_counter()
    energy = np.sqrt(np.square(audio.reshape(-1, STEP)).mean(axis=1))
    above = energy >= 0.01
    amplitude = activity_metrics(gold, above, perf_counter() - started)
    started = perf_counter()
    spans = speech_activity(audio)
    centers = (np.arange(len(gold)) + 0.5) * STEP / RATE
    active = np.zeros(len(gold), dtype=bool)
    for span in spans:
        active |= (centers >= span["start"]) & (centers < span["end"])
    return {
        "energy": amplitude,
        "silero": activity_metrics(gold, active, perf_counter() - started),
        "silero_intervals": len(spans),
        "overlap_fraction": float(np.mean(labels.sum(axis=1) > 1)),
    }


def cepstral(audio):
    windows = np.lib.stride_tricks.sliding_window_view(audio, 400)[::160]
    spectrum = np.abs(np.fft.rfft(windows * np.hanning(400), n=512, axis=-1)) ** 2
    bins = np.unique(np.rint(np.geomspace(2, 230, 29)).astype(int))
    log_bands = np.log(np.maximum(np.add.reduceat(spectrum, bins, axis=1), 1e-8))
    coefficients = dct(log_bands, type=2, axis=1, norm="ortho")[:, 1:13]
    return np.concatenate([coefficients.mean(axis=0), coefficients.std(axis=0)])


def oracle_windows(audio, labels):
    frames_per_window = RATE // STEP
    features, reference = [], []
    for left in range(0, len(labels), frames_per_window):
        interval = labels[left : left + frames_per_window]
        counts = interval.sum(axis=0)
        if max(counts) < 30 or sum(counts > 10) > 1:
            continue
        reference.append(int(counts.argmax()))
        segment = audio[left * STEP : (left + frames_per_window) * STEP]
        features.append(cepstral(segment))
    return features, reference


def score_clusters(features, labels):
    vectors = np.array(features)
    vectors = (vectors - vectors.mean(axis=0)) / np.maximum(vectors.std(axis=0), 1e-6)
    labels = np.array(labels)
    started = perf_counter()
    predictions = KMeans(
        n_clusters=len(SPEAKERS), n_init=10, random_state=0
    ).fit_predict(vectors)
    score = max(
        np.mean(labels == np.array(order)[predictions])
        for order in permutations(range(len(SPEAKERS)))
    )
    majority = float(np.max(np.bincount(labels)) / len(labels))
    return {
        "windows": len(labels),
        "speaker_count": len(set(labels)),
        "majority": majority,
        "permutation_accuracy": float(score),
        "elapsed_ms": round((perf_counter() - started) * 1000, 3),
    }


def evaluate(wave_file, annotation_file):
    with wave_file.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != AMI_SHA256:
            raise ValueError("AMI waveform revision mismatch")
    with annotation_file.open("rb") as stream:
        annotation_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    reference = references(annotation_file)
    all_features, all_labels, results = [], [], []
    for first, last in MINUTES:
        audio, labels = signals(wave_file, reference, first, last)
        results.append({"start": first, "end": last, **measures(audio, labels)})
        features, windows = oracle_windows(audio, labels)
        all_features.extend(features)
        all_labels.extend(windows)
    aggregate = {}
    for method in ("energy", "silero"):
        rows = [r[method] for r in results]
        ref, pred, correct = (
            sum(r[key] for r in rows)
            for key in ("reference_frames", "predicted_frames", "correct_frames")
        )
        aggregate[method] = {
            "recall": correct / ref,
            "precision": correct / pred,
            "f1": 2 * correct / (ref + pred),
            "p50_ms_per_minute": median(r["elapsed_ms"] for r in rows),
        }
    return {
        "schema_version": 1,
        "meeting": "ES2004a",
        "sample_rate": RATE,
        "audio_sha256": AMI_SHA256,
        "annotations_sha256": annotation_sha,
        "scope": "20ms speech activity and oracle one-second non-overlap speaker windows",
        "activity": aggregate,
        "intervals": results,
        "oracle_speaker_clustering": score_clusters(all_features, all_labels),
    }


def mcp_observation(wave_file):
    start, end = 145, 161
    output = BytesIO()
    with wave.open(str(wave_file), "rb") as source, wave.open(output, "wb") as target:
        source.setpos(start * RATE)
        target.setparams(source.getparams())
        target.writeframes(source.readframes((end - start) * RATE))
    result, receipt = observe(
        {
            "source_id": "ami-ES2004a",
            "modality": "audio",
            "timestamp_start": start,
            "timestamp_end": end,
        },
        "detect_speech_activity",
        "en",
        "wav",
        output.getvalue(),
    )
    intervals = [row["candidate"]["source"] for row in result["items"]]
    if not intervals or not all(
        start <= row["timestamp_start"] < row["timestamp_end"] <= end
        for row in intervals
    ):
        raise AssertionError("Expected bounded speech activity on AMI excerpt")
    return {**receipt, "source_interval": [start, end], "detected_intervals": intervals}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--audio", type=Path, required=True)
    parser.add_argument("--annotations", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--runtime", action="store_true")
    args = parser.parse_args()
    result = evaluate(args.audio, args.annotations)
    if args.runtime:
        result["runtime_observation"] = mcp_observation(args.audio)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
