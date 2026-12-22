"""Independently recount the transfer from sealed observations and raw category IDs."""

import csv
import json
import math
from collections import Counter
from pathlib import Path

import open_image_source as source
from check import HERE, digest, require

RESULT = HERE / "results/open-image.json"


def agreement(left, right):
    common = len(left.intersection(right))
    return common / (len(left) + len(right) - common) if common else 0.0


def dcg(items):
    return sum(value / math.log2(rank + 1) for rank, value in enumerate(items[:10], 1))


def count(data, labels, truth, similarities):
    n = len(labels)
    points = Counter()
    hits = Counter()
    costs = Counter()
    short_hits = 0
    for i in range(n):
        candidates = [j for j in range(n) if j != i]
        matches = {j: agreement(labels[i], labels[j]) for j in candidates}
        gains = {j: agreement(truth[i], truth[j]) for j in candidates}
        best = dcg(sorted(gains.values(), reverse=True))
        cos = similarities[i]
        objects = sorted(
            [j for j in candidates if matches[j]], key=matches.get, reverse=True
        )
        clip = sorted(candidates, key=cos.__getitem__, reverse=True)
        team = sorted(clip, key=matches.get, reverse=True)
        for key, order in [("clip", clip), ("labels", objects), ("ties", team)]:
            hits[key] += int(bool(order and gains[order[0]]))
            points[key] += dcg([gains[j] for j in order[:10]]) / best if best else 0
        subset = [(i + j) % n for j in range(1, 17)]
        ranking = sorted(subset, key=lambda j: (matches[j], cos[j]), reverse=True)
        short_hits += int(gains[ranking[0]] > 0)
        counts = Counter(matches[j] for j in subset)
        for k in (1, 3, 10, 16):
            threshold = matches[ranking[k - 1]]
            needed = sum(
                count
                for value, count in counts.items()
                if count > 1 and value >= threshold
            )
            costs[str(k)] += needed + int(needed > 0)
    for name, value in points.items():
        row = data["methods"][name]
        require(
            abs(value / n - row["ndcg10"]) < 1e-12
            and hits[name] == row["overlap_hits"],
            "Ranking mismatch",
        )
    return {"first": hits, "short_first": short_hits, "vectors": costs}


def audit():
    data = json.loads(RESULT.read_text())
    folder = source.ROOT / "predictions"
    proof = json.loads((folder / "seal").read_text())
    require(
        proof["plan"] == digest(HERE / "open-image-plan.json")
        and data["sealed"] == digest(folder / "seal"),
        "Seal",
    )
    files = source.inventory()
    keys = sorted(files["images"], key=files["images"].get)
    labels = []
    vectors = []
    calls = []
    for i in range(len(keys)):
        path = folder / f"{i}.json"
        require(proof["hashes"][str(i)] == digest(path), "Hash")
        r = json.loads(path.read_text())
        calls.append(r)
        labels.append(set(r["detect_objects"]["observed"].get("labels", [])))
        vectors.append(r["embed_image"]["observed"]["vector"])
    for cap, stats in data["resources"].items():
        times = sorted(r[cap]["seconds"] for r in calls)
        require(
            len(times) == stats["n"]
            and math.isclose(sum(times), stats["seconds"])
            and times[math.ceil(0.95 * len(times)) - 1] == stats["p95"]
            and sum(r[cap]["trace"] for r in calls) == stats["traced"]
            and sum("error" not in r[cap]["observed"] for r in calls)
            == stats["successful"],
            "Costs",
        )
    similarities = [
        [
            math.fsum((float(a) * float(b) for a, b in zip(v, w, strict=True)))
            for w in vectors
        ]
        for v in vectors
    ]
    targets = {k: set() for k in keys}
    with (source.ROOT / source.LABELS).open(newline="") as stream:
        lines = csv.reader(stream)
        require(
            next(lines) == ["ImageID", "Source", "LabelName", "Confidence"], "Schema"
        )
        for key, _, mid, value in lines:
            if key in targets and float(value) > 0:
                targets[key].add(mid)
    require(
        sum(len(x) for x in targets.values()) == data["positives"]
        and sum(not x for x in targets.values()) == data["unlabelled"],
        "Human labels",
    )
    report = {
        "adapter": digest(Path(__file__)),
        "source": digest(RESULT),
        "cases": len(keys),
    }
    for view in ("all", "without_person"):
        without = view != "all"
        refs = [targets[k] - ({"/m/01g317"} if without else set()) for k in keys]
        predicted = [x - ({"person"} if without else set()) for x in labels]
        row = count(data["scores"][view], predicted, refs, similarities)
        totals = data["short"][view]["by_query"]["all"]
        require(
            row["short_first"] == totals["ties"]
            and row["vectors"]["1"] == totals["embeddings"],
            "Short list",
        )
        if not without:
            require(
                all(
                    data["short"]["replay"][k]["embeddings"] == v
                    for k, v in row["vectors"].items()
                ),
                "Selective vectors",
            )
        report[view] = row
    return report


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
