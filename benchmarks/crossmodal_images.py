"""COCO probes for class search, object localisation and visual copy retrieval.

Source files stay in the operator's benchmark directory. Never attach a gold
label or an annotation box to an indexed photograph.
"""

import argparse
import hashlib
import io
import json
import math
import statistics
import subprocess
import time
from collections import defaultdict
from pathlib import Path
from zipfile import ZipFile

from benchmarks.multimodal_pilot import (
    ANIMALS,
    COCO_CHECKSUM,
    observe,
    query_vector,
    run,
)
from benchmarks.ranking_metrics import rank_metrics
from model_pool_mcp.knowledge import ProviderRegistry, compose
from model_pool_mcp.knowledge_contracts import KnowledgeRequest

PROMPTS = {
    "train": ("Uma fotografia de um comboio.", "A photo of a train."),
    "bus": ("Uma fotografia de um autocarro.", "A photo of a bus."),
    "cat": ("Uma fotografia de um gato.", "A photo of a cat."),
    "dog": ("Uma fotografia de um cão.", "A photo of a dog."),
    "pizza": ("Uma fotografia de uma pizza.", "A photo of a pizza."),
    "laptop": ("Uma fotografia de um computador portátil.", "A photo of a laptop."),
}
HELD_OUT = {
    "bowl": ("Uma fotografia de uma tigela.", "A photo of a bowl."),
    "bed": ("Uma fotografia de uma cama.", "A photo of a bed."),
    "elephant": ("Uma fotografia de um elefante.", "A photo of an elephant."),
    "car": ("Uma fotografia de um automóvel.", "A photo of a car."),
    "toilet": ("Uma fotografia de uma sanita.", "A photo of a toilet."),
    "chair": ("Uma fotografia de uma cadeira.", "A photo of a chair."),
}
TABLE = "coco_public_visual_v1"
IMAGE = {"modality": "image", "processing": "clip_center_crop_224"}
TEXT = {"modality": "text", "processing": "clip_text_tokenized"}
PROFILE = {"queries": [IMAGE, TEXT], "indexed": [IMAGE, TEXT]}
LANGUAGES = ("pt", "en")
PER_CLASS = 8


def assets(folder, *, held_out=False):
    vocabulary = HELD_OUT if held_out else PROMPTS
    excluded = set(ANIMALS) | (set(PROMPTS) if held_out else set())
    for name, digest in COCO_CHECKSUM.items():
        with (folder / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Unrecognised COCO archive {name}")
    with ZipFile(folder / "annotations_trainval2017.zip") as annotation:
        index = json.loads(annotation.read("annotations/instances_val2017.json"))
    names = {c["id"]: c["name"] for c in index["categories"]}
    annotations = defaultdict(list)
    for box in index["annotations"]:
        annotations[box["image_id"]].append(box)
    selected = defaultdict(list)
    for image in sorted(index["images"], key=lambda x: x["id"]):
        if image["license"] != 4:
            continue
        boxes = annotations[image["id"]]
        labels = {names[b["category_id"]] for b in boxes}
        targets = labels & vocabulary.keys()
        if len(targets) != 1 or labels & excluded:
            continue
        label = next(iter(targets))
        w, h = image["width"], image["height"]
        target = [b for b in boxes if names[b["category_id"]] == label]
        if (
            len(selected[label]) >= PER_CLASS
            or any(b["iscrowd"] for b in target)
            or max(b["area"] for b in target) < 0.05 * w * h
        ):
            continue
        xyxy = [
            [x / w, y / h, (x + a) / w, (y + b) / h]
            for x, y, a, b in (item["bbox"] for item in target)
        ]
        selected[label].append((image, xyxy))
    with ZipFile(folder / "val2017.zip") as archive:
        for label in vocabulary:
            if len(selected[label]) != PER_CLASS:
                raise ValueError(f"Insufficient licensed samples for {label}")
            for image, targets in selected[label]:
                raw = archive.read("val2017/" + image["file_name"])
                yield (
                    label,
                    {
                        "source_id": f"coco2017:{image['id']}",
                        "modality": "image",
                        "locator": image["coco_url"],
                        "revision": hashlib.sha256(raw).hexdigest(),
                        "provenance": {
                            "licence": "CC-BY-2.0",
                            "dataset": "COCO val2017",
                        },
                    },
                    raw,
                    targets,
                )


def transcode(raw):
    # Fixed, local JPEG transcode for an invariance test. Never read a URL.
    return subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-threads",
            "1",
            "-protocol_whitelist",
            "pipe",
            "-f",
            "mjpeg",
            "-i",
            "pipe:0",
            "-vf",
            "scale=iw/2:ih/2",
            "-frames:v",
            "1",
            "-threads",
            "1",
            "-q:v",
            "15",
            "-f",
            "mjpeg",
            "pipe:1",
        ],
        input=raw,
        capture_output=True,
        timeout=10,
        check=True,
    ).stdout


def differences(raw):
    from PIL import Image

    from model_pool_mcp.image_signature import differences as signs

    with Image.open(io.BytesIO(raw)) as im:
        return [int(value * 8) for value in signs(im)]


def measurement(kind, out):
    metrics = out["execution"]
    return {
        "operation": kind,
        "elapsed_ms": metrics["elapsed_ms"],
        "peak_rss_kib": metrics["peak_tree_rss_kib"],
    }


def prepare(folder, *, held_out=False):
    vocabulary = HELD_OUT if held_out else PROMPTS
    images, probes, prompts, truth, costs = [], [], [], {}, []
    for name, pair in vocabulary.items():
        for lang, text in zip(LANGUAGES, pair, strict=True):
            result = run("embed_visual_query", lang, query=text)
            costs.append(measurement("prompt", result))
            vector = query_vector(result, "text")
            prompts.append(
                {
                    "candidate": {
                        "id": f"{name}-{lang}",
                        "text": text,
                        "metadata": {"language": lang},
                        "source": {
                            "source_id": "public-prompts",
                            "modality": "text",
                            "revision": "1",
                        },
                        "derivation": "human_annotation",
                        "representation": vector["representation"],
                        "embedding_processing": vector["processing"],
                    },
                    "vector": vector["values"],
                }
            )
    for label, source, raw, boxes in assets(folder, held_out=held_out):
        original, _ = observe(source, "embed_image", "en", "jpg", raw)
        costs.append(measurement("photo", original))
        item = original["items"][0]
        images.append(item)
        key = item["candidate"]["id"]
        detected, _ = observe(source, "detect_objects", "en", "jpg", raw)
        predictions = []
        if detected["status"] == "ok":
            costs.append(measurement("detector", detected))
            for result in detected["items"]:
                c = result["candidate"]
                if c["text"] in vocabulary:
                    predictions.append(
                        {
                            "label": c["text"],
                            "score": float(c["quality"]["detector_score"]),
                            "box": c["source"].get("region", {}).get("xyxy"),
                        }
                    )
        elif [e["code"] for e in detected["errors"]] != ["empty_result"]:
            raise RuntimeError("Object detection unavailable")
        compressed = transcode(raw)
        alternative = {
            **source,
            "source_id": "probe:" + source["source_id"],
            "revision": hashlib.sha256(compressed).hexdigest(),
        }
        out, _ = observe(alternative, "embed_image", "en", "jpg", compressed)
        costs.append(measurement("copy", out))
        started = time.perf_counter()
        fingerprint = differences(raw)
        copy = differences(compressed)
        cheap_ms = round((time.perf_counter() - started) * 1000, 3)
        probes.append({"original": key, "item": out["items"][0], "difference": copy})
        truth[key] = {
            "label": label,
            "boxes": boxes,
            "predictions": predictions,
            "detector_empty": detected["status"] != "ok",
            "difference": fingerprint,
            "pair_ms": cheap_ms,
        }
    return {
        "entries": {TABLE: images + prompts},
        "held_out": held_out,
        "truth": truth,
        "probes": probes,
        "costs": costs,
        "source_sha256": COCO_CHECKSUM,
    }


def as_query(row):
    candidate = row["candidate"]
    return {
        "representation": candidate["representation"],
        "processing": candidate["embedding_processing"],
        "modality": candidate["source"]["modality"],
        "values": row["vector"],
    }


def detection_scores(truth, prompts, *, key=None, label=None, language=None):
    scores = {}
    for image_id, row in truth.items():
        if key and key != image_id:
            continue
        for found in row["predictions"]:
            if label and label != found["label"]:
                continue
            target = image_id if label else f"{found['label']}-{language}"
            scores[target] = max(scores.get(target, 0), found["score"])
    records = {item["candidate"]["id"]: item["candidate"] for item in prompts}
    return {
        "channel": "provided",
        "id": "detector",
        "hits": [
            {"candidate": records[target], "raw_score": scores[target]}
            for target in sorted(scores, key=lambda t: (-scores[t], t))
        ],
    }


def probes(bundle):
    truth = bundle["truth"]
    entries = bundle["entries"][TABLE]
    photos = [
        row for row in entries if row["candidate"]["source"]["modality"] == "image"
    ]
    for row in entries:
        c = row["candidate"]
        key = c["id"]
        if c["source"]["modality"] == "text":
            lang = c["metadata"]["language"]
            label = key.rsplit("-", 1)[0]
            positives = [k for k, t in truth.items() if t["label"] == label]
            yield (
                "text_to_image",
                lang,
                key,
                row,
                {"modality": "image"},
                positives,
                PER_CLASS,
                detection_scores(truth, entries, label=label),
            )
        else:
            for lang in LANGUAGES:
                positive = f"{truth[key]['label']}-{lang}"
                yield (
                    "image_to_prompt",
                    lang,
                    key,
                    row,
                    {"modality": "text", "metadata": {"language": lang}},
                    [positive],
                    3,
                    detection_scores(truth, entries, key=key, language=lang),
                )
    for probe in bundle["probes"]:
        key = probe["original"]
        yield (
            "image_to_copy",
            "none",
            key,
            probe["item"],
            {"modality": "image"},
            [key],
            3,
            None,
        )
    if {r["candidate"]["id"] for r in photos} != set(truth):
        raise ValueError("Missing or repeated source in the photo index")


def record(arm, lang, key, gold, k, ranked, ms):
    hits = [item["candidate"]["id"] for item in ranked]
    return {
        "arm": arm,
        "language": lang,
        "case": key,
        "k": k,
        "elapsed_ms": round(ms, 3),
        "returned": len(hits),
        "hit_one": bool(hits and hits[0] in gold),
        **rank_metrics(hits, dict.fromkeys(gold, 1), k),
    }


def summarize(rows):
    groups = defaultdict(list)
    for row in rows:
        groups[row["arm"], row["language"], row["k"]].append(row)
    summary = []
    for (arm, lang, k), samples in sorted(groups.items()):
        durations = sorted(row["elapsed_ms"] for row in samples)
        summary.append(
            {
                "arm": arm,
                "language": lang,
                "k": k,
                "n": len(samples),
                "answered": sum(r["returned"] > 0 for r in samples),
                **{
                    metric: round(statistics.mean(r[metric] for r in samples), 5)
                    for metric in ("hit_one", "precision", "recall", "mrr", "ndcg")
                },
                "p50_ms": round(statistics.median(durations), 3),
                "p95_ms": durations[math.ceil(0.95 * len(samples)) - 1],
            }
        )
    return summary


def local(bundle):
    rows = []
    for task, lang, key, query, filters, gold, k, detector in probes(bundle):
        collection = {
            "id": "shared",
            "query": as_query(query),
            "items": bundle["entries"][TABLE],
            "vector_profile": bundle.get("profile", PROFILE),
        }
        options = {"shared": {"collections": [collection]}}
        if detector:
            options["specialist"] = {"rankings": [detector]}
            options["fusion"] = {"collections": [collection], "rankings": [detector]}
        for name, inputs in options.items():
            start = time.perf_counter()
            result = compose(
                KnowledgeRequest(filters=filters, limit=k, **inputs), ProviderRegistry()
            )
            ms = (time.perf_counter() - start) * 1000
            rows.append(
                record(f"{task}_{name}", lang, key, gold, k, result["hits"], ms)
            )
    return rows


async def pg_search(session, bundle, *, sample=False):
    rows = []
    selected = set()
    for task, lang, key, query, filters, gold, k, _ in probes(bundle):
        if sample and (task, lang) in selected:
            continue
        selected.add((task, lang))
        filters.setdefault("metadata", {})["cohort"] = (
            "held" if bundle.get("held_out") else "initial"
        )
        request = {
            "provider_id": TABLE,
            "limit": k,
            "search": {
                "strategy": "dense",
                "vector": as_query(query),
                "filters": filters,
                "pool_size": k,
            },
        }
        start = time.perf_counter()
        response = await session.call_tool("knowledge_v1", {"request": request})
        ms = (time.perf_counter() - start) * 1000
        out = response.structuredContent
        if response.isError or not out or out["status"] != "ok":
            raise RuntimeError(f"Image provider failed for {task}")
        rows.append(record(f"{task}_pg", lang, key, gold, k, out["hits"], ms))
    return rows


def overlap(a, b):
    if not a:
        return 0
    ax, ay, ar, ab = a
    bx, by, br, bb = b
    common = max(0, min(ar, br) - max(ax, bx)) * max(0, min(ab, bb) - max(ay, by))
    return common / ((ar - ax) * (ab - ay) + (br - bx) * (bb - by) - common)


def boxes(truth):
    hits = predicted = expected = 0
    for target in truth.values():
        remaining = list(target["boxes"])
        expected += len(remaining)
        for obj in sorted(target["predictions"], key=lambda d: -d["score"]):
            predicted += 1
            if target["label"] != obj["label"] or not remaining:
                continue
            rect = max(remaining, key=lambda r: overlap(obj["box"], r))
            if overlap(obj["box"], rect) >= 0.5:
                hits += 1
                remaining.remove(rect)
    return {
        "localized": hits,
        "predicted": predicted,
        "expected": expected,
        "precision": hits / predicted if predicted else None,
        "recall": hits / expected if expected else None,
        "empty_images": sum(t["detector_empty"] for t in truth.values()),
    }


def duplicate_separation(bundle):
    from model_pool_mcp.knowledge_contracts import SearchFilter, VectorCollection
    from model_pool_mcp.knowledge_ranking import score_collection

    positives, negatives, delta_true, delta_false = [], [], [], []
    truth = bundle["truth"]
    for probe in bundle["probes"]:
        rank = score_collection(
            VectorCollection(
                id="copies",
                query=as_query(probe["item"]),
                items=bundle["entries"][TABLE],
                vector_profile=bundle.get("profile", PROFILE),
            ),
            SearchFilter(modality="image"),
        )
        for hit in rank.hits:
            key = hit.candidate.id
            same = key == probe["original"]
            (positives if same else negatives).append(hit.raw_score)
            distance = sum(
                a != b
                for a, b in zip(
                    probe["difference"], truth[key]["difference"], strict=True
                )
            )
            (delta_true if same else delta_false).append(distance)

    def rates(p, n, thresholds):
        return [
            {
                "threshold": cut,
                "positive": sum(x >= cut for x in p),
                "negative": sum(x >= cut for x in n),
            }
            for cut in thresholds
        ]

    return {
        "copies": len(positives),
        "other_pairs": len(negatives),
        "clip_minimum_positive": min(positives),
        "clip_maximum_negative": max(negatives),
        "clip_cosine": rates(positives, negatives, [0.75, 0.8, 0.85, 0.9, 0.95, 0.99]),
        "difference_maximum_hamming_copy": max(delta_true),
        "difference_minimum_hamming_other": min(delta_false),
        "difference_matching_bits": rates(
            [64 - x for x in delta_true],
            [64 - x for x in delta_false],
            [48, 52, 56, 60, 64],
        ),
        "difference_pair_p50_ms": statistics.median(
            v["pair_ms"] for v in truth.values()
        ),
    }


def report(bundle, rows):
    costs = defaultdict(list)
    for cost in bundle["costs"]:
        costs[cost["operation"]].append(cost)
    return {
        "dataset": "COCO val2017, CC BY 2.0 subset",
        "source_sha256": COCO_CHECKSUM,
        "photos": len(bundle["truth"]),
        "prompts": HELD_OUT if bundle.get("held_out") else PROMPTS,
        "photo_ids": [
            r["candidate"]["source"]["source_id"]
            for r in bundle["entries"][TABLE]
            if r["candidate"]["source"]["modality"] == "image"
        ],
        "representation": bundle["entries"][TABLE][0]["candidate"]["representation"],
        "resources": bundle.get("resources"),
        "detections": boxes(bundle["truth"]),
        "copies": duplicate_separation(bundle),
        "summary": summarize(rows),
        "fixed_costs": {
            name: {
                "runs": len(group),
                "p50_ms": statistics.median(t["elapsed_ms"] for t in group),
                "peak_rss_kib": max(t["peak_rss_kib"] for t in group),
            }
            for name, group in costs.items()
        },
    }


def main():
    from benchmarks.resource_probe import measured

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    parser.add_argument("--held-out", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        bundle = prepare(args.folder, held_out=args.held_out)
    bundle["resources"] = resources
    args.bundle.write_text(json.dumps(bundle, allow_nan=False))
    args.report.write_text(
        json.dumps(report(bundle, local(bundle)), allow_nan=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
