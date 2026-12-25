"""Held-out cut and region OCR comparisons on two public clips."""

import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
from time import perf_counter

from model_pool_mcp.media import recognize

ASSETS = {
    "brazil-campaign": {
        "source": "https://commons.wikimedia.org/wiki/File:Government_Actions.webm",
        "sha256": "b010d3e9dae766902c7cf0d3389c6016257f60e205c1c0e4add9b7a987309060",
        "language": "en",
        "cuts": [
            2.4,
            3.2,
            4.2,
            4.9,
            5.9,
            6.9,
            8.2,
            9.3,
            10.2,
            11.65,
            12.7,
            14.1,
            15.2,
            16.4,
            16.9,
            18,
            19.5,
            20.5,
            21.2,
            21.9,
            22.9,
            23.9,
            25.15,
            26.4,
            27.4,
        ],
        "region": [0.08, 0.82, 0.92, 1],
        "phrases": [
            [1.30, "world needs"],
            [6.51, "number of opportunities"],
            [9.52, "trade agreement"],
            [10.80, "commercial agreements"],
            [13.50, "market economy"],
            [22.37, "economic freedom act"],
            [26.83, "open to the world"],
            [28.30, "meet brazil"],
        ],
    },
    "brazil-news": {
        "source": "https://commons.wikimedia.org/wiki/File:Minuto_Brasil_-_11-07-19.webm",
        "sha256": "dbff246389267246f44940dc18e22d220cfcd485c9f21ef1f9ad878ee8766501",
        "language": "pt",
        "cuts": [4.1, 58],
        "region": [0.3, 0.28, 0.7, 0.72],
        "phrases": [[2.5, "minuto brasil"], [60.9, "ebcnarede"]],
    },
}
TOLERANCE_SECONDS = 0.32


def probe(path, phrases, *, cadence=0.24):
    import av
    import numpy as np

    differences, anchors = [], []
    previous = None
    last = -1
    with av.open(path, options={"protocol_whitelist": "file"}) as media:
        origin = (media.start_time or 0) / av.time_base
        for frame in media.decode(video=0):
            at = round(frame.time - origin, 4)
            if at - last >= cadence:
                thumb = frame.reformat(width=64, height=36, format="rgb24")
                thumb = thumb.to_ndarray().astype(np.float32)
                if previous is not None:
                    differences.append(
                        (at, float(np.abs(thumb - previous).mean() / 255))
                    )
                previous = thumb
                last = at
            if len(anchors) < len(phrases) and at >= phrases[len(anchors)][0]:
                anchors.append((at, frame.to_image()))
    return differences, anchors


def cut_score(differences, gold, threshold, cooldown):
    detected = []
    previous = -1
    for at, difference in differences:
        if at - previous >= cooldown and difference >= threshold:
            detected.append(at)
            previous = at
    # Greedy chronological matching of events with a symmetric tolerance.
    # An event cannot count against more than one labeled boundary.
    remaining = list(gold)
    pairs = []
    for at in detected:
        remaining = [ref for ref in remaining if ref >= at - TOLERANCE_SECONDS]
        if remaining and remaining[0] <= at + TOLERANCE_SECONDS:
            pairs.append((remaining.pop(0), at))
    return {
        "threshold": threshold,
        "cooldown_seconds": cooldown,
        "detected": detected,
        "matches": pairs,
        "count_reference": len(gold),
        "matched": len(pairs),
        "unmatched_detections": len(detected) - len(pairs),
        "recall": len(pairs) / len(gold),
        "precision": len(pairs) / len(detected) if detected else 0,
    }


def ocr_score(anchors, config, tessdata):
    rows = []
    for (actual, image), (target, phrase) in zip(
        anchors, config["phrases"], strict=True
    ):
        width, height = image.size
        bounds = [
            round(value * (width if index % 2 == 0 else height))
            for index, value in enumerate(config["region"])
        ]
        crop = image.crop(bounds)
        row = {
            "reference_timestamp": target,
            "actual_timestamp": actual,
            "phrase": phrase,
        }
        for name, view in (("full", image), ("region", crop)):
            view.thumbnail((1280, 960))
            started = perf_counter()
            text = recognize(view, str(tessdata), config["language"])
            row[name] = {
                "match": phrase in " ".join(text.casefold().split()),
                "elapsed_ms": round((perf_counter() - started) * 1000, 3),
            }
        rows.append(row)
    summary = {
        name: {
            "matched": sum(r[name]["match"] for r in rows),
            "p50_ms": median(r[name]["elapsed_ms"] for r in rows),
        }
        for name in ("full", "region")
    }
    return {"summary": summary, "count": len(rows), "observations": rows}


def observe_campaign(folder):
    from benchmarks.multimodal_pilot import observe, run

    key = "brazil-campaign"
    clip = (folder / f"{key}.webm").read_bytes()
    query = "a white urban light rail tram"
    embedding = run("embed_visual_query", query=query)["result"]["vector"]
    cases = []
    for mode in ("standard", "sensitive"):
        options = {
            "video_cut_mode": mode,
            "video_seconds": 31,
            "video_embeddings": True,
            "video_sampling": "scene",
        }
        if mode == "sensitive":
            options["video_ocr_region"] = ASSETS[key]["region"]
        response, receipt = observe(
            {"source_id": key, "modality": "video", "locator": ASSETS[key]["source"]},
            "analyze_video",
            "en",
            "webm",
            clip,
            include_scene_evidence=True,
            **options,
        )
        if not response.get("items"):
            raise RuntimeError(receipt["errors"])
        frames = [
            row
            for row in response["items"]
            if "vector" in row
            and row["candidate"]["derivation"] == "direct_observation"
        ]
        frames.sort(
            key=lambda row: (
                -sum(a * b for a, b in zip(row["vector"], embedding, strict=True))
            )
        )
        timestamps = [
            row["candidate"]["source"]["timestamp_start"] for row in frames[:3]
        ]
        ocr = [
            row["candidate"]
            for row in response["items"]
            if row["candidate"]["derivation"] == "ocr"
        ]
        cases.append(
            {
                "mode": mode,
                **receipt,
                "sampled_frames": len(frames),
                "scene_intervals": sum(
                    row["candidate"]["quality"].get("interval_signal") is not None
                    for row in response["items"]
                ),
                "ocr_excerpts": len(ocr),
                "ocr_with_region": sum("region" in row["source"] for row in ocr),
                "visual_query": query,
                "top_3_timestamps": timestamps,
                "tram_in_top_3": any(21.9 <= at < 23 for at in timestamps),
                "coverage": response["coverage"],
            }
        )
    return cases


def verified_asset(folder, key, config):
    path = folder / f"{key}.webm"
    if path.stat().st_size > 26_000_000:
        raise ValueError(f"Oversize fixture: {key}")
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != config["sha256"]:
            raise ValueError(f"Unverified fixture: {key}")
    return path


def evaluate_cadence(folder):
    """Keep labelled cuts, cooldown and threshold fixed across frame budgets."""
    import av

    orders = ((0.24, 0.12, 0.48), (0.48, 0.12, 0.24))
    threshold, cooldown = 0.16, 0.7
    results = {}
    for key, config in ASSETS.items():
        path = verified_asset(folder, key, config)
        runs = {cadence: [] for cadence in orders[0]}
        for order in orders:
            for cadence in order:
                started = perf_counter()
                differences, _ = probe(path, (), cadence=cadence)
                elapsed = perf_counter() - started
                score = cut_score(differences, config["cuts"], threshold, cooldown)
                runs[cadence].append(
                    {
                        "comparisons": len(differences),
                        "decode_and_probe_ms": round(elapsed * 1000, 3),
                        **score,
                    }
                )
        results[key] = {"asset_sha256": config["sha256"], "arms": runs}
    return {
        "schema_version": 1,
        "tolerance_seconds": TOLERANCE_SECONDS,
        "scope": "Fixed prior cut annotations on two public clips",
        "pyav": av.__version__,
        "runs": results,
    }


def evaluate(folder, tessdata, *, runtime=False):
    results = {}
    for key, config in ASSETS.items():
        path = verified_asset(folder, key, config)
        differences, anchors = probe(path, config["phrases"])
        results[key] = {
            "asset": config,
            "probes": len(differences),
            "cuts": [
                cut_score(differences, config["cuts"], threshold, cooldown)
                for threshold, cooldown in ((0.20, 0.7), (0.16, 0.7), (0.16, 0.24))
            ],
            "ocr": ocr_score(anchors, config, tessdata),
        }
    result = {
        "schema_version": 1,
        "tolerance_seconds": TOLERANCE_SECONDS,
        "results": results,
    }
    if runtime:
        result["runtime_observations"] = observe_campaign(folder)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", required=True, type=Path)
    parser.add_argument("--tessdata", type=Path)
    parser.add_argument("--output", required=True, type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--cadence-only", action="store_true")
    mode.add_argument(
        "--runtime",
        action="store_true",
        help="Run both observation modes with installed models",
    )
    args = parser.parse_args()
    if args.cadence_only:
        result = evaluate_cadence(args.assets)
    else:
        if args.tessdata is None:
            parser.error("--tessdata is required for OCR")
        result = evaluate(args.assets, args.tessdata, runtime=args.runtime)
    args.output.write_text(json.dumps(result, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
