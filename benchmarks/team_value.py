"""What additional value did a second encoder offer under the same request limits?"""

import json
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import ledger
import promotion_review as review
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import compare

SINGLES = ("e5-small", "paraphrase-minilm")
STUDIES = (
    "cascade",
    "assignment",
    "link-cost",
    "adaptive",
    "distractors",
    "overlap",
    "certainty",
    "belebele",
)


def sources():
    result = {}
    for name in STUDIES:
        data = ledger.read(HERE / "results" / (name + ".json"))
        if name == "belebele":
            groups = {
                "belebele": {
                    "defer_all": data["results"]["partial"]["methods"]["lexical"][
                        "available"
                    ]
                }
            }
        else:
            groups = data["partial" if name in ("overlap", "certainty") else "results"]
        for origin, case in groups.items():
            require(origin not in result, "Repeated origin")
            result[origin] = (name, case.get("defer_all"))
    return result


def detail(row):
    d = row.decisions
    return {
        "record": row.key,
        "score": row.score,
        "precision": d.precision,
        "accepted": d.accepted,
        "correct": d.correct,
        "coverage": d.accepted / row.cases,
        "seconds": row.resources.total_ms / 1000,
        "ms_per_correct": row.summary()["ms_per_correct"],
        "blockers": row.blockers(),
    }


def evaluate(group, study, defer, lexical):
    models = {r.configuration: r for r in group}
    sample = group[0]
    require(
        len(models) == len(group) and all(k in models for k in SINGLES),
        "Unmatched methods",
    )
    require(
        all(
            r.decisions
            and not r.decisions.failures
            and r.resources
            and r.resources.total_ms
            and r.score is not None
            and r.cases == r.scope.eligible
            for r in group
        ),
        "Incomplete group",
    )
    require(
        sample.metric in ("link_f1", "loss_per_source_10")
        and (defer is None) == (sample.metric == "link_f1"),
        "Cost metric",
    )
    direction = 1 if sample.direction == "max" else -1

    def best(names):
        return min(
            names,
            key=lambda k: (
                -direction * models[k].score,
                models[k].resources.total_ms,
                k,
            ),
            default=None,
        )

    single = best(SINGLES)
    team = best(k for k in models if k not in SINGLES)
    clean = best(k for k, r in models.items() if k not in SINGLES and not r.blockers())
    control = models[single]
    require(team and lexical.score is not None, "Alternatives")
    deferred = defer / sample.cases if defer is not None else 0

    def delta(k):
        row = models[k]
        gain = compare(control, row)
        return {
            "gain": gain,
            "vs_lexical": direction * (row.score - lexical.score),
            "vs_defer": direction * (row.score - deferred),
            "seconds_ratio": row.resources.total_ms / control.resources.total_ms,
            "net_correct": row.decisions.correct - control.decisions.correct,
            "net_wrong": (row.decisions.accepted - row.decisions.correct)
            - (control.decisions.accepted - control.decisions.correct),
            "beats_controls": gain > 0
            and direction * (row.score - lexical.score) > 0
            and direction * (row.score - deferred) > 0,
        }

    contrasts = {k: delta(k) for k in sorted(models) if k not in SINGLES}
    return {
        "origin": sample.scope.origin,
        "study": study,
        "metric": sample.metric,
        "n": sample.cases,
        "methods": {k: detail(v) for k, v in sorted(models.items())},
        "defer": deferred,
        "lexical": lexical.score,
        "reference": lexical.key,
        "single": single,
        "team": team,
        "audited_team": clean,
        "audited_single": best(k for k in SINGLES if not models[k].blockers()),
        "contrasts": contrasts,
    }


def totals(cases):
    stats = Counter()
    ratios = []
    fixed = defaultdict(Counter)
    for case in cases:
        stats["groups"] += 1
        team = case["team"]
        clean = case["audited_team"]
        stats["single_pass"] += case["audited_single"] is not None
        stats["team_pass"] += clean is not None
        stats["only_team_pass"] += bool(clean and not case["audited_single"])
        for k, r in case["contrasts"].items():
            eligible = not case["methods"][k]["blockers"]
            fixed[k]["measured"] += 1
            fixed[k]["passes"] += eligible
            fixed[k]["better"] += r["gain"] > 0
            fixed[k]["passes_and_beats_controls"] += eligible and r["beats_controls"]
            fixed[k]["faster"] += r["seconds_ratio"] < 1
        row = case["contrasts"][team]
        stats["better"] += row["gain"] > 0
        stats["tie"] += row["gain"] == 0
        stats["worse"] += row["gain"] < 0
        stats["upper_bound"] += row["beats_controls"]
        if clean is not None and case["contrasts"][clean]["beats_controls"]:
            stats["passes_and_beats_controls"] += 1
            ratio = case["contrasts"][clean]["seconds_ratio"]
            ratios.append(ratio)
            stats["no_slower"] += ratio <= 1
    return {
        "counts": dict(stats),
        "median_time_ratio_when_audited_and_better": median(ratios) if ratios else None,
        "by_method": {k: dict(v) for k, v in sorted(fixed.items())},
    }


def nominate(training, *, strict):
    """No held-out scores, coverage, audit outcomes or timing enter this choice."""
    if len(training) < 2:
        return None
    require(
        len({r["origin"] for r in training}) == len(training)
        and len({(r["study"], r["metric"]) for r in training}) == 1,
        "Mixed training groups",
    )
    candidates = set.intersection(*(set(r["contrasts"]) for r in training))
    ranks = []
    for k in sorted(candidates):
        if any(r["methods"][k]["blockers"] for r in training):
            continue
        contrasts = [r["contrasts"][k] for r in training]
        if strict and not all(c["beats_controls"] for c in contrasts):
            continue
        ranks.append(
            (
                -sum(c["gain"] for c in contrasts),
                sum(c["seconds_ratio"] for c in contrasts),
                k,
            )
        )
    return min(ranks)[2] if ranks else None


def replay(cases, *, strict):
    stats = Counter()
    folds = []
    for test in cases:
        train = [
            r
            for r in cases
            if r["study"] == test["study"] and r["origin"] != test["origin"]
        ]
        name = nominate(train, strict=strict)
        fold = {
            "origin": test["origin"],
            "study": test["study"],
            "from": [r["origin"] for r in train],
            "choice": name,
        }
        if name is None:
            status = "insufficient_peers" if len(train) < 2 else "defer"
        else:
            contrast = test["contrasts"][name]
            row = test["methods"][name]
            status = (
                "blocked"
                if row["blockers"]
                else "gain"
                if contrast["beats_controls"]
                else "no_gain"
            )
            fold.update(
                precision=row["precision"],
                coverage=row["coverage"],
                blockers=row["blockers"],
                **contrast,
            )
        stats[status] += 1
        folds.append({**fold, "status": status})
    return {"counts": dict(stats), "folds": folds}


def score():
    data = ledger.build()
    require(ledger.index(data) == ledger.read(ledger.INDEX), "Index")
    reports = sources()
    groups = defaultdict(list)
    refs = {}
    for r in data:
        if (
            r.scope.capability != "align"
            or r.scope.split != "evaluation"
            or r.scope.origin not in reports
        ):
            continue
        if r.scope.channel == "analyze":
            groups[review.match_key(r)].append(r)
        if r.scope.channel == "reference" and r.configuration == "lexical":
            require(r.scope.origin not in refs, "Duplicate reference")
            refs[r.scope.origin] = r
    result = {}
    for group in groups.values():
        origin = group[0].scope.origin
        require(
            origin not in result and set(SINGLES) <= {r.configuration for r in group},
            "Unexpected group",
        )
        reference = refs[origin]
        check = review.reference_audit([reference], group)
        require(all(r["comparisons"] for r in check), "Reference population")
        result[origin] = evaluate(group, *reports[origin], reference)
    require(set(result) == set(reports), "Missing populations")
    ordered = [result[k] for k in sorted(result)]
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "ledger": digest(ledger.INDEX),
        "sources": {
            name: digest(HERE / "results" / (name + ".json")) for name in STUDIES
        },
        "summary": totals(ordered),
        "leave_one_origin_out": {
            "rule": "Within each study, require two other origins. Exclude teams with any individual blocker in training. Choose greatest mean gain over the best single, then lowest mean time ratio and name. Strict also requires beating both single models, lexical and defer on each training origin. Do not retry after seeing the target. Each case contributes to other folds. Retrospective diagnosis only.",
            "audited": replay(ordered, strict=False),
            "strict": replay(ordered, strict=True),
        },
        "metrics": {
            k: totals([r for r in ordered if r["metric"] == k])
            for k in sorted({r["metric"] for r in ordered})
        },
        "groups": ordered,
        "scope": "Post hoc. Only paired English-to-Portuguese alignment evaluations with both models alone and together. Best observed single and best team per group, primary score first then least elapsed time. Audited means no individual blockers. Strict gains compared with both singles even if blocked, reciprocal lexical and deferring all. This is a retrospective upper bound. Never pool loss and F1. No independence, equal runtime or promotion implied.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
