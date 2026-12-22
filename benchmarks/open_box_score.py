"""Audit Open Images localization under an explicit shared class vocabulary."""

import csv
import json
import math
from collections import Counter, defaultdict
from statistics import median

import coco_errors
import coco_score
import open_boxes as trial
from check import HERE, digest, require
from paired import interval

from examples.box_review import review

source = trial.source


def references(keys, pin):
    with (source.ROOT / source.NAMES).open(newline="") as stream:
        classes = {
            r["LabelName"]: r["DisplayName"].lower() for r in csv.DictReader(stream)
        }
    common = set(pin["categories"])
    negative = defaultdict(set)
    with (source.ROOT / source.LABELS).open(newline="") as stream:
        for r in csv.DictReader(stream):
            if r["ImageID"] in keys and float(r["Confidence"]) == 0:
                name = classes[r["LabelName"]]
                if name in common:
                    negative[r["ImageID"]].add(name)
    boxes = defaultdict(list)
    total = 0
    with trial.BOXES.open(newline="") as stream:
        for i, r in enumerate(csv.DictReader(stream)):
            key = r["ImageID"]
            if key not in keys:
                continue
            total += 1
            label = classes[r["LabelName"]]
            if label not in common:
                continue
            x, y, u, v = (float(r[k]) for k in ("XMin", "YMin", "XMax", "YMax"))
            require(
                0 <= x < u <= 1 and 0 <= y < v <= 1 and label not in negative[key],
                "Annotation conflict",
            )
            boxes[key].append(
                {
                    "id": i,
                    "label": label,
                    "iscrowd": int(r["IsGroupOf"]),
                    "bbox": (x, y, u - x, v - y),
                }
            )
    return boxes, negative, total


def summarize(rows, boxes, negative, exclude):
    counts = [Counter(), Counter()]
    sizes = [defaultdict(Counter), defaultdict(Counter)]
    by_class = [defaultdict(Counter), defaultdict(Counter)]
    intervals = [[], []]
    totals = Counter()
    for key, row in rows.items():
        w, h = row["dimensions"]
        omit = {b["label"] for b in boxes[key] if exclude and b["iscrowd"]}
        gt = []
        for r in boxes[key]:
            if r["label"] not in omit:
                x, y, width, height = r["bbox"]
                gt.append(
                    {
                        **r,
                        "bbox": (x * w, y * h, width * w, height * h),
                        "area": width * height * w * h,
                    }
                )
        valid = negative[key] | {b["label"] for b in gt}
        objects = row["objects"]
        accepted = [obj for obj in objects if obj["label"] in valid]
        kept = [accepted[i] for i in review(accepted)["kept"]] if accepted else []
        totals["images"] += 1
        totals["with_targets"] += bool(gt)
        totals["with_predictions"] += bool(accepted)
        totals["ignored"] += len(objects) - len(accepted)
        totals["removed"] += len(accepted) - len(kept)
        totals["targets"] += len(gt)
        totals["groups"] += sum(r["iscrowd"] for r in gt)
        _, before, after = coco_errors.analyze(accepted, gt, w, h)
        for k, items in enumerate((accepted, kept)):
            sample = Counter()
            for event, name, size, _ in coco_score.match(items, gt, w, h):
                counts[k][event] += 1
                sizes[k][size][event] += 1
                by_class[k][name][event] += 1
                sample[event] += 1
            require(sample == (before, after)[k], "COCO control")
            denominator = 2 * sample["tp"] + sample["fn"] + sample["fp"]
            if denominator:
                intervals[k].append((key, 2 * sample["tp"], denominator))
        totals["lost"] += max(0, before["tp"] - after["tp"])
        totals["gained"] += max(0, after["tp"] - before["tp"])
    result = {"counts": totals}
    for k, name in enumerate(("raw", "filtered")):
        result[name] = {
            "micro": coco_score.metrics(counts[k]),
            "by_size": {
                s: coco_score.metrics(sizes[k][s]) for s in ("small", "medium", "large")
            },
            "by_class": {
                label: coco_score.metrics(events)
                for label, events in by_class[k].items()
            },
            "interval": interval(intervals[k]),
        }
    return result


def score():
    pin = json.loads(trial.PLAN.read_text())
    seal = json.loads((trial.WORK / "seal").read_text())
    require(
        seal["plan"] == digest(trial.PLAN)
        and digest(trial.BOXES) == pin["annotations"]["sha256"]
        and pin["dataset"] == digest(source.FILES)
        and source.inventory() == json.loads(source.FILES.read_text())
        and pin["consumer"] == digest(HERE.parent / "examples/box_review.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Frozen files",
    )
    previous = json.loads((trial.trial.WORK / "seal").read_text())
    require(
        pin["retrieval"] == digest(HERE / "results/open-image.json")
        and digest(trial.trial.WORK / "seal")
        == json.loads((HERE / "results/open-image.json").read_text())["sealed"],
        "Prior observations",
    )
    rows = {}
    changed = 0
    for i, (key, _) in enumerate(trial.trial.population()):
        path = trial.WORK / f"{i}.json"
        old = trial.trial.WORK / path.name
        require(
            digest(path) == seal["hashes"][str(i)]
            and digest(old) == previous["hashes"][str(i)],
            "Prediction",
        )
        item = json.loads(path.read_text())
        require(
            item["parity"]
            == ({"pt": True, "en": True, "cli": True} if i % 64 == 0 else {})
            and 0 < item["seconds"] <= pin["policy"]["max_seconds"]
            and item["case_seconds"] + seal["setup"] < pin["case_seconds"]
            and item["traced"] == bool(item["objects"]),
            "Trace and parity",
        )
        known = json.loads(old.read_text())["detect_objects"]["observed"]
        changed += set(known.get("labels", [])) != {r["label"] for r in item["objects"]}
        rows[key] = item
    require(len(rows) == len(seal["hashes"]) == source.SIZE, "Complete")
    boxes, negative, total = references(set(rows), pin)
    times = sorted(r["seconds"] for r in rows.values())
    return {
        "receipt": pin,
        "sealed": digest(trial.WORK / "seal"),
        "cases": len(rows),
        "traced_successes": sum(r["traced"] for r in rows.values()),
        "errors": Counter(r["error"] for r in rows.values() if r["error"]),
        "loads_unknown": sum(r["loads"] is None for r in rows.values()),
        "parity": sum(bool(r["parity"]) for r in rows.values()),
        "changed_labels": changed,
        "boxes_all_categories": total,
        "predictions": sum(len(r["objects"]) for r in rows.values()),
        "resources": {
            "seconds": sum(times),
            "p50": median(times),
            "p95": times[math.ceil(0.95 * len(times)) - 1],
            "max": max(times),
            "peak": max(r["peak"] or 0 for r in rows.values()),
        },
        "all": summarize(rows, boxes, negative, False),
        "without_groups": summarize(rows, boxes, negative, True),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, allow_nan=False, indent=2))
