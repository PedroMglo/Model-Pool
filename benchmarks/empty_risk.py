"""What would consumers lose by treating a refused detection as evidence of absence?"""

import json
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import coco_inventory as coco
import coco_score
import open_box_score as boxes
from check import HERE, digest, require

COCO = HERE / "results/m02-detect.json"
OPEN = HERE / "results/open-boxes.json"


def summarize(records, reference):
    counts = defaultdict(Counter)
    for observation, targets, w, h in records:
        status = observation["status"]
        if status == "ok":
            require(observation["objects"], "Empty success")
            group = "delivered"
        elif observation.get("error") == "empty_result":
            require(not observation["objects"], "Refusal with results")
            group = "empty"
        else:
            require(status == "adapter_error", "Unknown status")
            group = "unobserved"
        row = counts[group]
        row["images"] += 1
        row["with_targets"] += int(bool(targets))
        row["targets"] += len(targets)
        hits = 0
        for event, _, size, crowd in coco_score.match(
            observation["objects"], targets, w, h
        ):
            if event == "tp":
                hits += 1
            if event == "fn":
                row["missed"] += 1
                row["missed_" + size] += 1
                row["missed_group"] += int(bool(crowd))
        row["located"] += hits
        row["images_with_location"] += int(hits > 0)
        row["missed_all_with_targets"] += int(bool(targets) and hits == 0)
        row["missed_any"] += int(hits < len(targets))
    require(
        sum(c["located"] for c in counts.values()) == reference["tp"]
        and sum(c["missed"] for c in counts.values()) == reference["fn"],
        "Recall reconciliation",
    )
    return counts


def original():
    report = json.loads(COCO.read_text())
    require(report["receipt"]["inventory"] == digest(coco.INDEX), "COCO")
    (stamp,) = [
        p
        for p in coco.DATA.glob("detect-*/predictions.json")
        if digest(p) == report["sealed"]
    ]
    with ZipFile(coco.checked(coco.ANNOTATIONS)) as archive:
        data = json.loads(archive.read(coco.MEMBER))
    categories = {r["id"]: r["name"] for r in data["categories"]}
    refs = defaultdict(list)
    for r in data["annotations"]:
        refs[r["image_id"]].append({**r, "label": categories[r["category_id"]]})
    entries = json.loads(coco.INDEX.read_text())["entries"]
    files = json.loads(stamp.read_text())
    require(files.keys() == entries.keys(), "Population")
    records = []
    for name, file_hash in files.items():
        path = stamp.parent / (name + ".json")
        require(digest(path) == file_hash, "Prediction")
        item = entries[name]
        records.append(
            (
                json.loads(path.read_text()),
                refs[int(Path(name).stem)],
                item["width"],
                item["height"],
            )
        )
    return summarize(records, report["micro"])


def transfer():
    report = json.loads(OPEN.read_text())
    pin = report["receipt"]
    stamp = boxes.trial.WORK / "seal"
    require(
        report["sealed"] == digest(stamp)
        and digest(boxes.trial.BOXES) == pin["annotations"]["sha256"]
        and digest(boxes.source.FILES) == pin["dataset"]
        and all(digest(HERE / name) == sha for name, sha in pin["helpers"].items()),
        "Open Images",
    )
    files = json.loads(stamp.read_text())["hashes"]
    keys = [key for key, _ in boxes.trial.trial.population()]
    refs, _, _ = boxes.references(set(keys), pin)
    records = []
    for i, key in enumerate(keys):
        path = stamp.parent / f"{i}.json"
        require(digest(path) == files[str(i)], "Prediction")
        r = json.loads(path.read_text())
        w, h = r["dimensions"]
        targets = []
        for obj in refs[key]:
            x, y, width, height = obj["bbox"]
            targets.append(
                {
                    **obj,
                    "bbox": (x * w, y * h, width * w, height * h),
                    "area": width * height * w * h,
                }
            )
        records.append((r, targets, w, h))
    return summarize(records, report["all"]["raw"]["micro"])


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "script": digest(Path(__file__)),
                "coco": original(),
                "open_images": transfer(),
                "reports": {p.name: digest(p) for p in (COCO, OPEN)},
                "scope": "Post hoc. Only location recall on annotated targets. All COCO validation classes. Open Images restricted to 64 matching class names, group boxes counted once. Unobserved rows are not detector refusals. Missing annotations cannot prove absence.",
            },
            indent=2,
            sort_keys=True,
        )
    )
