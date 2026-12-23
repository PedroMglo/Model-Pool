"""Offline-only comparison against an explicitly supplied SigLIP 2 export.

This is an external evaluation client. It cannot register or download weights.
Use identical images, class prompts, detector outputs and ranking contracts.
"""

import argparse
import hashlib
import io
import json
import statistics
import time
from pathlib import Path

from benchmarks.crossmodal_images import TABLE, assets, local, summarize, transcode
from benchmarks.resource_probe import measured

REVISION = "dedd1e35000301332db9d8d769b3c0f9d5af72ad"
REPO = "onnx-community/siglip2-base-patch16-224-ONNX"
FILES = {
    "config.json": "e43a9f7692d3819886a82cb2097048258d444f123c67d37ec825f9345b019cf2",
    "onnx/text_model_quantized.onnx": "3a0603d3a00c05a80a6ded4743c16aaac7b1e62cdcc7e362e7ce418659b96400",
    "onnx/vision_model_quantized.onnx": "5f2b401c1a4fc095702a5d45348e17ad46c4f87064085365b43c6e8eaa5c0070",
    "preprocessor_config.json": "9b36b57ebaf20f09bf4c22100ccc21877ea6bfe5aead0c00c59f8af8ccefacfc",
    "tokenizer.json": "cb9140fae3ac5122c972d37adf83e1248471a38147ad76f8215c8872c6fd8322",
    "tokenizer_config.json": "7c3a247599e741bceba1a3fe0285aea88d1044dc1fad2caa1e48cdd9fd25f630",
}
REP = {
    "representation_id": "siglip2-base-p16-224:q8-pooler-l2-v1",
    "dimension": 768,
    "revision": REVISION,
}
ROUTES = {"text": "siglip2_lowercase_pad64", "image": "siglip2_rgb_bilinear_224"}
ROUTE_LIST = [{"modality": k, "processing": v} for k, v in ROUTES.items()]


def check_files(model):
    for name, digest in FILES.items():
        with (model / name).open("rb") as stream:
            if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
                raise ValueError(f"Unverified benchmark artifact: {name}")


def session(model, side):
    import onnxruntime as rt

    options = rt.SessionOptions()
    options.intra_op_num_threads = 2
    options.inter_op_num_threads = 1
    return rt.InferenceSession(
        str(model / "onnx" / f"{side}_model_quantized.onnx"),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )


def encode(engine, item, feed):
    import numpy as np

    result = engine.run(["pooler_output"], feed)[0]
    size = np.linalg.norm(result)
    if result.shape != (1, REP["dimension"]) or not np.isfinite(size) or size <= 0:
        raise ValueError("Invalid projected vector")
    candidate = item["candidate"]
    mode = candidate["source"]["modality"]
    candidate.update(representation=REP, embedding_processing=ROUTES[mode])
    if mode == "image":
        candidate.update(model=REPO, model_revision=REVISION)
    item["vector"] = (result[0] / size).tolist()


def compare(model, folder, bundle):
    import numpy as np
    from PIL import Image, ImageOps
    from tokenizers import Tokenizer

    check_files(model)
    bundle["profile"] = {"queries": ROUTE_LIST, "indexed": ROUTE_LIST}
    costs = {}
    start = time.perf_counter()
    encoder = session(model, "text")
    tokenizer = Tokenizer.from_file(str(model / "tokenizer.json"))
    tokenizer.no_truncation()
    costs["text_load_ms"] = round((time.perf_counter() - start) * 1000, 3)
    latencies = []
    photos = []
    for item in bundle["entries"][TABLE]:
        c = item["candidate"]
        if c["source"]["modality"] == "image":
            photos.append(item)
            continue
        start = time.perf_counter()
        ids = tokenizer.encode(c["text"].lower()).ids
        if len(ids) != 64 or 1 not in ids:
            raise ValueError("Expected complete query with EOS and fixed padding")
        encode(encoder, item, {"input_ids": np.array([ids], dtype=np.int64)})
        latencies.append((time.perf_counter() - start) * 1000)
    costs["text_warm_p50_ms"] = round(statistics.median(latencies), 3)
    del encoder, tokenizer
    start = time.perf_counter()
    encoder = session(model, "vision")
    costs["vision_load_ms"] = round((time.perf_counter() - start) * 1000, 3)
    latencies = []
    sources = assets(folder, held_out=bundle.get("held_out", False))
    for (_, source, raw, _), original, probe in zip(
        sources, photos, bundle["probes"], strict=True
    ):
        if source != original["candidate"]["source"]:
            raise ValueError("Wrong image cohort")
        for payload, row in ((raw, original), (transcode(raw), probe["item"])):
            if (
                hashlib.sha256(payload).hexdigest()
                != row["candidate"]["source"]["revision"]
            ):
                raise ValueError("Unexpected image transcode")
            start = time.perf_counter()
            with Image.open(io.BytesIO(payload)) as image:
                resized = (
                    ImageOps.exif_transpose(image)
                    .convert("RGB")
                    .resize((224, 224), Image.Resampling.BILINEAR)
                )
                array = np.asarray(resized, dtype=np.float32) / 127.5 - 1.0
                encode(encoder, row, {"pixel_values": array.transpose(2, 0, 1)[None]})
            latencies.append((time.perf_counter() - start) * 1000)
    del encoder
    costs["image_warm_p50_ms"] = round(statistics.median(latencies), 3)
    rows = local(bundle)
    return {
        "source": f"https://huggingface.co/{REPO}/tree/{REVISION}",
        "representation": REP,
        "held_out": bundle.get("held_out", False),
        "bytes": sum((model / name).stat().st_size for name in FILES),
        "costs": costs,
        "summary": summarize(rows),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        result = compare(args.model, args.folder, json.loads(args.bundle.read_text()))
    args.output.write_text(
        json.dumps({**result, "resources": resources}, allow_nan=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
