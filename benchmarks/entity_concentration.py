"""Post-hoc concentration of added errors, with no text, vocabulary or token IDs."""

import json
from collections import Counter
from pathlib import Path

import multinerd_pt as corpus
import multinerd_trial as trial
from check import HERE, digest, require


def describe(terms):
    ranked = terms.most_common()
    return {
        "occurrences": sum(terms.values()),
        "distinct": len(terms),
        "top_one": ranked[0][1] if ranked else 0,
        "top_five": sum(n for _, n in ranked[:5]),
        "one_character": sum(n for s, n in ranked if len(s) == 1),
        "punctuation_only": sum(
            n for s, n in ranked if not any(c.isalnum() for c in s)
        ),
        "numeric": sum(n for s, n in ranked if s.isnumeric()),
    }


def audit():
    source = HERE / "results/multinerd-pt.json"
    data = json.loads(source.read_text())
    pin = json.loads(trial.PLAN.read_text())
    inventory = json.loads(corpus.SPEC.read_text())
    stamp = trial.WORK / "seal"
    require(
        data["seal"] == digest(stamp)
        and data["plan"] == digest(trial.PLAN)
        and pin["files"] == digest(corpus.SPEC)
        and inventory["adapter"] == digest(HERE / "multinerd_pt.py")
        and all(
            digest(corpus.source(s)) == v["sha256"]
            for s, v in inventory["splits"].items()
        ),
        "Receipt drift",
    )
    past = {t for split in ("train", "val") for t, _ in corpus.examples(split)}

    def predictions():
        for name, sha in sorted(json.loads(stamp.read_text())["files"].items()):
            path = trial.WORK / name
            require(digest(path) == sha, "Chunk drift")
            yield from json.loads(path.read_text())["rows"]

    errors = {k: Counter() for k in corpus.LABELS}
    hits = {k: Counter() for k in corpus.LABELS}
    supported = {k: Counter() for k in corpus.LABELS}
    for (text, truth), row in zip(
        corpus.examples("test", labels=True), predictions(), strict=True
    ):
        if text in past:
            continue
        for group in ("supported_gap", "other_gap"):
            for a, b, k in row["groups"][group]:
                true = (a, b, k) in truth
                target = hits if true else errors
                target[k][text[a:b]] += 1
                if group == "supported_gap" and not true:
                    supported[k][text[a:b]] += 1
    result = {}
    for k in corpus.LABELS:
        counts = data["labels"][k]
        require(
            sum(errors[k].values()) == counts["fill"]["fp"] - counts["model"]["fp"]
            and sum(hits[k].values()) == counts["fill"]["tp"] - counts["model"]["tp"]
            and sum(supported[k].values())
            == counts["supported"]["fp"] - counts["model"]["fp"],
            "Count drift",
        )
        result[k] = {
            "added_errors": describe(errors[k]),
            "recovered": describe(hits[k]),
            "supported_errors": describe(supported[k]),
        }
    return {
        "source": digest(source),
        "scorer": digest(Path(__file__)),
        "labels": result,
        "scope": "Post-hoc breakdown by exact surface form within each label. Counts can overlap. No parameter tuning or promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(audit(), sort_keys=True, indent=2))
