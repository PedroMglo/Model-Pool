"""Add public annotations and speech derivatives to a prepared multimodal pilot."""

import argparse
import hashlib
import io
import json
import re
import subprocess
import tempfile
import wave
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from benchmarks.multimodal_pilot import POLICY, observe, query_vector, run
from model_pool_mcp.knowledge import encode_chunks
from model_pool_mcp.knowledge_contracts import EncodeChunksRequest


def word_error(reference, predicted):
    normalize = lambda text: re.findall(r"[^\W_]+", text.casefold())
    left, right = normalize(reference), normalize(predicted)
    row = list(range(len(right) + 1))
    for i, a in enumerate(left, 1):
        next_row = [i]
        for j, b in enumerate(right, 1):
            next_row.append(min(row[j] + 1, next_row[-1] + 1, row[j - 1] + (a != b)))
        row = next_row
    return {
        "reference_words": len(left),
        "word_edits": row[-1],
        "wer": row[-1] / len(left) if left else None,
    }


def english_clips(root):
    folder = root / "artifacts/benchmarks/v1/M05"
    metadata = json.loads((folder / "headsets/ES2004a.json").read_text())
    audio = folder / "headsets/ES2004a.Mix-Headset.wav"
    with audio.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != metadata["sha256"]:
            raise ValueError("AMI recording differs from the verified manifest")
    words = []
    with ZipFile(folder / "ami_public_manual_1.6.2.zip") as annotations:
        for speaker in "ABCD":
            data = annotations.read(f"words/ES2004a.{speaker}.words.xml")
            for word in ElementTree.fromstring(data).findall("w"):
                if word.text and "starttime" in word.attrib:
                    words.append((float(word.attrib["starttime"]), word.text))
    for start in (20, 100):
        end = start + 16
        reference = " ".join(word for at, word in sorted(words) if start <= at < end)
        if len(reference.split()) < 12:
            raise ValueError("Selected AMI interval has insufficient aligned reference")
        with wave.open(str(audio), "rb") as source:
            rate = source.getframerate()
            source.setpos(start * rate)
            frames = source.readframes((end - start) * rate)
            buffer = io.BytesIO()
            with wave.open(buffer, "wb") as target:
                target.setparams(source.getparams())
                target.writeframes(frames)
        yield (
            "en",
            f"ami-ES2004a-{start}",
            start,
            reference,
            buffer.getvalue(),
            {
                "dataset": "AMI Corpus",
                "licence": "CC-BY-4.0",
                "sha256": metadata["sha256"],
            },
        )


def portuguese_clips(root):
    folder = root / "artifacts/falar"
    index = json.loads((folder / "sample.json").read_text())
    for item in index["records"]:
        key = item["index"]
        if item["split"] != "test" or key not in (1364, 4094):
            continue
        raw = (folder / f"test-{key}.wav").read_bytes()
        if hashlib.sha256(raw).hexdigest() != item["sha256"]:
            raise ValueError("FalAR sample differs from the verified manifest")
        yield (
            "pt",
            f"falar-test-{key}",
            0,
            item["ref"],
            raw,
            {
                "dataset": "FalAR",
                "licence": "CC-BY-4.0",
                "revision": index["revision"],
            },
        )


def audio_evidence(root):
    reports, candidates, queries = [], [], []
    for language, key, start, reference, raw, attribution in (
        *portuguese_clips(root),
        *english_clips(root),
    ):
        source = {
            "source_id": key,
            "modality": "audio",
            "timestamp_start": start,
            "provenance": attribution,
        }
        result, record = observe(source, "transcribe", language, "wav", raw)
        text = " ".join(item["candidate"]["text"] for item in result.get("items", []))
        measured = word_error(reference, text)
        reports.append(
            {
                **record,
                **measured,
                "source": source,
                "segments": len(result.get("items", [])),
            }
        )
        if not text:
            continue
        for item in result.get("items", []):
            candidate = item["candidate"]
            candidate["metadata"] = {"topic": key, "language": language}
            candidates.append(candidate)
        query = " ".join(reference.split()[2:15])
        encoded = run("embed", language, texts=[query], embedding_role="query")
        queries.append(
            {
                "query": query,
                "label": key,
                "language": language,
                "vector": query_vector(encoded, "text"),
            }
        )
    output = encode_chunks(EncodeChunksRequest(chunks=candidates, policy=POLICY))
    if output["status"] != "ok":
        raise RuntimeError(output.get("errors"))
    return output["items"], reports, queries


def aligned_media(root):
    """Project real AMI/FalAR audio and a controlled still in one timeline."""
    from PIL import Image, ImageDraw, ImageFont

    clips = (next(portuguese_clips(root)), next(english_clips(root)))
    reports = []
    with tempfile.TemporaryDirectory() as work:
        folder = Path(work)
        for language, key, _, _, raw, attribution in clips:
            image = Image.new("RGB", (880, 500), "white")
            ImageDraw.Draw(image).text(
                (150, 200),
                "TESTE DE AUDIO" if language == "pt" else "AUDIO TEST",
                fill="black",
                font=ImageFont.load_default(size=60),
            )
            image.save(folder / "plate.png")
            (folder / "test.wav").write_bytes(raw)
            video = folder / f"{language}.mp4"
            subprocess.run(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-loop",
                    "1",
                    "-framerate",
                    "12",
                    "-i",
                    folder / "plate.png",
                    "-i",
                    folder / "test.wav",
                    "-t",
                    "12",
                    "-c:v",
                    "mpeg4",
                    "-c:a",
                    "aac",
                    video,
                ],
                check=True,
            )
            output, report = observe(
                {
                    "source_id": key + "-video",
                    "modality": "video",
                    "provenance": attribution,
                },
                "analyze_video",
                language,
                "mp4",
                video.read_bytes(),
            )
            candidates = [item["candidate"] for item in output.get("items", [])]
            transcripts = {
                item["id"]: item
                for item in candidates
                if item["derivation"] == "transcript"
            }
            frames = [
                item
                for item in candidates
                if item["derivation"] == "direct_observation"
            ]
            linked = verified = 0
            for frame in frames:
                for reference in frame["related_ids"]:
                    segment = transcripts[reference]["source"]
                    at = frame["source"]["timestamp_start"]
                    linked += 1
                    verified += (
                        segment["timestamp_start"] <= at < segment["timestamp_end"]
                    )
            reports.append(
                {
                    **report,
                    "language": language,
                    "frames": len(frames),
                    "transcripts": len(transcripts),
                    "timestamp_links": linked,
                    "verified_links": verified,
                }
            )
    return reports


def captions(bundle, coco):
    images = [
        row
        for row in bundle["entries"]["visual_evidence"]
        if row["candidate"]["source"].get("modality") == "image"
    ]
    with ZipFile(coco / "annotations_trainval2017.zip") as archive:
        annotations = json.loads(archive.read("annotations/captions_val2017.json"))[
            "annotations"
        ]
    sources = {}
    for item in annotations:
        sources.setdefault(item["image_id"], item)
    outputs, queries = [], []
    for row in images:
        item = row["candidate"]
        image = int(item["source"]["source_id"].split(":")[-1])
        caption = sources[image]
        tag = item["metadata"]["topic"]
        encoded = run("embed_visual_query", "en", query=caption["caption"])
        vector = query_vector(encoded, "text")
        outputs.append(
            {
                "candidate": {
                    "id": f"coco-caption:{caption['id']}",
                    "text": caption["caption"],
                    "source": {**item["source"], "modality": "text"},
                    "derivation": "human_annotation",
                    "related_ids": [item["id"]],
                    "metadata": {"topic": tag, "language": "en"},
                    "representation": vector["representation"],
                    "embedding_processing": vector["processing"],
                },
                "vector": vector["values"],
            }
        )
        queries.append(
            {
                "query": None,
                "label": tag,
                "language": "multilingual",
                "exclude_id": item["id"],
                "vector": {
                    "representation": item["representation"],
                    "values": row["vector"],
                    "modality": "image",
                    "processing": item["embedding_processing"],
                },
            }
        )
    return outputs, queries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-repo", required=True, type=Path)
    parser.add_argument("--input", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    bundle = json.loads(args.input.read_text())
    audio, report, audio_queries = audio_evidence(args.asset_repo)
    annotations, image_queries = captions(
        bundle, args.asset_repo / "artifacts/benchmarks/v1/M02"
    )
    bundle["entries"]["text_passages"].extend(audio)
    bundle["entries"]["visual_evidence"].extend(annotations)
    bundle["audio_results"] = report
    bundle["audio_video_alignment"] = aligned_media(args.asset_repo)
    bundle["audio_queries"] = audio_queries
    bundle["image_queries"] = image_queries
    args.output.write_text(json.dumps(bundle, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
