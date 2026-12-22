"""Audit spans and marginal costs after checking the prediction seal."""

import json
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import median

import reading_stop as trial
from check import HERE, LOCK, digest, require, verify
from paired import interval

from model_pool_mcp.retrieval import lexical, stop_policy
from model_pool_mcp.search import passages_for_search

s = trial.s
old = trial.old


def screen(lines, q, ref, passages):
    texts = [r["text"] for r in passages]
    review = {}
    if any(t.strip() == q.strip() for t in texts):
        return None, None
    lexical(q.strip(), texts, review=review)
    if not review["stop"]:
        return review, None
    index = review["winner"]
    first = max(0, min(index - 1, len(passages) - 3))

    def coordinates(i):
        return s.coords({**passages[i], "index": i}, lines)

    top = coordinates(index)
    context = [coordinates(i) for i in range(first, first + 3)]
    return review, {
        "first": int(old.covers([top], *ref)),
        "context": int(old.covers(context, *ref)),
        "paragraph": int(any(r[1] == ref[0] for r in context)),
    }


def article(payload):
    (lines, queries), (_, refs), focus = payload
    require(queries.keys() == refs.keys(), "Questions")
    passages = passages_for_search([(None, "\n".join(lines))])
    sample = None
    totals = {"n": len(queries), "stops": 0, "first": 0, "context": 0, "paragraph": 0}
    for key, q in queries.items():
        review, hit = screen(lines, q, refs[key], passages)
        if key == focus:
            sample = (review, hit)
        if hit:
            totals["stops"] += 1
            for k, value in hit.items():
                totals[k] += value
    require(sample is not None, "Sample")
    return totals, sample


def rates(rows):
    summary = {
        k: sum(r[k] for r in rows)
        for k in ("n", "stops", "first", "context", "paragraph")
    }
    n = summary["stops"]
    return {
        **summary,
        "coverage": n / summary["n"],
        "context_precision": summary["context"] / n if n else None,
        "first_precision": summary["first"] / n if n else None,
        "articles_with_errors": sum(r["stops"] > r["context"] for r in rows),
        "coverage_interval": interval(
            [(i, r["stops"], r["n"]) for i, r in enumerate(rows)]
        ),
    }


def compare(cases):
    stats = {arm: [c["arms"][arm] for c in cases] for arm in trial.ARMS}
    measures = {
        arm: old.summarize(rows, {k: v for k, v in stats.items() if k != arm})
        for arm, rows in stats.items()
    }
    stops = [r["arms"]["stop"] for r in cases if r["stopped"]]
    subset = rates(
        [
            {
                "n": 1,
                "stops": int(c["stopped"]),
                **{
                    k: c["arms"]["stop"][k] if c["stopped"] else 0
                    for k in ("first", "context", "paragraph")
                },
            }
            for c in cases
        ]
    )
    require(
        all(r["loads"] == 0 and r["steps"] == 1 for r in stops), "Unexpected charge"
    )
    base, new = measures["pool"], measures["stop"]
    seconds = [
        (i, r["arms"]["pool"]["seconds"] - r["arms"]["stop"]["seconds"], 1)
        for i, r in enumerate(cases)
    ]
    deltas = {
        "saved_seconds": base["seconds"] - new["seconds"],
        "seconds_per_case_interval": interval(seconds),
        "saved_steps": base["steps"] - new["steps"],
        "saved_loads": None
        if base["unknown_loads"] or new["unknown_loads"]
        else base["known_loads"] - new["known_loads"],
        "additional_failures": sum(
            c["arms"]["pool"]["accepted"] > c["arms"]["stop"]["accepted"] for c in cases
        ),
        "first_lost": sum(
            c["arms"]["pool"]["first"] > c["arms"]["stop"]["first"] for c in cases
        ),
        "p50_if_stopped": median(r["seconds"] for r in stops) if stops else None,
        "parity": sum(len(c["parity"]) for c in cases),
        "mismatch": sum(c["parity"].count(False) for c in cases),
    }
    return {"methods": measures, "stops": subset, "delta": deltas}


def gates(report, all_questions):
    d = report["delta"]
    return {
        "no_lost_context": report["methods"]["stop"]["versus"]["pool"]["worse"] == 0,
        "no_new_failures": d["additional_failures"] == 0,
        "parity": d["parity"] == 12 and not d["mismatch"],
        "fewer_loads": d["saved_loads"] is not None and d["saved_loads"] > 0,
        "faster": d["saved_seconds"] > 0,
        "stop_precision": (report["stops"]["context_precision"] or 0) >= 0.98,
        "all_precision": (all_questions["context_precision"] or 0) >= 0.98,
    }


def score():
    verify()
    plan = s.read(trial.PLAN)
    rows = trial.population()
    require(
        plan["protocol"] == LOCK
        and plan["adapter"] == digest(Path(trial.__file__))
        and plan["base"] == digest(Path(s.__file__))
        and plan["policy_stop"] == stop_policy()
        and all(digest(HERE / k) == v for k, v in plan["helpers"].items())
        and s.seal(rows) == plan["inventory"]
        and plan["sample"] == s.seal(list(trial.selected(rows)))
        and trial.receipt() == s.read(trial.ROOT / "seal"),
        "Integrity",
    )
    answers = trial.population(True)
    work = [(rows[group], answers[group], k) for group, k, _, _ in trial.selected(rows)]
    with ProcessPoolExecutor(trial.JOBS) as pool:
        results = list(pool.map(article, work))
    cases = []
    per_article = []
    for i, ((g, key, _, _), (totals, (review, check))) in enumerate(
        zip(trial.selected(rows), results, strict=True)
    ):
        per_article.append(totals)
        data = s.read(trial.ROOT / f"{key}.json")
        arms = data["arms"]
        require(
            set(arms) == set(trial.ARMS) and 0 < data["seconds"] < trial.LIMIT, "Cases"
        )
        ref = answers[g][1][key]
        scores = {a: old.grade(r, ref) for a, r in arms.items()}
        actual = arms["stop"]
        require(
            actual.get("review") == review or actual["status"] != "ok", "Plan vs actual"
        )
        parity = actual.get("parity", [])
        require(len(parity) == (3 if i % 12 == 0 else 0), "Parity")
        if check:
            require(
                all(scores["stop"][k] == v for k, v in check.items())
                and actual["context"] == arms["lexical"]["context"],
                "Stop vs lexical",
            )
        cases.append(
            {
                "stopped": bool(check),
                "arms": scores,
                "parity": parity,
                "seconds": data["seconds"],
                "protocol": data["protocol"],
            }
        )
    all_questions = rates(per_article)
    require(all_questions["n"] == plan["unused"], "Denominator")
    direct = compare(cases)
    return {
        "protocol": LOCK,
        "plan": digest(trial.PLAN),
        "scorer": digest(Path(__file__)),
        "seal": digest(trial.ROOT / "seal"),
        "gates": gates(direct, all_questions),
        "direct": direct,
        "screen": all_questions,
        "articles": per_article,
        "cases": cases,
        "scope": "Real calls for the 48 sampled questions. The full deterministic screen includes these questions, with no second model assessment on the rest. Span containment is a retrieval metric only. The cold-start and CLI costs are not part of the paired analysis times. No promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
