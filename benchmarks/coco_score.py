"""Adapted M02. Score sealed detections with one-to-one class-aware IoU."""

import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

from check import HERE, digest, require
from coco_inventory import ANNOTATIONS, DATA, INDEX, MEMBER, checked
from paired import interval


def xywh(pred, width, height):
    cx, cy, w, h = pred["cxcywh"]
    return ((cx - w / 2) * width, (cy - h / 2) * height, w * width, h * height)


def area_bin(area):
    return "small" if area < 32**2 else "medium" if area < 96**2 else "large"


def iou(a, b):
    x, y, w, h = a
    xx, yy, ww, hh = b
    overlap = max(0, min(x + w, xx + ww) - max(x, xx)) * max(
        0, min(y + h, yy + hh) - max(y, yy)
    )
    union = w * h + ww * hh - overlap
    return overlap / union if union > 0 else 0.0


def match(predictions, targets, width, height):
    remaining = {obj["id"]: obj for obj in targets}
    for pred in sorted(predictions, key=lambda x: -x["score"]):
        require(0.5 <= pred["score"] <= 1, "Threshold")
        box = xywh(pred, width, height)
        name = pred["label"]
        best = max(
            (
                (iou(box, obj["bbox"]), -key)
                for key, obj in remaining.items()
                if obj["label"] == name
            ),
            default=(0, None),
        )
        if best[0] >= 0.5:
            obj = remaining.pop(-best[1])
            yield "tp", name, area_bin(obj["area"]), obj["iscrowd"]
        else:
            yield "fp", name, area_bin(box[2] * box[3]), None
    for obj in remaining.values():
        yield "fn", obj["label"], area_bin(obj["area"]), obj["iscrowd"]


def metrics(counts):
    tp, fp, fn = map(counts.__getitem__, ("tp", "fp", "fn"))
    total = 2 * tp + fp + fn
    return {
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": tp / (tp + fp) if tp + fp else None,
        "recall": tp / (tp + fn) if tp + fn else None,
        "f1": 2 * tp / total if total else None,
    }


def score(entries, results, instances):
    labels = {c["id"]: c["name"] for c in instances["categories"]}
    truth = defaultdict(list)
    for obj in instances["annotations"]:
        truth[obj["image_id"]].append({**obj, "label": labels[obj["category_id"]]})
    by_class = {name: Counter() for name in labels.values()}
    by_size = defaultdict(Counter)
    crowds = Counter()
    overall = Counter()
    units = []
    for name, row in results.items():
        meta = entries[name]
        gt = truth[int(Path(name).stem)]
        counts = Counter()
        for event, category, size, crowd in match(
            row["objects"], gt, meta["width"], meta["height"]
        ):
            counts[event] += 1
            by_class.setdefault(category, Counter())[event] += 1
            by_size[size][event] += 1
            if crowd:
                crowds[event] += 1
        overall.update(counts)
        total = 2 * counts["tp"] + counts["fp"] + counts["fn"]
        if total:
            units.append((meta["sha256"], 2 * counts["tp"], total))
    require(
        overall["tp"] + overall["fn"] == len(instances["annotations"]),
        "Recall population",
    )
    require(
        overall["tp"] + overall["fp"]
        == sum(len(x["objects"]) for x in results.values()),
        "Precision population",
    )
    return {
        "micro": metrics(overall),
        "image_interval": interval(units),
        "crowds": dict(crowds),
        "classes": {k: metrics(v) for k, v in sorted(by_class.items())},
        "sizes": {k: metrics(v) for k, v in sorted(by_size.items())},
    }


def run():
    report = json.loads((DATA / "detect.json").read_text())
    pin = report["receipt"]
    require(
        pin["inventory"] == digest(INDEX)
        and pin["adapter"] == digest(HERE / "coco_detect.py")
        and all(digest(HERE / name) == sha for name, sha in pin["helpers"].items()),
        "Receipt",
    )
    (seal,) = [
        p
        for p in DATA.glob("detect-*/predictions.json")
        if digest(p) == report["sealed"]
    ]
    require(json.loads((seal.parent / "freeze.json").read_text()) == pin, "Freeze")
    entries = json.loads(INDEX.read_text())["entries"]
    results = {}
    for name, sha in json.loads(seal.read_text()).items():
        require(name in entries, "Unknown input")
        path = seal.parent / (name + ".json")
        require(digest(path) == sha, "Prediction changed")
        results[name] = json.loads(path.read_text())
    require(set(entries) == set(results), "Missing cases")
    with ZipFile(checked(ANNOTATIONS)) as z:
        instances = json.loads(z.read(MEMBER))
    costs = sorted(r["seconds"] for r in results.values() if r["seconds"] is not None)
    audits = [r["parity"] for r in results.values() if r["parity"]]
    return {
        **report,
        **score(entries, results, instances),
        "statuses": dict(Counter(r["status"] for r in results.values())),
        "errors": dict(Counter(r["error"] for r in results.values() if r.get("error"))),
        "traces": sum(r["traced"] for r in results.values()),
        "audited": len(audits),
        "equal": {k: sum(r[k] for r in audits) for k in ("pt", "en", "cli")},
        "timed": len(costs),
        "unknown_loads": sum(
            r.get("loads", 1 if r["traced"] else None) is None for r in results.values()
        ),
        "p50": costs[math.ceil(0.5 * len(costs)) - 1],
        "p95": costs[math.ceil(0.95 * len(costs)) - 1],
        "sum_seconds": sum(costs),
        "case_max": max(
            r["case_seconds"] for r in results.values() if r["case_seconds"] is not None
        ),
        "peak_kib": max(r["peak"] or 0 for r in results.values()),
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
