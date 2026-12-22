"""Reconcile the optional box review with original M02, counting losses by size."""

import json
import random
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import coco_inventory as coco
import coco_score
from check import HERE, digest, require

from examples.box_review import review

SOURCE = HERE / "results/m02-detect.json"
FILTER = HERE / "results/m02-errors.json"


def confidence(pairs):
    """Paired bootstrap of the difference in aggregate F1, by image."""
    rng = random.Random(20261218)
    values = []
    for _ in range(2000):
        batch = rng.choices(pairs, k=len(pairs))
        a, b, c, d = map(sum, zip(*batch, strict=True))
        if b and d:
            values.append(c / d - a / b)
    if len(values) != 2000:
        return None
    values.sort()
    return [values[49], values[1949]]


def pair(before, after):
    return tuple(
        value
        for r in (before, after)
        for value in (2 * r["tp"], 2 * r["tp"] + r["fp"] + r["fn"])
    )


def run():
    report = json.loads(SOURCE.read_text())
    errors = json.loads(FILTER.read_text())
    require(
        errors["source"] == digest(SOURCE)
        and report["receipt"]["inventory"] == digest(coco.INDEX),
        "Source",
    )
    entries = json.loads(coco.INDEX.read_text())["entries"]
    (seal,) = [
        f
        for f in coco.DATA.glob("detect-*/predictions.json")
        if digest(f) == report["sealed"]
    ]
    files = json.loads(seal.read_text())
    require(files.keys() == entries.keys(), "Inputs")
    with ZipFile(coco.checked(coco.ANNOTATIONS)) as archive:
        data = json.loads(archive.read(coco.MEMBER))
    names = {x["id"]: x["name"] for x in data["categories"]}
    refs = defaultdict(list)
    for r in data["annotations"]:
        refs[r["image_id"]].append({**r, "label": names[r["category_id"]]})
    sizes = ("all", "small", "medium", "large")
    units = []
    totals = {k: [Counter(), Counter()] for k in sizes}
    for name in sorted(files):
        path = seal.parent / (name + ".json")
        require(digest(path) == files[name], "Prediction")
        objects = json.loads(path.read_text())["objects"]
        kept = [objects[i] for i in review(objects)["kept"]] if objects else []
        meta = entries[name]
        local = [Counter(), Counter()]
        for arm, preds in enumerate((objects, kept)):
            for event, _, size, _ in coco_score.match(
                preds, refs[int(Path(name).stem)], meta["width"], meta["height"]
            ):
                totals[size][arm][event] += 1
                totals["all"][arm][event] += 1
                local[arm][event] += 1
        units.append(pair(*local))
    rows = {}
    for size, (a, b) in totals.items():
        raw = coco_score.metrics(a)
        filtered = coco_score.metrics(b)
        require(
            raw == (report["micro"] if size == "all" else report["sizes"][size]),
            "Before",
        )
        rows[size] = {
            "raw": raw,
            "filtered": filtered,
            "net_lost": a["tp"] - b["tp"],
            "net_fp_removed": a["fp"] - b["fp"],
        }
    require(rows["all"]["filtered"] == errors["suppressed"], "After")
    return {
        "adapter": digest(Path(__file__)),
        "consumer": digest(HERE.parent / "examples/box_review.py"),
        "detector": digest(SOURCE),
        "previous": digest(FILTER),
        "images": len(entries),
        "scope": "Post hoc. Same M02 COCO observations and annotations. Paired micro F1 delta, 2000 replicates of 5000 images with replacement, seed 20261218. Size by annotated area for matches and misses, predicted area for false positives.",
        "by_size": rows,
        "delta_interval": confidence(units),
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
