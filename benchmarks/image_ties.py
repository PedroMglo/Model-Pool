"""Transfer an object-first ranking to a disjoint subset of the existing COCO archive."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import image_index as trial
import image_index_resume as resume
import image_index_score as original
from check import HERE, digest, require
from horizon_trial import save
from paired import paired

PLAN = HERE / "image-ties-plan.json"
WORK = trial.WORK.parent / "image-ties"
OLD = trial.population
PIN = trial.plan
RANK = original.ranks
EVALUATE = original.evaluate
PRIMARY = "ties"
METHODS = (*original.METHODS, PRIMARY, "ties_positive")


def population():
    index = json.loads(trial.coco.INDEX.read_text())
    ordered = sorted(
        [(k, v["sha256"]) for k, v in index["entries"].items() if v["license"] == 4],
        key=lambda x: x[1],
    )
    require(
        ordered[:256] == OLD() and len({v for _, v in ordered}) == 857,
        "Disjoint image sample",
    )
    return ordered[256:512]


def plan():
    pin = PIN()
    pin["helpers"].update(
        {
            k: digest(HERE / k)
            for k in (
                "image_ties.py",
                "image_index_resume.py",
                "paired.py",
                "horizon_trial.py",
            )
        }
    )
    pin.update(
        scope="Second 256 distinct images by original JPEG SHA256 from the same license 4 population. Disjoint from the previous retrieval index. Known COCO detection set. No independent promotion.",
        method="Reproduce the original five rankings. Primary ties ranks all positive predicted class overlaps by descending Jaccard, then CLIP cosine within ties, then hash. Append zero-overlap CLIP neighbors. Secondary ties_positive omits this fallback. All controls share the two descriptors and case limits. No class annotations or filenames supplied as hints. Same missing reply and query denominators as original.",
        comparison="Mean nDCG@10 vs both specialists, hash, RRF, rerank. First-place annotated overlap and repeat after excluding person. Descriptive paired bootstrap by query, correlated through shared candidates. Report losses as well as recoveries. Count every extraction once. Consumer computes rankings.",
    )
    return pin


def ranks(i, labels, cosines):
    rankings = RANK(i, labels, cosines)
    positions = {v: j for j, v in enumerate(rankings["clip"])}
    positive = sorted(
        rankings["labels"],
        key=lambda j: (
            -original.overlap(labels[i], labels[j]),
            positions.get(j, len(labels)),
            j,
        ),
    )
    matched = set(positive)
    return {
        **rankings,
        PRIMARY: positive + [j for j in rankings["clip"] if j not in matched],
        "ties_positive": positive,
    }


def evaluate(labels, cosines, truth):
    result = EVALUATE(labels, cosines, truth)
    scores = {k: [] for k in METHODS}
    hits = {k: set() for k in METHODS}
    for i, classes in enumerate(truth):
        gain = [
            original.overlap(classes, x) if j != i else 0 for j, x in enumerate(truth)
        ]
        ideal = original.dcg(sorted(gain, reverse=True))
        for k, order in ranks(i, labels, cosines).items():
            scores[k].append(
                original.dcg([gain[j] for j in order[:10]]) / ideal if ideal else 0
            )
            if order and gain[order[0]]:
                hits[k].add(i)
    for k, row in result["methods"].items():
        require(
            len(hits[k]) == row["overlap_hits"]
            and abs(sum(scores[k]) / len(truth) - row["ndcg10"]) < 1e-12,
            "Recount",
        )
        if k != PRIMARY:
            row.update(
                gained_by_primary=len(hits[PRIMARY] - hits[k]),
                lost_by_primary=len(hits[k] - hits[PRIMARY]),
                primary_ndcg=paired(
                    [(i, v, scores[PRIMARY][i]) for i, v in enumerate(scores[k])]
                ),
            )
    any_solo = hits["clip"] | hits["labels"]
    result["exclusive"] = {
        "team": len(hits[PRIMARY] - any_solo),
        "solo": len(any_solo - hits[PRIMARY]),
        "lost_both": len((hits["clip"] & hits["labels"]) - hits[PRIMARY]),
    }
    return result


def score():
    with patch.multiple(original, METHODS=METHODS, ranks=ranks, evaluate=evaluate):
        result = original.score()
    result.pop(
        "max_case"
    )  # Includes replay runtime, so use sealed request times below.
    proof = json.loads((WORK / "seal").read_text())
    batches = [json.loads((WORK / f"{i}.json").read_text()) for i in range(trial.SIZE)]
    require(
        all(
            row[k]["denied"] == (i % 64 == 0)
            and row[k]["parity"] == [True] * (3 if i % 64 == 0 else 0)
            and 0 < row[k]["seconds"] <= trial.POLICY["max_seconds"]
            for i, row in enumerate(batches)
            for k in trial.MODELS
        ),
        "Cost and parity",
    )
    result["max_request_with_setup"] = proof["overhead"] + max(
        row["elapsed"] for row in batches
    )
    result["promotion"] = False
    return result


def main(action):
    with patch.multiple(
        trial,
        population=population,
        plan=plan,
        WORK=WORK,
        PLAN=PLAN,
        extract=resume.extract,
    ):
        if action == "score":
            print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
            return
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            (home / "models").mkdir()
            for name in trial.MODELS.values():
                (home / "models" / name).symlink_to(
                    (HERE.parent / "artifacts/store/models" / name).resolve(strict=True)
                )
            with patch.dict(os.environ, MODEL_POOL_HOME=tmp, XDG_RUNTIME_DIR=tmp):
                if action == "pin":
                    save(PLAN, plan())
                elif action == "run":
                    asyncio.run(trial.run(home, False))
                else:
                    raise SystemExit("pin | run | score")


if __name__ == "__main__":
    main(sys.argv[1])
