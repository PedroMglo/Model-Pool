"""Prepare an attribution-preserving Open Images validation subset without reading labels."""

import csv
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import coco_inventory as coco
from check import HERE, LOCK, digest, require, verify

ROOT = coco.DATA.parent / "open-images"
FILES = HERE / "open-image-files.json"
INFO = "validation-images-with-rotation.csv"
LABELS = "validation-annotations-human-imagelabels-boxable.csv"
NAMES = "oidv7-class-descriptions-boxable.csv"
BASE = "https://storage.googleapis.com/openimages/"
JPEG = "https://open-images-dataset.s3.amazonaws.com/validation/"
LICENSE = "https://creativecommons.org/licenses/by/2.0/"
SIZE = 256
SOURCES = {
    INFO: (
        "2018_04/validation/",
        1526567618256414,
        "ed93a0e121fe345effdfc7359b848dbc64a1ff6778c8c73563157cb500b33a17",
    ),
    LABELS: (
        "v5/",
        1557303844533180,
        "d5ff236d3cdbba36dac1ee6f7fdf9a26934205cbec5b933b0872722e2b6d3417",
    ),
    NAMES: (
        "v7/",
        1665485179993737,
        "1839e0e7e84130ae281f7f67413768601b031581c0c42e7fc17527b8e2a99aa9",
    ),
}


def key(row):
    return hashlib.sha256(("visual-transfer/v1/" + row["ImageID"]).encode()).hexdigest()


def flickr(url):
    m = re.search(r"/([0-9]+)_[a-z0-9]+(?:_[a-z])?\.jpg$", url, re.IGNORECASE)
    return m[1] if m else None


def metadata():
    verify()
    for name, (_, _, expected) in SOURCES.items():
        require(digest(ROOT / name) == expected, "Metadata drift")
    with ZipFile(coco.checked(coco.ANNOTATIONS)) as archive:
        raw = archive.read(coco.MEMBER).decode()
    data = json.JSONDecoder().raw_decode(
        raw, re.search(r'"images"\s*:\s*\[', raw).end() - 1
    )[0]
    known = {flickr(r["flickr_url"]) for r in data}
    require(len(data) == 5000 and None not in known, "COCO origin")
    with (ROOT / INFO).open(newline="") as stream:
        images = sorted(csv.DictReader(stream), key=key)
    require(
        len(images) == len({r["ImageID"] for r in images}) == 41620, "Validation IDs"
    )
    selected = []
    counts = Counter()
    authors = set()
    ids = set()
    for row in images:
        photo = flickr(row["OriginalURL"])
        author = row["AuthorProfileURL"]
        require(
            row["Subset"] == "validation"
            and re.fullmatch("[0-9a-f]{16}", row["ImageID"]),
            "ID",
        )
        if (
            row["License"] != LICENSE
            or not author
            or not row["Author"]
            or not photo
            or not row["OriginalLandingURL"].rstrip("/").endswith("/" + photo)
        ):
            counts["incomplete_rights_or_source"] += 1
        elif photo in known:
            counts["coco"] += 1
        elif row["Rotation"] != "0.0":
            counts["unknown_or_nonzero_rotation"] += 1
        elif author in authors or photo in ids:
            counts["repeat"] += 1
        else:
            authors.add(author)
            ids.add(photo)
            selected.append(row["ImageID"])
    require(
        len(selected) >= SIZE and len(selected) + sum(counts.values()) == len(images),
        "Selection",
    )
    return {
        "protocol": LOCK,
        "script": digest(Path(__file__)),
        "files": {
            name: {"url": BASE + folder + name, "generation": version, "sha256": sha}
            for name, (folder, version, sha) in SOURCES.items()
        },
        "validation": len(images),
        "eligible": len(selected),
        "excluded": dict(counts),
        "subset": selected[:SIZE],
        "jpeg_base": JPEG,
        "license": LICENSE,
        "annotations": "Google LLC, CC BY 4.0",
        "coco_exclusion": digest(coco.INDEX),
    }


def inventory():
    info = metadata()
    previous = {
        v["sha256"] for v in json.loads(coco.INDEX.read_text())["entries"].values()
    }
    images = {}
    for key in info["subset"]:
        file = ROOT / "photos" / (key + ".jpg")
        require(
            0 < file.stat().st_size <= 4_000_000
            and file.read_bytes().startswith(b"\xff\xd8"),
            "JPEG",
        )
        images[key] = digest(file)
    require(
        len(set(images.values())) == SIZE
        and not previous.intersection(images.values()),
        "Duplicates",
    )
    return {**info, "images": images}


if __name__ == "__main__":
    import sys

    if sys.argv[1:] == ["select"]:
        result = metadata()
    else:
        require(sys.argv[1:] == ["inventory"], "select | inventory")
        result = inventory()
    print(json.dumps(result, sort_keys=True, indent=2))
