"""Measure the fixed class-wise COCO overlap rule on Open Images validation."""

import asyncio
import csv
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import coco_detect as detect
import open_image_source as source
import open_image_trial as trial
from check import HERE, LOCK, call, digest, require, server
from disconnected_trial import network
from horizon_trial import save

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts

WORK = source.ROOT / "boxes"
PLAN = HERE / "open-boxes-plan.json"
BOXES = source.ROOT / "validation-annotations-bbox.csv"
WEIGHTS = HERE.parent / "artifacts/store/models/yolos-int8"


def plan():
    require(json.loads(source.FILES.read_text()) == source.inventory(), "Population")
    require(
        digest(BOXES)
        == "d8bbd59410af14835d7733165a7bb8a3f0213981b22dd5077b0b9f7878991ff2",
        "Boxes",
    )
    manifest = verify_artifacts("yolos-int8")
    require(manifest["status"] == "ok", "Installed revision")
    conf = WEIGHTS / "snapshot/config.json"
    classes = set(json.loads(conf.read_text())["id2label"].values()) - {"N/A"}
    with (source.ROOT / source.NAMES).open(newline="") as stream:
        mapping = {
            r["LabelName"]: r["DisplayName"].lower() for r in csv.DictReader(stream)
        }
    common = sorted(classes & set(mapping.values()))
    require(len(classes) == 80 and len(common) == 64, "Class intersection")
    return {
        "protocol": LOCK,
        "dataset": digest(source.FILES),
        "retrieval": digest(HERE / "results/open-image.json"),
        "annotations": {
            "url": source.BASE + "v5/" + BOXES.name,
            "sha256": digest(BOXES),
            "generation": 1557303844893197,
            "attribution": "Google LLC, CC BY 4.0",
        },
        "engine": fingerprint(),
        "isolation": network(),
        "model": manifest["revision"],
        "configuration": digest(conf),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "open_image_source.py",
                "open_image_trial.py",
                "open_boxes.py",
                "open_box_score.py",
                "coco_detect.py",
                "coco_score.py",
                "coco_errors.py",
                "olm_review.py",
                "paired.py",
                "horizon_trial.py",
                "check.py",
                "disconnected_trial.py",
            )
        },
        "consumer": digest(HERE.parent / "examples/box_review.py"),
        "policy": detect.POLICY,
        "case_seconds": 500,
        "prompts": detect.PROMPTS,
        "scope": "Same 256 JPEGs as the Open Images visual transfer. Previously observed labels only. First box evaluation on this source. Record every image, including images with no eligible annotations. No official score or profile promotion.",
        "categories": common,
        "selection": "Exact English class names ignoring case only. Use annotated boxes plus human negative labels per image. Ignore other predictions. Group boxes count once like the adapted COCO diagnostic. Secondary analysis excludes whole image-class pairs containing group boxes. No hierarchy propagation.",
        "metric": "Micro F1 at confidence and IoU >= 0.5, one match per reference. Predicted normalized coordinates in original resolution. COCO area bins by rectangle area, 32^2 and 96^2. Compare raw detections with keeping best scores in class at IoU >= 0.5. Report lost and recovered matches by target size.",
        "audit": "Single offline session, fixed input order by JPEG hash, preview/analyze for all, PT and EN ask and CLI every 64th beginning at zero. Seal before reading target boxes. No content sent outside the project.",
    }


async def run(home):
    from PIL import Image, ImageOps

    before = time.monotonic()
    pin = plan()
    require(pin == json.loads(PLAN.read_text()), "Plan drift")
    WORK.mkdir()
    outputs = {}
    async with server() as (session, version):
        require(
            "detect_objects" in (await call(session, "capabilities", {}))["contracts"],
            "Discovery",
        )
        setup = time.monotonic() - before
        path = home / "input.jpg"
        for i, (key, sha) in enumerate(trial.population()):
            path.write_bytes((source.ROOT / "photos" / (key + ".jpg")).read_bytes())
            require(digest(path) == sha, "Input")
            with Image.open(path) as image:
                require(
                    image.size == ImageOps.exif_transpose(image).size, "Orientation"
                )
                size = image.size
            response = await detect.process(session, path, i % 64 == 0, pin)
            file = WORK / f"{i}.json"
            save(file, {"dimensions": size, **response})
            outputs[str(i)] = digest(file)
            if i % 16 == 0:
                print(i + 1, source.SIZE, flush=True)
    require(pin == plan(), "Final drift")
    save(
        WORK / "seal",
        {"plan": digest(PLAN), "hashes": outputs, "protocol": version, "setup": setup},
    )


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, MODEL_POOL_HOME=tmp),
    ):
        home = Path(tmp)
        (home / "models").mkdir()
        (home / "models/yolos-int8").symlink_to(WEIGHTS.resolve(strict=True))
        if sys.argv[1:] == ["pin"]:
            save(PLAN, plan())
        else:
            require(sys.argv[1:] == ["run"], "pin | run")
            asyncio.run(run(home))
