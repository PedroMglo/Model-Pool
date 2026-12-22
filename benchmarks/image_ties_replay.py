"""Apply the second index rule to the earlier index without repeating missing calls."""

import json
from pathlib import Path
from unittest.mock import patch

import image_ties as study
from check import HERE, digest, require

resume = study.resume
original = study.original
BASE = HERE / "results/image-index.json"


def verify_order(labels, cosines, truth):
    # Independently stable-sort the complete cosine ordering by object overlap.
    for i, query in enumerate(labels):
        available = [j for j, s in enumerate(cosines[i]) if j != i and s is not None]
        available.sort(key=lambda j: -cosines[i][j])
        similarity = {
            j: len(query & labels[j]) / max(1, len(query | labels[j]))
            for j in available
        }
        expected = sorted(available, key=similarity.get, reverse=True)
        if i != resume.STOP:
            require(study.ranks(i, labels, cosines)[study.PRIMARY] == expected, "Order")
        else:
            require(not expected and not query, "Missing descriptors")
    return study.evaluate(labels, cosines, truth)


def score():
    data = json.loads(BASE.read_text())
    plan = json.loads(study.PLAN.read_text())
    require(
        data["continuation"] == digest(resume.RESUME)
        and json.loads(resume.RESUME.read_text()) == resume.receipt()
        and all(v == digest(HERE / k) for k, v in plan["helpers"].items()),
        "Sources",
    )
    with patch.multiple(
        original,
        METHODS=study.METHODS,
        ranks=study.ranks,
        evaluate=verify_order,
        resources=resume.resources,
    ):
        replay = original.score()
    require(
        all(replay[k] == data[k] for k in ("receipt", "sealed", "resources")), "History"
    )
    for track, r in data["scores"].items():
        for k, m in r["methods"].items():
            require(
                all(
                    replay["scores"][track]["methods"][k][key] == v
                    for key, v in m.items()
                ),
                "Historical control",
            )
    return {
        "script": digest(Path(__file__)),
        "source": digest(BASE),
        "design": digest(study.PLAN),
        "scores": replay["scores"],
        "promotion": False,
        "scope": "Post hoc. Same 256 queries, no new descriptors. No complete duration for interrupted historical run.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, allow_nan=False, indent=2))
