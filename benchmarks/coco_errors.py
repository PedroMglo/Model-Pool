"""Descriptive decomposition of the sealed M02 false positives, without inference."""

import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from check import HERE, LOCK, digest, require
from coco_inventory import ANNOTATIONS, DATA, INDEX, MEMBER, checked
from coco_score import iou, match, metrics, xywh

SOURCE = HERE / "results/m02-detect.json"


def analyze(predictions, targets, w, h):
    causes = Counter()
    kept = []
    ordered = sorted(predictions, key=lambda r: -r["score"])
    original = list(match(ordered, targets, w, h))
    for (status, label, _, _), obj in zip(
        original[: len(ordered)], ordered, strict=True
    ):
        box = xywh(obj, w, h)
        if status == "fp":
            overlaps = [(iou(box, t["bbox"]), t["label"] == label) for t in targets]
            if any(ok and v >= 0.5 for v, ok in overlaps):
                causes["duplicate"] += 1
            elif any(v >= 0.5 for v, _ in overlaps):
                causes["class"] += 1
            elif any(ok and v > 0 for v, ok in overlaps):
                causes["partial_same_class"] += 1
            else:
                causes["other"] += 1
        if not any(
            prev["label"] == label and iou(box, xywh(prev, w, h)) >= 0.5
            for prev in kept
        ):
            kept.append(obj)
    after = Counter(r[0] for r in match(kept, targets, w, h))
    return causes, Counter(r[0] for r in original), after


def run():
    report = json.loads(SOURCE.read_text())
    pin = report["receipt"]
    require(
        pin["protocol"] == LOCK
        and pin["inventory"] == digest(INDEX)
        and pin["helpers"]["coco_score.py"] == digest(HERE / "coco_score.py"),
        "Receipt",
    )
    (path,) = [
        p
        for p in DATA.glob("detect-*/predictions.json")
        if digest(p) == report["sealed"]
    ]
    require(json.loads((path.parent / "freeze.json").read_text()) == pin, "Seal")
    files = json.loads(path.read_text())
    entries = json.loads(INDEX.read_text())["entries"]
    require(entries.keys() == files.keys(), "Population")
    with ZipFile(checked(ANNOTATIONS)) as z:
        annotations = json.loads(z.read(MEMBER))
    truth = defaultdict(list)
    names = {c["id"]: c["name"] for c in annotations["categories"]}
    for obj in annotations["annotations"]:
        truth[obj["image_id"]].append({**obj, "label": names[obj["category_id"]]})
    errors = Counter()
    original = Counter()
    filtered = Counter()
    gained = lost = 0
    for name, item in entries.items():
        p = path.parent / (name + ".json")
        require(digest(p) == files[name], "Changed predictions")
        data = json.loads(p.read_text())
        causes, before, after = analyze(
            data["objects"], truth[int(Path(name).stem)], item["width"], item["height"]
        )
        errors.update(causes)
        original.update(before)
        filtered.update(after)
        gained += max(0, after["tp"] - before["tp"])
        lost += max(0, before["tp"] - after["tp"])
    require(
        sum(errors.values()) == original["fp"] and metrics(original) == report["micro"],
        "Reconciliation",
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "source": digest(SOURCE),
        "scope": "Post-hoc sensitivity only. Assign each false positive to the first matching condition. Compare class-wise greedy suppression at the same IoU threshold (0.5) on saved outputs. No changes to v1.",
        "errors": errors,
        "suppressed": metrics(filtered),
        "gained_per_image": gained,
        "lost_per_image": lost,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
