"""Reconstruct the protected prefixes and review ballots from sealed runs."""

import json
from collections import Counter
from math import ceil
from statistics import median

import reserved_trial as trial
from check import digest, require
from squad_context import read

from model_pool_mcp.contracts import RankFusion, ReservedCheck
from model_pool_mcp.qualification import seal
from model_pool_mcp.rank_bound import check_reservations
from model_pool_mcp.rank_fusion import combine


def proof(voter, rows, scope):
    data = voter.inputs(rows, scope)
    spec = data["rank_fusion"]
    if len(rows) < 3:
        result = check_reservations(ReservedCheck(**spec))
    else:
        result = combine(RankFusion(**spec))
    req = {"inputs": data, "policy": trial.replay.POLICY, "capabilities": ["rerank"]}
    return seal([req, result, {"rerank": ["e0"]}])


def conflict(voter, ranks):
    leaders = [i for r in ranks for i in r[:2]]
    return any(voter.labels[i] != voter.labels[leaders[0]] for i in leaders[1:])


def replay(voter, rows):
    for i in range(1, len(rows)):
        require(not conflict(voter, rows[:i]), "Continued after conflict")
    if len(rows) < 3:
        require(conflict(voter, rows), "Unjustified stop")
        return None
    return ballot(voter, rows)


def ballot(voter, rows):
    result = trial.reserve(
        dict(zip(trial.source.NAMES, rows, strict=True)), size=len(voter.keys)
    )
    required = {i for r in rows for i in r[:2]}
    require(required <= set(result) and len(result) == 8, "Missing reservation")
    return voter.ballot(result)[1]


def audit(locale, fold, voter, queries, ref, arm, record, full, totals, latencies):
    rows = record["lists"]
    require(
        rows.keys()
        == queries.keys()
        == record["proposals"].keys()
        == record["receipts"].keys()
        and set(record["batches"]) == set(trial.MODELS),
        "Coverage",
    )
    totals["seconds"] += record["seconds"]
    totals["folds"] += 1
    for q, r in rows.items():
        require(
            1 <= len(r) <= 3 and all(isinstance(v, list) and len(v) <= 16 for v in r),
            "Depth",
        )
        proposed = ballot(voter, r) if arm == "full" else replay(voter, r)
        require(proposed == record["proposals"][q], "Proposal")
        scope = seal([ref["index"], q])
        steps = range(1, len(r) + 1) if arm == "mcp" else ([3] if len(r) == 3 else [])
        require(
            record["receipts"][q] == [proof(voter, r[:i], scope) for i in steps],
            "Trace",
        )
        prior = ref["rows"][q]
        totals["requests"] += 1
        totals["proposed"] += int(proposed is not None)
        totals["prior_changes"] += int(
            proposed != prior["labels"][trial.source.PRIMARY]
        )
        totals["full_changes"] += int(proposed != full["proposals"][q])
        totals["prefix_changes"] += int(r != full["lists"][q][: len(r)])
        totals["prior_rank_changes"] += int(
            any(a != prior["singles"][m] for m, a in zip(trial.source.NAMES, r))
        )
        totals["false_stops"] += int(len(r) < 3 and full["proposals"][q] is not None)
        totals["before_e5"] += int(len(r) == 1)
        totals["before_minilm"] += int(len(r) == 2)
        totals["checks"] += len(steps) - int(len(r) == 3)
        totals["fusions"] += int(len(r) == 3)
    for i, name in enumerate(trial.MODELS, 1):
        active = [q for q in queries if len(rows[q]) > i]
        batches = record["batches"][name]
        require(len(batches) == ceil(len(active) / 16), "Batch count")
        for j, b in enumerate(batches):
            texts = [queries[q] for q in active[16 * j : 16 * j + 16]]
            require(
                len(texts) == b["size"]
                and b["input"] == seal([name, "query", 0, texts, False])
                and 0 < b["peak"] <= trial.vectors.POLICY["max_mib"] * 1024
                and 0 < b["seconds"] <= record["seconds"],
                "Batch",
            )
            totals["worker_peak_kib"] = max(totals["worker_peak_kib"], b["peak"])
            totals["vectors"] += len(texts)
            totals["loads"] += 1
            latencies.append(b["seconds"])
    totals["slowest_fold_seconds"] = max(
        totals["slowest_fold_seconds"], record["seconds"]
    )


def report():
    plan = trial.pin()
    done = read(trial.DONE)
    require(plan == read(trial.PLAN) and done["plan"] == digest(trial.PLAN), "Plan")
    results = {k: {a: Counter() for a in trial.ARMS} for k in trial.LOCALES}
    times = {k: {a: [] for a in trial.ARMS} for k in trial.LOCALES}
    hashes = {}
    for j, (locale, f, voter, queries, ref, *_) in enumerate(trial.inventories()):
        path = trial.ROOT / f"{locale}-{f}.json"
        hashes[path.name] = digest(path)
        case = read(path)
        runs = case["results"]
        require(
            set(runs) == set(trial.ARMS)
            and case["order"] == trial.order(j)
            and 0
            < sum(r["seconds"] for r in runs.values())
            <= case["seconds"]
            <= trial.BUDGET,
            "Fold",
        )
        for arm, r in runs.items():
            audit(
                locale,
                f,
                voter,
                queries,
                ref,
                arm,
                r,
                runs["full"],
                results[locale][arm],
                times[locale][arm],
            )
    require(hashes == done["hashes"], "Receipt")
    passed = True
    for locale, arms in results.items():
        for arm, r in arms.items():
            t = times[locale][arm]
            require(
                r["requests"] == trial.LOCALES[locale]
                and r["folds"] == 5
                and len(t) == r["loads"],
                "Scope",
            )
            r["first_batch_seconds"] = t[0]
            r["steady_batch_median_seconds"] = median(t[1:])
            r["steady_batch_p95_seconds"] = sorted(t[1:])[ceil(0.95 * (len(t) - 1)) - 1]
            passed &= not (r["false_stops"] or r["full_changes"] or r["prior_changes"])
        passed &= all(
            arms["mcp"][field] < arms["full"][field] for field in ("seconds", "loads")
        )
    return {
        "plan": digest(trial.PLAN),
        "seal": digest(trial.DONE),
        "passed": passed,
        "promotion": False,
        "results": results,
        "scope": "Queries on existing local indices. Each arm uses fresh embeddings. Times include validation. Peak is per worker tree. Two languages from one previously studied source. No qualification.",
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
