"""Reconcile sealed R02 predictions. No refitting or new calls to a model."""

import json
import sys
from pathlib import Path

from check import HERE, digest, require
from crossner import (
    DATA,
    DOMAINS,
    INVENTORY,
    dictionary,
    examples,
    inventory,
    measure,
    training,
)

from examples import entity_review

SOURCE = HERE / "results/r02-crossner.json"
DELTA = HERE / "results/r02-delta.json"
PLAN = HERE / "entity-gaps-plan.json"


def plan():
    return {
        "files": {
            str(p.relative_to(HERE.parent)): digest(p)
            for p in (
                SOURCE,
                DELTA,
                INVENTORY,
                HERE / "crossner.py",
                Path(entity_review.__file__).resolve(),
                Path(__file__).resolve(),
            )
        },
        "scope": "Post-hoc attribution. One previously examined English source. No promotion or independent gain.",
        "population": "All five domains. Exclude exact sentences from any training split for primary comparison. Keep repeats within test.",
        "controls": ["model", "dictionary", "joint"],
        "alternatives": {
            "agreement": "Only unambiguous exact matches from both sources",
            "fill": "Keep all model spans and fill every unoccupied dictionary span",
            "supported": "Fill only gaps proposed correctly on at least two distinct training texts of the same domain, without contrary labels or incorrect training proposals",
        },
        "metrics": "Exact span and class. Micro precision, recall and F1, sentence coverage and nonempty exact answers, changes vs model. Count complete answers unique to a team against both individual controls. Report conflicts separately.",
        "cost": "Reuses existing model and dictionary calls. Consumer preparation and review cost excluded. No speed credit.",
    }


def decisions(text, model, lexicon, terms):
    groups = entity_review.review(text, model, lexicon, terms)
    safe = set(groups["supported_gap"])
    return {
        "agreement": set(groups["agreement"]),
        "fill": model | safe | set(groups["other_gap"]),
        "supported": model | safe,
    }, groups


def summarize(rows):
    n = len(rows)
    result = {"sentences": n, "targets": sum(len(r["gold"]) for r in rows)}
    for k in ("dictionary", "model", "joint", "agreement", "fill", "supported"):
        tp = fp = fn = delivered = exact = unique = lost = recovered = added = (
            removed
        ) = 0
        for r in rows:
            p, g, m = r[k], r["gold"], r["model"]
            tp += len(p & g)
            fp += len(p - g)
            fn += len(g - p)
            delivered += bool(p)
            exact += bool(p and p == g)
            unique += bool(p and p == g and m != g and r["dictionary"] != g)
            lost += len((m - p) & g)
            recovered += len((p - m) & g)
            added += len(p - m - g)
            removed += len(m - p - g)
        result[k] = dict(
            measure(tp, fp, fn),
            delivered=delivered,
            exact=exact,
            unique=unique,
            lost=lost,
            recovered=recovered,
            added_false=added,
            removed_false=removed,
        )
    result["proposals"] = {}
    for k in ("agreement", "conflict", "supported_gap", "other_gap"):
        hits = sum(len(set(r["groups"][k]) & r["gold"]) for r in rows)
        total = sum(len(r["groups"][k]) for r in rows)
        result["proposals"][k] = {"correct": hits, "wrong": total - hits}
    result["shared_false"] = sum(
        len((r["model"] & r["dictionary"]) - r["gold"]) for r in rows
    )
    result["both_missed"] = sum(
        len(r["gold"] - r["model"] - r["dictionary"]) for r in rows
    )
    return result


def replay():
    require(json.loads(PLAN.read_text()) == plan(), "Plan changed")
    require(inventory() == json.loads(INVENTORY.read_text()), "Source changed")
    old = json.loads(SOURCE.read_text())
    (sealed,) = [
        p for p in DATA.glob("trial-*/predictions.json") if digest(p) == old["sealed"]
    ]
    require(
        json.loads((sealed.parent / "freeze.json").read_text()) == old["receipt"],
        "Run changed",
    )
    files = json.loads(sealed.read_text())
    train = {text for d in DOMAINS for text, _ in examples(d, "train")}
    all_rows = []
    primary = []
    domains = {}
    for domain in DOMAINS:
        _, vocabulary = training(domain)
        terms = entity_review.supported_terms(
            (t, dictionary(t, vocabulary), spans)
            for t, spans in examples(domain, "train", labels=True)
        )
        test = list(examples(domain, "test", labels=True))
        keep = []
        index = 0
        for name in sorted(k for k in files if k.startswith(domain + "-")):
            p = sealed.parent / name
            require(digest(p) == files[name], "Chunk changed")
            chunk = json.loads(p.read_text())
            require(chunk["domain"] == domain and chunk["start"] == index, "Ordering")
            for m, d, j in zip(
                chunk["model"], chunk["dictionary"], chunk["joint"], strict=True
            ):
                text, gold = test[index]
                index += 1
                model, lexicon, joint = (
                    set(map(tuple, values)) for values in (m, d, j)
                )
                require(
                    lexicon == set(dictionary(text, vocabulary)), "Dictionary drift"
                )
                choices, groups = decisions(text, model, lexicon, terms)
                row = dict(
                    model=model,
                    dictionary=lexicon,
                    joint=joint,
                    gold=set(gold),
                    groups=groups,
                    **choices,
                )
                all_rows.append(row)
                if text not in train:
                    keep.append(row)
        require(index == len(test), "Missing sentences")
        primary.extend(keep)
        domains[domain] = dict(summarize(keep), supported_terms=len(terms))
    control = summarize(all_rows)
    for k, metrics in old["metrics"].items():
        require(
            all(control[k][m] == v for m, v in metrics["micro"].items()),
            "Control drift",
        )
    return {
        "plan": digest(PLAN),
        "all": control,
        "unseen": summarize(primary),
        "domains": domains,
        "promotion": False,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        with PLAN.open("x") as stream:
            print(json.dumps(plan(), indent=2, sort_keys=True), file=stream)
    else:
        require(not sys.argv[1:], "Unexpected arguments")
        print(json.dumps(replay(), indent=2, sort_keys=True, allow_nan=False))
