"""Audit D03's fixed choices and stage ceilings. No fresh retrieval or inference."""

import json
from pathlib import Path
from statistics import fmean

from check import HERE, LOCK, digest, require
from mmlong_rank import DATA, INDEX, PAGES, load_pages, read
from mmlong_score import truth

RANK = HERE / "results/d03-rank.json"


def audit(labels, rows, available, counts):
    gold = 0
    no_answer = 0
    stats = {}
    for (doc, ids), row in zip(labels, rows, strict=True):
        if not ids:
            no_answer += 1
            continue
        targets = {f"{doc}/{i}" for i in ids}
        valid = {f"{doc}/{i}" for i in ids if 1 <= i <= counts[doc]}
        readable = valid & available
        pool = set(row["shortlist"])
        require(pool <= available and len(pool) == 16, "Candidate pages")
        stages = {"valid": valid, "readable": readable, "shortlist": pool}
        stages.update({f"top{k}": set(row["shortlist"][:k]) for k in (1, 3, 8)})
        stages.update({k: set(v) for k, v in row["predictions"].items()})
        gold += len(targets)
        for k, stage in stages.items():
            shared = len(stage & targets)
            item = stats.setdefault(
                k, {"found": 0, "any": 0, "all": 0, "best_f1": [], "best_f1_max3": []}
            )
            item["found"] += shared
            item["any"] += shared > 0
            item["all"] += shared == len(targets)
            # Hypothetical perfect filter on the given set, before and after a three-page cap.
            item["best_f1"].append(2 * shared / (len(targets) + shared))
            capped = min(3, shared)
            item["best_f1_max3"].append(2 * capped / (len(targets) + capped))
    for stage in stats.values():
        for key in ("best_f1", "best_f1_max3"):
            stage[key] = fmean(stage[key])
    return {"references": gold, "unanswerable": no_answer, "stages": stats}


def run():
    report = read(RANK)
    pin = report["receipt"]
    require(
        pin["lock"] == LOCK
        and pin["pages"] == digest(PAGES)
        and pin["inventory"] == digest(INDEX),
        "Source",
    )
    require(
        pin["adapter"] == digest(HERE / "mmlong_rank.py")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Adapter",
    )
    (path,) = [
        p for p in DATA.glob("rank-*/predictions.json") if digest(p) == report["sealed"]
    ]
    require(read(path.parent / "freeze.json") == pin, "Receipt")
    hashes = read(path)
    rows = []
    for i in range(len(hashes)):
        p = path.parent / f"query-{i}.json"
        require(digest(p) == hashes[p.name], "Queries")
        row = read(p)
        require(row["question"] == i, "Order")
        rows.append(row)
    require(len(rows) == 1091, "Population")
    result = audit(truth(), rows, set(load_pages()), read(PAGES)["counts"])
    require(
        result["references"] == report["references"]
        and result["stages"]["shortlist"]["found"] == report["in_shortlist"],
        "Miss accounting",
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "original": digest(RANK),
        "scope": "Post-hoc stage accounting on frozen choices. Hypothetical best F1 retains only relevant pages. Readable means nonempty text. No prediction changes.",
        **result,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
