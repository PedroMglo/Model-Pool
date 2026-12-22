"""Post-hoc PT similarity controls using the two sealed cosine series."""

import json
from pathlib import Path

from check import HERE, LOCK, digest, require
from pt_similarity import DATA, MODELS, components, pin, rows
from pt_similarity_score import metrics, ranks

SOURCE = HERE / "results/extra-glue-pt.json"


def matched(scores):
    """Compare equal-weight fusion with BOTH singles in exactly the same units."""
    left, right = scores
    require(len(scores[left]) == len(scores[right]) > 0, "Alignment")
    variants = {}
    for scale, transform in [("raw", list), ("rank", ranks)]:
        a, b = [transform(s) for s in scores.values()]
        first, second = f"{scale}_{left}", f"{scale}_{right}"
        variants[first] = a
        variants[second] = b
        variants[f"{first}+{second}"] = [(x + y) / 2 for x, y in zip(a, b, strict=True)]
    return variants


def run():
    report = json.loads(SOURCE.read_text())
    folder = DATA / "trial"
    manifest = folder / "seal.json"
    require(digest(manifest) == report["sealed"], "Seal")
    files = json.loads(manifest.read_text())["files"]
    require(all(digest(folder / k) == v for k, v in files.items()), "Inputs")
    require(
        pin() == report["receipt"] == json.loads((folder / "freeze.json").read_text()),
        "Protocol",
    )
    scores = {}
    for name in MODELS:
        scores[name] = [
            value
            for i in range(report["execution"][name]["batches"])
            for value in json.loads((folder / f"{name}-{i:03}.json").read_text())[
                "scores"
            ]
        ]
        require(len(scores[name]) == 1500, "Incomplete")
    groups = components(list(rows("train")), list(rows("validation")))
    truth = list(rows("validation", True))
    require(len(groups) == len(truth) == 1500, "Population")
    strata = {}
    for label, idx in (
        ("validation", list(range(len(groups)))),
        (
            "without_train_overlap",
            [i for i, (_, seen) in enumerate(groups) if not seen],
        ),
    ):
        subset = matched({k: [v[i] for i in idx] for k, v in scores.items()})
        result = metrics([truth[i] for i in idx], [groups[i][0] for i in idx], subset)
        initial = report["strata"][label]
        require(
            result["pairs"] == initial["pairs"]
            and result["groups"] == initial["groups"],
            "Partition",
        )
        for model in MODELS:
            require(
                result["methods"]["raw_" + model] == initial["methods"][model],
                "Individual control",
            )
        if label == "validation":
            combined = "+".join("rank_" + name for name in MODELS)
            require(
                result["methods"][combined] == initial["methods"]["+".join(MODELS)],
                "Joint control",
            )
        strata[label] = result
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "original": digest(SOURCE),
        "sealed": report["sealed"],
        "scope": "Post-hoc, same labels and same model outputs. Equal arithmetic mean of cosines or mean percentile ranks. Recompute ranks within each stratum before resampling fixed scores. No predictions or model selection.",
        "strata": strata,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, allow_nan=False))
