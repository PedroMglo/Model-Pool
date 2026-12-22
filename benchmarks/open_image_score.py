"""Read the human positives only after checking every sealed image response."""

import csv
import json
import math
from collections import defaultdict
from unittest.mock import patch

import image_cutoff
import image_cutoff_score
import open_image_source as source
import open_image_trial as trial
from check import HERE, digest, require

study = trial.study


def truth(population):
    with (source.ROOT / source.NAMES).open(newline="") as stream:
        names = {
            r["LabelName"]: r["DisplayName"].lower() for r in csv.DictReader(stream)
        }
    require(
        names["/m/01g317"] == "person" and len(set(names.values())) == len(names),
        "Class map",
    )
    labels = defaultdict(set)
    keys = {k for k, _ in population}
    with (source.ROOT / source.LABELS).open(newline="") as stream:
        for r in csv.DictReader(stream):
            if r["ImageID"] not in keys:
                continue
            require(float(r["Confidence"]) in (0, 1), "Human label")
            if float(r["Confidence"]) == 1:
                labels[r["ImageID"]].add(names[r["LabelName"]])
    return [labels[k] for k, _ in population]


def load():
    pin = json.loads(trial.PLAN.read_text())
    seal = json.loads((trial.WORK / "seal").read_text())
    population = trial.population()
    require(
        seal["plan"] == digest(trial.PLAN)
        and pin["dataset"] == digest(source.FILES)
        and json.loads(source.FILES.read_text()) == source.inventory()
        and pin["partition"] == trial.trial.seal(population)
        and len(population) == pin["population"] == len(seal["hashes"])
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and all(
            digest(HERE.parent / "examples" / k) == v
            for k, v in pin["consumers"].items()
        ),
        "Frozen inputs",
    )
    rows = []
    for i in range(len(population)):
        path = trial.WORK / f"{i}.json"
        require(seal["hashes"][str(i)] == digest(path), "Prediction")
        row = json.loads(path.read_text())
        for cap in trial.trial.MODELS:
            r = row[cap]
            require(
                0 < r["seconds"] <= pin["policy"]["max_seconds"]
                and r["denied"] == (i % 64 == 0)
                and r["parity"] == [True] * (3 if i % 64 == 0 else 0)
                and type(r["trace"]) is bool,
                "Measurement",
            )
        rows.append(row)
    require(
        max(r["elapsed"] for r in rows) + seal["overhead"] <= pin["case_seconds"],
        "Deadline",
    )
    return pin, seal, population, rows


def score():
    pin, seal, population, rows = load()
    observed = [r["embed_image"]["observed"] for r in rows]
    labels = [set(r["detect_objects"]["observed"].get("labels", [])) for r in rows]
    require(len({v["id"] for v in observed if "id" in v}) == 1, "Vector space")
    vectors = [v.get("vector") for v in observed]
    cosines = [
        [
            math.fsum(x * y for x, y in zip(a, b, strict=True)) if a and b else None
            for b in vectors
        ]
        for a in vectors
    ]
    resources = {}
    for cap in trial.trial.MODELS:
        samples = [row[cap] for row in rows]
        resources[cap] = {
            **study.original.resources(samples),
            "traced": sum(r["trace"] for r in samples),
            "unknown_loads": sum(
                r["observed"].get("loads_unknown", False) for r in samples
            ),
        }
    refs = truth(population)
    scores = {}
    short = {}
    with patch.multiple(study.original, METHODS=study.METHODS, ranks=study.ranks):
        for name, drop in [("all", set()), ("without_person", {"person"})]:
            scores[name] = study.evaluate(
                [s - drop for s in labels], cosines, [s - drop for s in refs]
            )
    if all(vectors):
        descriptors = [
            (v["id"], v["vector"], s) for v, s in zip(observed, labels, strict=True)
        ]
        short["replay"] = image_cutoff.replay(descriptors)
        for name, drop in [("all", set()), ("without_person", {"person"})]:
            short[name] = image_cutoff_score.score(descriptors, refs, drop)
        require(
            short["replay"][1]["embeddings"]
            == short["all"]["by_query"]["all"]["embeddings"],
            "Cost",
        )
    return {
        "receipt": pin,
        "sealed": digest(trial.WORK / "seal"),
        "max_request_with_setup": seal["overhead"]
        + max(row["elapsed"] for row in rows),
        "resources": resources,
        "positives": sum(map(len, refs)),
        "unlabelled": sum(not r for r in refs),
        "categories": len(set.union(*refs)),
        "scores": scores,
        "short": short,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
