"""Recount first choices for the 16-candidate diagnostic using sealed descriptors."""

import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from zipfile import ZipFile

import image_cutoff as probe
from check import HERE, digest, require

study = probe.study
trial = probe.trial
coco = trial.coco


def annotations():
    pin = json.loads(study.PLAN.read_text())
    require(
        pin["dataset"] == digest(coco.INDEX)
        and pin["partition"] == trial.seal(study.population()),
        "Index",
    )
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
    return [truth[int(name[:-4])] for name, _ in study.population()]


def score(descriptors, truth, exclude):
    n = len(descriptors)
    stats = defaultdict(Counter)
    matches = defaultdict(set)
    for i in range(n):
        pos = [(i + j) % n for j in range(17)]
        labels = [descriptors[j][2] - exclude for j in pos]
        vectors = [descriptors[j][1] for j in pos]
        cosines = [
            [
                math.fsum(a * b for a, b in zip(vectors[0], v, strict=True))
                for v in vectors
            ]
        ]
        ranks = study.ranks(0, labels, cosines)
        groups = probe.client.groups(labels, 1)
        need = probe.client.needed(groups)
        prefix = probe.client.resolve(
            groups, {j: descriptors[pos[j]][:2] for j in need}, 1
        )
        require(prefix == ranks["ties"][:1], "Top match")
        segment = "unique" if not need else "tie" if ranks["labels"] else "empty"
        relevant = {j for j in range(1, 17) if (truth[i] & truth[pos[j]]) - exclude}
        ranks["labels_fill"] = ranks["labels"] or ranks["hash"]
        for key in ["all", segment]:
            row = stats[key]
            row["n"] += 1
            row["no_relevant"] += int(not relevant)
            row["embeddings"] += len(need)
            for name in ["clip", "labels", "labels_fill", "rrf", "ties", "hash"]:
                row[name + "_answered"] += bool(ranks[name])
                if ranks[name] and ranks[name][0] in relevant:
                    row[name] += 1
                    if key == "all":
                        matches[name].add(i)
    delta = {}
    for method in ["labels", "labels_fill", "clip", "rrf"]:
        delta[method] = {
            "gain": len(matches["ties"] - matches[method]),
            "loss": len(matches[method] - matches["ties"]),
        }
    return {
        "by_query": stats,
        "change": delta,
        "exclusive": len(matches["ties"] - matches["clip"] - matches["labels"]),
    }


def main():
    report = HERE / "results/image-cutoff.json"
    previous = json.loads(report.read_text())
    require(
        all(digest(HERE.parent / k) == v for k, v in previous["files"].items()),
        "Implementation",
    )
    descriptors = probe.baseline.replay()
    require(
        json.loads(json.dumps(probe.replay(descriptors))) == previous["replay"],
        "Budget replay",
    )
    truth = annotations()
    full = score(descriptors, truth, set())
    require(
        full["by_query"]["all"]["embeddings"] == previous["replay"]["1"]["embeddings"],
        "Embedding count",
    )
    result = {
        "diagnostic": digest(report),
        "adapter": digest(Path(__file__)),
        "scope": "Post hoc. Positive overlap of annotated classes at position one. Labels abstains on no overlap. Labels_fill uses first input instead. Empty denotes no positive predicted overlap among the candidates.",
        "all": full,
        "without_person": score(descriptors, truth, {"person"}),
        "promotion": False,
    }
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
