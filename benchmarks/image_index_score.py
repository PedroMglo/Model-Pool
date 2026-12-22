"""Evaluate the fixed image index against annotated class overlap after sealing."""

import json
import math
import time
from collections import Counter, defaultdict
from statistics import median
from zipfile import ZipFile

import coco_inventory as coco
import image_index as trial
from check import digest, require

METHODS = ("hash", "clip", "labels", "rrf", "rerank")


def overlap(left, right):
    return len(left & right) / max(1, len(left | right))


def ranks(i, labels, cosines):
    candidates = [j for j in range(len(labels)) if j != i]
    predicted = {j: overlap(labels[i], labels[j]) for j in candidates}
    neighbors = [j for j in candidates if cosines[i][j] is not None]
    clip = sorted(neighbors, key=lambda j: -cosines[i][j])
    objects = sorted(
        (j for j in candidates if predicted[j] > 0), key=lambda j: -predicted[j]
    )
    score = Counter()
    for ranking in (clip, objects):
        for pos, j in enumerate(ranking, 1):
            score[j] += 1 / (60 + pos)
    fused = sorted(score, key=lambda j: (-score[j], j))
    top = sorted(clip[:10], key=lambda j: -predicted[j])
    return {
        "hash": candidates,
        "clip": clip,
        "labels": objects,
        "rrf": fused,
        "rerank": top,
    }


def dcg(gains):
    return math.fsum(g / math.log2(i + 2) for i, g in enumerate(gains[:10]))


def evaluate(labels, cosines, truth):
    hits = {k: set() for k in METHODS}
    top = Counter()
    jaccard = Counter()
    gain = Counter()
    matched = 0
    wins = {k: Counter() for k in ("rrf", "rerank")}
    for i, classes in enumerate(truth):
        relevance = [
            overlap(classes, other) if j != i else 0 for j, other in enumerate(truth)
        ]
        ideal = dcg(sorted(relevance, reverse=True))
        matched += int(ideal > 0)
        scores = {}
        for method, ranking in ranks(i, labels, cosines).items():
            require(
                i not in ranking and len(ranking) == len(set(ranking)),
                "Self or repeated match",
            )
            scores[method] = (
                dcg([relevance[j] for j in ranking[:10]]) / ideal if ideal else 0
            )
            gain[method] += scores[method]
            if ranking:
                top[method] += 1
                best = relevance[ranking[0]]
                jaccard[method] += best
                if best:
                    hits[method].add(i)
        for method, counter in wins.items():
            diff = scores[method] - scores["clip"]
            counter["better" if diff > 0 else "worse" if diff < 0 else "equal"] += 1
    n = len(labels)
    return {
        "queries": n,
        "no_relevant": n - matched,
        "against_clip": wins,
        "methods": {
            k: {
                "ndcg10": gain[k] / n,
                "conditional_ndcg10": gain[k] / matched if matched else None,
                "first_jaccard": jaccard[k] / n,
                "answered": top[k],
                "overlap_hits": len(hits[k]),
                "precision": len(hits[k]) / top[k] if top[k] else None,
                "gained": len(hits[k] - hits["clip"]),
                "lost": len(hits["clip"] - hits[k]),
                "shared_errors": n - len(hits["clip"] | hits[k]),
            }
            for k in METHODS
        },
    }


def resources(measurements):
    times = sorted(r["seconds"] for r in measurements)
    errors = Counter(
        r["observed"]["error"] for r in measurements if "error" in r["observed"]
    )
    return {
        "n": len(times),
        "errors": errors,
        "successful": len(times) - sum(errors.values()),
        "p50": median(times),
        "p95": times[math.ceil(0.95 * len(times)) - 1],
        "max": max(times),
        "seconds": sum(times),
        "peak": max(r["peak"] for r in measurements),
        "denied": sum(r["denied"] for r in measurements),
        "parity": [
            sum(col)
            for col in zip(
                *(r["parity"] for r in measurements if r["denied"]), strict=True
            )
        ],
    }


def score():
    start = time.monotonic()
    work = trial.WORK
    proof = json.loads((work / "seal").read_text())
    pin = json.loads(trial.PLAN.read_text())
    require(
        proof["plan"] == digest(trial.PLAN)
        and pin["partition"] == trial.seal(trial.population())
        and pin["dataset"] == digest(coco.INDEX)
        and all(digest(trial.HERE / k) == v for k, v in pin["helpers"].items()),
        "Frozen plan",
    )
    require(len(proof["hashes"]) == pin["population"], "Population")
    rows = []
    for i in range(pin["population"]):
        path = work / f"{i}.json"
        require(proof["hashes"][str(i)] == digest(path), "Prediction")
        rows.append(json.loads(path.read_text()))
    images = [r["embed_image"]["observed"] for r in rows]
    require(len({v["id"] for v in images if "id" in v}) == 1, "Mixed representations")
    vectors = [v.get("vector") for v in images]
    categories = [set(r["detect_objects"]["observed"].get("labels", [])) for r in rows]
    cosines = [
        [
            math.fsum(x * y for x, y in zip(a, b, strict=True)) if a and b else None
            for b in vectors
        ]
        for a in vectors
    ]
    with ZipFile(coco.checked(coco.ANNOTATIONS)) as archive:
        raw = archive.read(coco.MEMBER)
    require(
        trial.hashlib.sha256(raw).hexdigest()
        == json.loads(coco.INDEX.read_text())["member_sha256"],
        "Annotation identity",
    )
    instances = json.loads(raw)
    names = {c["id"]: c["name"] for c in instances["categories"]}
    truth = defaultdict(set)
    for r in instances["annotations"]:
        truth[r["image_id"]].add(names[r["category_id"]])
    refs = [truth[int(name[:-4])] for name, _ in trial.population()]
    reports = {
        "all": evaluate(categories, cosines, refs),
        "without_person": evaluate(
            [s - {"person"} for s in categories],
            cosines,
            [s - {"person"} for s in refs],
        ),
    }
    stats = {k: resources([row[k] for row in rows]) for k in trial.MODELS}
    longest = (
        proof["overhead"]
        + max(row["elapsed"] for row in rows)
        + time.monotonic()
        - start
    )
    require(longest < pin["case_seconds"], "Deadline")
    return {
        "receipt": pin,
        "sealed": digest(work / "seal"),
        "max_case": longest,
        "resources": stats,
        "scores": reports,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
