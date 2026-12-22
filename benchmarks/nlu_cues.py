"""Post hoc replay of missing-intent warnings. No new model execution."""

import json
import sys
import time
from collections import Counter

import nlu_score as score
import nlu_trial as trial
import nlu_vectors as build
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read

from examples.intent_cues import IntentCues, phrases
from model_pool_mcp.qualification import seal

PLAN = HERE / "nlu-cues-plan.json"
SOURCE = HERE / "results/nlu-review.json"
BASES = [trial.PRIMARY, "bm25+e5+mini.quorum", "e5.majority", "mini.majority"]


def plan():
    return {
        "source": digest(SOURCE),
        "plan": digest(trial.PLAN),
        "helpers": {
            k: digest(HERE / k) for k in ("nlu_cues.py", "../examples/intent_cues.py")
        },
        "baseline": BASES,
        "seconds": 900,
        "scope": "Diagnostic after seeing the original mistakes. English NLU++ same folds and previous model results. No promotion or tuning. Per-domain and aggregate, all requests and multi-intent. Recheck original results before measuring.",
        "rule": "Withhold unchanged if the baseline withheld. For each missing label consider words and consecutive pairs or triples found in >=3 support examples with >=80% positive, at least double the prior. Ungated adds all such labels. Guided also requires an example of the label in top 16 from two or more providers. Flagged abstains on a guided warning. Report changes, added true and false labels and exact-set losses at 1,10,50.",
        "criterion": "Guided vs original three-way agreement must recover more exact requests than it spoils in each domain, with no change in proposal count. No automatic decision.",
    }


def compare(cases, base):
    methods = ("original", "ungated", "guided", "flagged")
    quality = {
        m: score.quality([(truth, variants[base][m]) for truth, variants in cases])
        for m in methods
    }
    changes = {}
    for m in methods[1:]:
        c = Counter(
            {
                k: 0
                for k in (
                    "changed",
                    "recovered",
                    "spoiled",
                    "added_true",
                    "added_false",
                    "correct_withheld",
                    "wrong_withheld",
                    "still_wrong",
                )
            }
        )
        for truth, variants in cases:
            a, b = variants[base]["original"], variants[base][m]
            if a == b:
                continue
            require(a and (not b if m == "flagged" else set(a) < set(b)), "Extension")
            c["changed"] += 1
            added = set(b) - set(a)
            c["added_true"] += len(added.intersection(truth))
            c["added_false"] += len(added.difference(truth))
            if not b:
                c["correct_withheld" if a == truth else "wrong_withheld"] += 1
            elif b == truth:
                c["recovered"] += 1
            elif a == truth:
                c["spoiled"] += 1
            else:
                c["still_wrong"] += 1
        require(
            quality[m]["exact"] - quality["original"]["exact"]
            == c["recovered"] - c["spoiled"] - c["correct_withheld"],
            "Changes",
        )
        changes[m] = dict(c)
    return {"quality": quality, "changes": changes}


def variants(index, text, pools, original):
    clues = index.evidence(text)
    for tag, r in clues.items():
        ids = r["positions"]
        require(
            sum(tag in index.voter.support[i] for i in ids) == r["positive"]
            and r["phrase"] in phrases(text),
            "Evidence",
        )
    out = {}
    for base in BASES:
        prior = original[base]
        extra = index.additions(text, prior, pools)
        ungated = tuple(sorted(set(prior) | set(clues))) if prior else ()
        guided = tuple(sorted(set(prior) | set(extra)))
        require(
            set(guided) <= set(ungated)
            and all(len(r["providers"]) >= 2 for r in extra.values()),
            "Sources",
        )
        out[base] = {
            "original": prior,
            "ungated": ungated,
            "guided": guided,
            "flagged": () if extra else prior,
        }
    return out


def report():
    start = time.monotonic()
    require(plan() == read(PLAN) and score.report() == read(SOURCE), "Source replay")
    rows = build.rows()
    predictions = {}
    for domain, f in trial.FOLDS:
        test, _, docs, voter, _ = trial.partition(rows, domain, f)
        idx = IntentCues(docs, voter.support)
        received = read(trial.ROOT / f"{domain}-{f}")["results"]
        for k in test:
            r = received[k]
            votes = voter.compare(r["single"], r["teams"])
            predictions[k] = variants(idx, rows[k][-1], r["single"], votes)
    require(set(rows) == set(predictions), "Missing requests")
    truth = {
        k: v
        for domain in build.SIZES
        for k, v in trial.annotations(domain, range(20)).items()
    }
    output = {}
    for d in [*build.SIZES, "pooled"]:
        output[d] = {}
        for name in ("all", "multiple"):
            cases = [
                (truth[k], predictions[k])
                for k in rows
                if (d == "pooled" or rows[k][0] == d)
                and (name == "all" or len(truth[k]) > 1)
            ]
            data = {b: compare(cases, b) for b in BASES}
            for base, stats in data.items():
                q = stats["quality"]
                require(
                    q["original"] == read(SOURCE)["results"][d]["views"][name][base]
                    and q["original"]["proposed"]
                    == q["guided"]["proposed"]
                    == q["ungated"]["proposed"],
                    "Reference",
                )
            output[d][name] = data
    require(time.monotonic() - start <= 900 and plan() == read(PLAN), "Budget")
    differences = [
        output[d]["all"][trial.PRIMARY]["changes"]["guided"] for d in build.SIZES
    ]
    return {
        "plan": digest(PLAN),
        "predictions": seal(predictions),
        "results": output,
        "diagnostic_gain": all(c["recovered"] > c["spoiled"] for c in differences),
        "promotion": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        save(PLAN, plan())
    elif not sys.argv[1:]:
        print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
    else:
        raise SystemExit(2)
