"""Recount first-position hits against both image specialists on the frozen M02 index."""

import json
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import image_index_resume as resume
import image_index_score as original
from check import HERE, digest, require

BASE = HERE / "results/image-index.json"
TEAMS = ("rrf", "rerank")


def compare(wins, method):
    a, z = wins["clip"], wins["labels"]
    hit = wins[method]
    return Counter(
        queries=1,
        hit=int(hit),
        clip=int(a),
        labels=int(z),
        added_vs_both=int(hit and not (a or z)),
        added_vs_both_and_hash=int(hit and not (a or z or wins["hash"])),
        failed_despite_solo=int(not hit and (a or z)),
        failed_despite_both=int(not hit and a and z),
        all_missed=int(not (hit or a or z)),
        gained_vs_labels=int(hit and not z),
        lost_vs_labels=int(z and not hit),
        gained_vs_clip=int(hit and not a),
        lost_vs_clip=int(a and not hit),
    )


def count(labels, cosines, truth):
    results = {k: Counter() for k in TEAMS}
    for i, classes in enumerate(truth):
        orders = original.ranks(i, labels, cosines)
        wins = {
            k: bool(order and classes & truth[order[0]]) for k, order in orders.items()
        }
        gains = [
            original.overlap(classes, x) if j != i else 0 for j, x in enumerate(truth)
        ]
        ideal = original.dcg(sorted(gains, reverse=True))
        quality = {
            k: original.dcg([gains[j] for j in order[:10]]) / ideal if ideal else 0
            for k, order in orders.items()
        }
        for name, totals in results.items():
            totals.update(compare(wins, name))
            totals.update(
                above_best=int(quality[name] > max(quality["clip"], quality["labels"])),
                below_both=int(quality[name] < min(quality["clip"], quality["labels"])),
                below_best=int(quality[name] < max(quality["clip"], quality["labels"])),
            )
    return results


def score():
    data = json.loads(BASE.read_text())
    require(
        data["continuation"] == digest(resume.RESUME)
        and json.loads(resume.RESUME.read_text()) == resume.receipt(),
        "Interruption",
    )
    saved = original.evaluate
    results = []

    def evaluate(*args):
        results.append(count(*args))
        return saved(*args)

    with patch.multiple(original, evaluate=evaluate, resources=resume.resources):
        replay = original.score()
    require(
        all(v == data[k] for k, v in replay.items() if k != "max_case"),
        "Published score",
    )
    tracks = dict(zip(("all", "without_person"), results, strict=True))
    for k, track in tracks.items():
        ref = data["scores"][k]["methods"]
        for name, r in track.items():
            require(
                r["hit"] == ref[name]["overlap_hits"]
                and all(r[m] == ref[m]["overlap_hits"] for m in ("clip", "labels"))
                and r["gained_vs_clip"] == ref[name]["gained"]
                and r["lost_vs_clip"] == ref[name]["lost"],
                "Paired totals",
            )
    return {
        "source": digest(BASE),
        "adapter": digest(Path(__file__)),
        "results": tracks,
        "promotion": False,
        "scope": "Secondary replay on stored M02 outputs. Missing replies count as misses, including index 32. First hit means at least one annotated category in common. Above and below refer to nDCG@10. No new inference or timing.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, sort_keys=True, allow_nan=False))
