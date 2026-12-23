"""Prepare and measure public media and documents with the installed models."""

import argparse
import base64
import hashlib
import io
import json
import subprocess
import tempfile
import time
import urllib.request
from collections import defaultdict
from html.parser import HTMLParser
from pathlib import Path
from zipfile import ZipFile

from model_pool_mcp.chunking import chunk
from model_pool_mcp.contracts import Inputs, Policy, Request
from model_pool_mcp.knowledge import encode_chunks
from model_pool_mcp.knowledge_contracts import ChunkRequest, EncodeChunksRequest
from model_pool_mcp.media_evidence import MediaEvidenceRequest, observe_media
from model_pool_mcp.service import execute

POLICY = Policy(max_threads=2, max_mib=6144, max_seconds=100)
TOPICS = {
    "controlflow": {
        "pt": "Como se usam if, elif e else?",
        "en": "How do if, elif and else statements work?",
    },
    "datastructures": {
        "pt": "Como adicionar um elemento a uma lista mutável?",
        "en": "How do I append an item to a mutable list?",
    },
    "errors": {
        "pt": "Como tratar exceções com try e except?",
        "en": "How can a try and except statement handle an exception?",
    },
}
ANIMALS = {
    "horse": ("Um cavalo num campo.", "A horse in a field.", "CAVALO", "HORSE"),
    "airplane": ("Um avião.", "An airplane.", "AVIAO", "AIRPLANE"),
    "bicycle": ("Uma bicicleta.", "A bicycle.", "BICICLETA", "BICYCLE"),
}
COCO_CHECKSUM = {
    "annotations_trainval2017.zip": "113a836d90195ee1f884e704da6304dfaaecff1f023f49b6ca93c4aaae470268",
    "val2017.zip": "4f7e2ccb2866ec5041993c9cf2a952bbed69647b115d0f74da7ce8f4bef82f05",
}


def run(capability, language="en", **inputs):
    result = execute(
        Request(
            capabilities=[capability],
            language=language,
            inputs=Inputs(**inputs),
            policy=POLICY,
        )
    )
    if result["status"] != "ok":
        raise RuntimeError(
            result.get("error", result.get("errors", "Specialist unavailable"))
        )
    return result


def query_vector(out, kind):
    result = out["result"]
    return {
        "representation": {
            "representation_id": result["representation_id"],
            "revision": out["operations"][0]["provenance"]["revision"],
            "dimension": result["dimension"],
        },
        "modality": kind,
        "processing": result.get("processing", "e5_query_prefix"),
        "values": result.get("vector", result.get("vectors", [None])[0]),
    }


class Paragraphs(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_body = False
        self.current = None
        self.paragraphs = []

    def handle_starttag(self, tag, attrs):
        if tag in ("main", "section"):
            self.in_body = True
        if tag == "p" and self.in_body:
            self.current = []

    def handle_data(self, data):
        if self.current is not None:
            self.current.append(data)

    def handle_endtag(self, tag):
        if tag == "p" and self.current is not None:
            text = " ".join("".join(self.current).split())
            if len(text) > 40 and len(self.paragraphs) < 12:
                self.paragraphs.append(text)
            self.current = None


def public_documents():
    segments, queries, sources = [], [], []
    for topic, prompts in TOPICS.items():
        for language, query in prompts.items():
            locale = "" if language == "en" else "pt-br/"
            url = f"https://docs.python.org/{locale}3.13/tutorial/{topic}.html"
            with urllib.request.urlopen(url, timeout=15) as response:
                raw = response.read(500001)
            if len(raw) > 500000:
                raise ValueError("Public document exceeds the pilot bound")
            parser = Paragraphs()
            parser.feed(raw.decode("utf-8"))
            text = "\n\n".join(parser.paragraphs)[:2200]
            if len(text) < 200:
                raise ValueError("Public document excerpt has insufficient content")
            identity = f"python-3.13-{language}-{topic}"
            sources.append(
                {
                    "id": identity,
                    "url": url,
                    "sha256": hashlib.sha256(raw).hexdigest(),
                    "license": "PSF-2.0",
                }
            )
            segments.append(
                {
                    "id": identity,
                    "text": text,
                    "source": {
                        "source_id": identity,
                        "document_id": identity,
                        "modality": "text",
                        "locator": url,
                        "provenance": {"licence": "PSF-2.0"},
                    },
                    "metadata": {"topic": topic, "language": language},
                }
            )
            encoded = run("embed", language, texts=[query], embedding_role="query")
            queries.append(
                {
                    "query": query,
                    "label": topic,
                    "language": language,
                    "vector": query_vector(encoded, "text"),
                }
            )
    data = chunk(ChunkRequest(segments=segments, size=375, overlap=35))
    indexed = encode_chunks(EncodeChunksRequest(chunks=data["chunks"], policy=POLICY))
    if indexed["status"] != "ok":
        raise RuntimeError(indexed.get("errors"))
    return indexed["items"], queries, sources


def coco_assets(folder):
    for name, expected in COCO_CHECKSUM.items():
        with (folder / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != expected:
                raise ValueError(f"Unexpected COCO archive digest for {name}")
    with ZipFile(folder / "annotations_trainval2017.zip") as annotation:
        index = json.loads(annotation.read("annotations/instances_val2017.json"))
    categories = {item["id"]: item["name"] for item in index["categories"]}
    acceptable = {
        image["id"]: image for image in index["images"] if image["license"] == 4
    }
    boxes = defaultdict(list)
    for annotation in index["annotations"]:
        if annotation["image_id"] in acceptable and not annotation["iscrowd"]:
            boxes[annotation["image_id"]].append(annotation)
    with ZipFile(folder / "val2017.zip") as images:
        for label in ANIMALS:
            matched = []
            for key, image in sorted(acceptable.items()):
                targets = {
                    categories[x["category_id"]] for x in boxes[key]
                } & ANIMALS.keys()
                if targets != {label}:
                    continue
                try:
                    area = max(
                        x["area"]
                        for x in boxes[key]
                        if categories[x["category_id"]] == label
                    )
                except ValueError:
                    continue
                if area > 0.12 * image["width"] * image["height"]:
                    matched.append(image)
                if len(matched) == 2:
                    break
            if len(matched) != 2:
                raise ValueError(f"Insufficient public images for {label}")
            for item in matched:
                raw = images.read(f"val2017/{item['file_name']}")
                source = {
                    "source_id": f"coco2017:{item['id']}",
                    "modality": "image",
                    "locator": item["coco_url"],
                    "provenance": {"licence": "CC-BY-2.0"},
                }
                yield (
                    label,
                    source,
                    raw,
                    {categories[x["category_id"]] for x in boxes[item["id"]]},
                )


def observe(
    source, capability, lang, name, raw, *, include_scene_evidence=False, **options
):
    start = time.perf_counter()
    out = observe_media(
        MediaEvidenceRequest(
            source=source,
            include_scene_evidence=include_scene_evidence,
            analysis=Request(
                capabilities=[capability],
                language=lang,
                policy=POLICY,
                inputs=Inputs(
                    file_type=name,
                    file_b64=base64.b64encode(raw).decode(),
                    **options,
                ),
            ),
        )
    )
    metrics = {
        "status": out["status"],
        "elapsed_ms": round((time.perf_counter() - start) * 1000, 3),
        "peak_tree_rss_kib": out.get("execution", {}).get("peak_tree_rss_kib"),
        "errors": [item.get("code") for item in out.get("errors", [])],
        "provenance": out.get("provenance"),
    }
    return out, metrics


def image_pilot(folder):
    entries, queries, measurements, examples, sources = [], [], [], {}, []
    for label, source, raw, annotations in coco_assets(folder):
        out, measurement = observe(source, "embed_image", "en", "jpg", raw)
        if not out.get("items"):
            raise RuntimeError(measurement)
        item = out["items"][0]
        item["candidate"]["metadata"] = {"topic": label}
        entries.append(item)
        sources.append({**source, "sha256": hashlib.sha256(raw).hexdigest()})
        examples.setdefault(label, (source, raw))
        observed, stats = observe(source, "detect_objects", "en", "jpg", raw)
        predicted = {x["candidate"]["text"] for x in observed.get("items", [])}
        measurements.append(
            {
                **measurement,
                "image": source["source_id"],
                "class": label,
                "object_detection": {
                    **stats,
                    "class_support": label in predicted,
                    "image_label_true_positive": len(annotations & predicted),
                    "image_label_predicted": len(predicted),
                    "image_label_reference": len(annotations),
                },
            }
        )
    for name, (pt, en, _, _) in ANIMALS.items():
        for lang, query in (("pt", pt), ("en", en)):
            encoded = run("embed_visual_query", lang, query=query)
            queries.append(
                {
                    "query": query,
                    "label": name,
                    "language": lang,
                    "vector": query_vector(encoded, "text"),
                }
            )
    return entries, queries, sources, measurements, examples


def video_pilot(examples):
    from PIL import Image, ImageDraw, ImageFont, ImageOps

    metrics, entries = [], []
    with tempfile.TemporaryDirectory() as working:
        folder = Path(working)
        for lang, name_column in (("pt", 2), ("en", 3)):
            order = list(examples)
            for i, label in enumerate(order):
                with Image.open(io.BytesIO(examples[label][1])) as source:
                    image = ImageOps.contain(source.convert("RGB"), (360, 300))
                background = "black" if i % 2 == 0 else "white"
                color = "white" if i % 2 == 0 else "black"
                slide = Image.new("RGB", (880, 500), background)
                slide.paste(image, ((880 - image.width) // 2, 35))
                draw = ImageDraw.Draw(slide)
                draw.text(
                    (280, 390),
                    ANIMALS[label][name_column],
                    fill=color,
                    font=ImageFont.load_default(size=65),
                )
                slide.save(folder / f"slide{i}.png")
            video = folder / f"{lang}.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-framerate",
                    "1/4",
                    "-i",
                    folder / "slide%d.png",
                    "-r",
                    "12",
                    "-t",
                    "12",
                    "-c:v",
                    "mpeg4",
                    video,
                ],
                check=True,
            )
            source = {
                "source_id": f"coco-montage:{lang}",
                "modality": "video",
                "provenance": {
                    "content": "public COCO images with labeled title cards"
                },
            }
            for mode, deduplicate in (
                ("uniform", False),
                ("scene", False),
                ("adaptive", False),
                ("adaptive", True),
            ):
                observed, report = observe(
                    source,
                    "analyze_video",
                    lang,
                    "mp4",
                    video.read_bytes(),
                    video_sampling=mode,
                    video_embeddings=True,
                    video_deduplicate=deduplicate,
                )
                items = [item["candidate"] for item in observed.get("items", [])]
                cuts = [
                    item["source"]["timestamp_start"]
                    for item in items
                    if item.get("quality", {}).get("signal") == "mean_rgb_threshold"
                ]
                frames = [
                    item for item in observed.get("items", []) if "vector" in item
                ]
                recovered = set()
                for piece in items:
                    if piece["derivation"] == "ocr":
                        at = min(2, int(piece["source"]["timestamp_start"] // 4))
                        if ANIMALS[order[at]][name_column] in piece["text"].upper():
                            recovered.add(at)
                if not deduplicate and mode == "adaptive":
                    for item in frames:
                        at = min(
                            2, int(item["candidate"]["source"]["timestamp_start"] // 4)
                        )
                        item["candidate"]["metadata"] = {
                            "topic": order[at],
                            "language": lang,
                        }
                        entries.append(item)
                metrics.append(
                    {
                        **report,
                        "language": lang,
                        "sampling": mode,
                        "deduplication": deduplicate,
                        "cuts": cuts,
                        "cuts_within_300ms": sum(
                            any(abs(cut - ref) <= 0.3 for cut in cuts) for ref in (4, 8)
                        ),
                        "selected": len(frames),
                        "ocr_events_correct": len(recovered),
                        "coverage": observed.get("coverage"),
                        "throughput_minute_ms": round(report["elapsed_ms"] * 5, 1),
                    }
                )
    return entries, metrics


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--coco", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    documents, queries, sources = public_documents()
    images, visual_queries, image_sources, image_results, examples = image_pilot(
        args.coco
    )
    videos, video_results = video_pilot(examples)
    output = {
        "schema_version": 1,
        "entries": {"text_passages": documents, "visual_evidence": [*images, *videos]},
        "text_queries": queries,
        "visual_queries": visual_queries,
        "public_sources": sources + image_sources,
        "image_results": image_results,
        "video_results": video_results,
    }
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(json.dumps(output, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
