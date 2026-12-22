"""Recompute the sealed rankings, then measure whole requests and their parts."""

import json
import time
from collections import Counter

import nlu_trial as trial
import nlu_vectors as build
from check import digest, require
from faquad_score import times
from paired import interval
from squad_context import read
from title_rank import checked

from model_pool_mcp.contracts import RankFusion
from model_pool_mcp.qualification import seal
from model_pool_mcp.rank_fusion import combine

CONTROLS = [
    f"{k}.{rule}"
    for k in trial.SINGLES
    for rule in ("majority", "unanimous", "nearest")
]
ABLATIONS = [arm + ".agreement" for arm, v in trial.TEAMS.items() if len(v) == 2]


def inspect():
    trial.check()
    stamp = read(trial.ROOT / "seal")
    require(
        stamp["plan"] == digest(trial.PLAN)
        and stamp["build"] == digest(build.WORK / "seal")
        and 0 < stamp["seconds"] <= trial.SECONDS,
        "Seal",
    )
    rows = build.rows()
    positions = {k: i for i, k in enumerate(rows)}
    embeddings, costs = trial.matrices()
    ballots = {}
    pools = {}
    splits = {}
    samples = {name: [] for name in trial.TEAMS}
    elapsed = Counter()
    for domain, f in trial.FOLDS:
        name = f"{domain}-{f}"
        saved = checked(trial.ROOT / name, stamp["hashes"][name])
        test, keep, docs, voter, stats = trial.partition(rows, domain, f)
        singles, _ = trial.search(rows, positions, embeddings, test, keep, docs)
        require(
            saved["support"] == seal(keep)
            and saved["partition"] == stats
            and set(saved["results"]) == set(test)
            and set(saved["seconds"]) == set(trial.SINGLES)
            and all(0 < t < stamp["seconds"] for t in saved["seconds"].values()),
            "Coverage",
        )
        elapsed.update(saved["seconds"])
        splits[name] = stats
        for i, k in enumerate(test):
            item = saved["results"][k]
            key = seal([saved["support"], k, rows[k][-1]])
            require(
                singles[k] == item["single"]
                and k not in ballots
                and set(item["audit"]) == set(trial.TEAMS),
                "Query",
            )
            for arm, group in trial.TEAMS.items():
                req, target = trial.fusion(singles[k], group, len(keep), key)
                expected = combine(RankFusion(**req["inputs"]["rank_fusion"]))
                audit = item["audit"][arm]
                require(
                    target == item["teams"][arm]
                    and audit["trace"] == seal([req, expected])
                    and audit["edge"] is (i in (0, len(test) - 1))
                    and 0 < audit["seconds"] < 60,
                    "Transport",
                )
                samples[arm].append(
                    {"seconds": audit["seconds"], "peak": 0, "loads": 0}
                )
            votes = voter.compare(singles[k], item["teams"])
            require({m: list(v) for m, v in votes.items()} == item["votes"], "Votes")
            ballots[k] = votes
            pools[k] = {
                name: [voter.support[j] for j in rank]
                for name, rank in (singles[k] | item["teams"]).items()
            }
    require(
        set(ballots) == set(rows) and set(splits) == set(stamp["hashes"]),
        "Missing receipts",
    )
    usage = {
        "embedding": costs,
        "ranking_seconds": stamp["seconds"],
        "lookup_seconds": dict(elapsed),
        "fusion": {k: {"n": len(v), **times(v)} for k, v in samples.items()},
    }
    require(
        sum(elapsed.values()) + sum(r["seconds"] for r in usage["fusion"].values())
        <= stamp["seconds"],
        "Elapsed",
    )
    return rows, ballots, splits, usage, pools


def diagnose(keys, truth, ballots, pools):
    """Reference-only ceilings after prediction. Never select a candidate with gold."""
    offered = Counter()
    errors = Counter()
    for k in keys:
        target = set(truth[k])
        if not target:
            continue
        rankings = pools[k]
        for depth in (3, 8, 16):
            by_source = {
                name: entries[:depth]
                for name, entries in rankings.items()
                if depth <= 8 or name in trial.SINGLES
            }
            by_source["union"] = [s for name in trial.SINGLES for s in by_source[name]]
            for name, entries in by_source.items():
                tag = f"{name}@{depth}"
                offered[tag + ".whole"] += truth[k] in entries
                offered[tag + ".parts"] += target <= set().union(*entries)
                if name == "union" and depth == 3:
                    hits = set().union(*entries)
        candidate = set(ballots[k][trial.PRIMARY])
        status = outcome(target, candidate)
        if status == "exact":
            errors["exact"] += 1
        elif not target <= hits:
            errors[status + ".incomplete_pool"] += 1
        else:
            errors[status + ".complete_pool"] += 1
    return {"available": dict(offered), "primary": dict(errors)}


def outcome(gold, proposal):
    if not proposal:
        return "miss" if gold else "withheld"
    if gold == proposal:
        return "exact"
    return "wrong"


def loss(state, price):
    return price if state == "wrong" else int(state == "miss")


def fraction(a, b):
    return a / b if b else None


def quality(records):
    counts = Counter()
    tp = fp = fn = 0
    for truth, proposal in records:
        a, b = set(truth), set(proposal)
        state = outcome(a, b)
        counts[state] += 1
        counts["partial"] += int(state == "wrong" and bool(a & b))
        counts["subset"] += int(bool(b) and b < a)
        counts["spurious_only"] += int(bool(a) and a < b)
        counts["false_on_empty"] += int(not a and bool(b))
        tp += len(a & b)
        fp += len(b - a)
        fn += len(a - b)
    n = len(records)
    accepted = counts["exact"] + counts["wrong"]
    supported = sum(bool(a) for a, _ in records)
    precision = fraction(counts["exact"], accepted)
    coverage = fraction(accepted, n)
    losses = {
        str(price): counts["miss"] + price * counts["wrong"] for price in (1, 10, 50)
    }
    return {
        "n": n,
        "supported": supported,
        "proposed": accepted,
        **{
            k: counts[k]
            for k in (
                "exact",
                "wrong",
                "miss",
                "withheld",
                "false_on_empty",
                "partial",
                "subset",
                "spurious_only",
            )
        },
        "precision": precision,
        "coverage": coverage,
        "loss": losses,
        "parts": {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "precision": fraction(tp, tp + fp),
            "recall": fraction(tp, tp + fn),
            "f1": fraction(2 * tp, 2 * tp + fp + fn),
        },
        "eligible": bool(
            precision is not None
            and precision >= 0.98
            and coverage >= 0.30
            and losses["10"] < supported
        ),
    }


def units(rows):
    # Join paired test folds transitively when normalized text repeats.
    owner = {}
    labels = {k: (domain, i // 2) for k, (domain, i, _, _) in rows.items()}
    roots = {g: g for g in labels.values()}
    for k, (_, _, _, text) in rows.items():
        key = trial.normalize(text)
        a, b = roots[labels[k]], roots[owner.setdefault(key, labels[k])]
        if a != b:
            roots = {g: (min(a, b) if v in (a, b) else v) for g, v in roots.items()}
    return {k: roots[g] for k, g in labels.items()}


def contrast(keys, groups, truth, ballots, control, candidate):
    changes = Counter()
    values = []
    for k in keys:
        a, b = (outcome(truth[k], ballots[k][m]) for m in (control, candidate))
        changes[a + "-" + b] += 1
        values.append((groups[k], loss(a, 10) - loss(b, 10), 1))
    ci = interval(values)
    return {
        "changes": dict(changes),
        "saving": sum(r[1] for r in values),
        "units": len({r[0] for r in values}),
        "per_query_95": ci,
        "positive": bool(ci and ci[0] > 0),
    }


def summarize(rows, truth, ballots, pools):
    require(set(rows) == set(truth) == set(ballots) and rows, "Universe")
    arms = sorted(next(iter(ballots.values())))
    results = {}
    for domain in [*build.SIZES, "pooled"]:
        keys = [k for k in rows if domain == "pooled" or rows[k][0] == domain]
        groups = units({k: rows[k] for k in keys})
        sections = {}
        examples = {}
        for label, subset in [
            ("all", keys),
            ("multiple", [k for k in keys if len(truth[k]) > 1]),
            ("single", [k for k in keys if len(truth[k]) == 1]),
            ("empty", [k for k in keys if not truth[k]]),
        ]:
            sections[label] = {
                arm: quality([(truth[k], ballots[k][arm]) for k in subset])
                for arm in arms
            }
            if label in ("multiple", "all"):
                examples[label] = diagnose(subset, truth, ballots, pools)
                require(
                    sum(examples[label]["primary"].values())
                    == sections[label][trial.PRIMARY]["supported"],
                    "Diagnostic coverage",
                )
        all_scores = sections["all"]
        primary = trial.PRIMARY
        paired = {
            arm: contrast(keys, groups, truth, ballots, arm, primary)
            for arm in CONTROLS + ABLATIONS
        }
        for arm, c in paired.items():
            require(
                c["saving"]
                == all_scores[arm]["loss"]["10"] - all_scores[primary]["loss"]["10"],
                "Loss",
            )
        passed = all_scores[primary]["eligible"] and all(
            paired[k]["positive"] for k in CONTROLS
        )
        results[domain] = {
            "views": sections,
            "paired": paired,
            "diagnostic": examples,
            "passed": passed,
            "qualified_controls": [k for k in CONTROLS if all_scores[k]["eligible"]],
        }
    return results


def report():
    start = time.monotonic()
    rows, ballots, splits, usage, pools = inspect()
    truth = {
        k: v
        for domain in build.SIZES
        for k, v in trial.annotations(domain, range(20)).items()
    }
    results = summarize(rows, truth, ballots, pools)
    require(time.monotonic() - start <= trial.SECONDS, "Scoring budget")
    return {
        "plan": digest(trial.PLAN),
        "build": digest(build.PLAN),
        "seal": digest(trial.ROOT / "seal"),
        "partition": splits,
        "costs": usage,
        "results": results,
        "primary": trial.PRIMARY,
        "passed": all(results[d]["passed"] for d in build.SIZES),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
