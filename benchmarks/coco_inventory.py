"""Audit COCO 2017 validation images without parsing target boxes or class labels."""

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/M02"
INDEX = HERE / "coco-files.json"
ANNOTATIONS = "annotations_trainval2017.zip"
IMAGES = "val2017.zip"
MEMBER = "annotations/instances_val2017.json"
CHECKS = {
    ANNOTATIONS: (
        252907541,
        "113a836d90195ee1f884e704da6304dfaaecff1f023f49b6ca93c4aaae470268",
    ),
    IMAGES: (
        815585330,
        "4f7e2ccb2866ec5041993c9cf2a952bbed69647b115d0f74da7ce8f4bef82f05",
    ),
}


def checked(name):
    path = DATA / name
    size, sha = CHECKS[name]
    with path.open("rb") as stream:
        require(
            path.stat().st_size == size
            and hashlib.file_digest(stream, "sha256").hexdigest() == sha,
            "Archive mismatch",
        )
    return path


def metadata():
    with ZipFile(checked(ANNOTATIONS)) as z:
        require(z.getinfo(MEMBER).file_size < 50000000, "Unexpected file")
        data = z.read(MEMBER)
    text = data.decode()

    def read(field):
        pos = re.search(r'"' + field + r'"\s*:\s*\[', text)
        require(pos is not None, "Field missing")
        return json.JSONDecoder().raw_decode(text, pos.end() - 1)[0]

    licenses = {x["id"]: {"name": x["name"], "url": x["url"]} for x in read("licenses")}
    files = {}
    for x in read("images"):
        name = x["file_name"]
        require(name == f"{x['id']:012d}.jpg" and name not in files, "Image ID")
        require(
            x["license"] in licenses
            and 0 < x["width"] <= 4096
            and 0 < x["height"] <= 4096,
            "Metadata",
        )
        files[name] = {k: x[k] for k in ("width", "height", "license")}
    require(len(files) == 5000, "Population")
    counts = Counter(r["license"] for r in files.values())
    return files, {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "archives": {
            name: {"size": size, "sha256": sha} for name, (size, sha) in CHECKS.items()
        },
        "reference": "https://github.com/tensorflow/datasets/blob/master/tensorflow_datasets/url_checksums/coco.txt",
        "reference_blob": "0bd2c4e99a5a66f5f73b46b51547b93e61e9bd96",
        "annotations": "CC BY 4.0, COCO Consortium",
        "terms": "https://cocodataset.org/dataset/termsofuse.htm",
        "member": MEMBER,
        "member_sha256": hashlib.sha256(data).hexdigest(),
        "licenses": {str(k): {**v, "images": counts[k]} for k, v in licenses.items()},
        "images": len(files),
    }


def inventory():
    verify()
    files, meta = metadata()
    with ZipFile(checked(IMAGES)) as z:
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        require(
            len(names) == len(files) and set(names) == {"val2017/" + k for k in files},
            "Missing validation images",
        )
        for key, row in files.items():
            name = "val2017/" + key
            require(0 < z.getinfo(name).file_size <= 16000000, "Image size")
            buf = z.read(name)
            require(buf.startswith(b"\xff\xd8"), "JPEG")
            row["sha256"] = hashlib.sha256(buf).hexdigest()
    return {
        **meta,
        "unique": len({row["sha256"] for row in files.values()}),
        "entries": files,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--metadata", action="store_true")
    args = parser.parse_args()
    print(
        json.dumps(
            metadata()[1] if args.metadata else inventory(), indent=2, sort_keys=True
        )
    )
