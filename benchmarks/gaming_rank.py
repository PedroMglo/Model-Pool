"""Prespecified two-encoder replication with budgeted MCP fusion and fixed controls."""

import sys
from contextlib import contextmanager
from unittest.mock import patch

import gaming_titles as trial
import math_rank as baseline
import paired
from check import HERE, digest, require
from cqa_score import clusters
from gaming_titles import ROOT
from horizon_trial import save
from squad_context import read

from examples.reserved_search import reserve
from examples.semantic_index import combine

PLAN = HERE / "gaming-rank-plan.json"
RESULT = HERE / "results/gaming-titles.json"
SINGLES = tuple(baseline.NAMES)
ENCODERS = SINGLES[1:]
ORDINARY = "-".join(ENCODERS)
TARGET = "reserved-" + ORDINARY
METHODS = (*SINGLES, ORDINARY, TARGET)
base_plan = baseline.plan
base_overlap = baseline.overlap


def plan():
    pin = base_plan()
    pin["helpers"].update(
        {
            k: digest(HERE.parent / k)
            for k in ("benchmarks/gaming_rank.py", "benchmarks/gaming_recount.py")
        }
    )
    pin.update(
        build=digest(trial.PLAN),
        arms={name: [name] if name in SINGLES else list(ENCODERS) for name in METHODS},
        primary=TARGET,
        controls=list(SINGLES),
        secondary=ORDINARY,
        protocol="Interleave protected and ordinary encoder pair alternating first method per query. MCP preview and analyze both, CLI and PT/EN ask on first and last. Require exact agreement with reference including order, scope, contributions and evidence. No model in fusion.",
        metrics="Hit at eight. Candidate minus each single. Separate secondary comparison against ordinary pair. Positive paired lower 95% bound against every single required. Report wins and losses relative to each, union and intersection counts, shared-positive cluster bootstrap, normalized query overlap with three previous communities. Charge full build and ranking to all methods, separate provider times are diagnostics only.",
    )
    return pin


def shortlist(ballot, size):
    require(set(ballot) == set(SINGLES), "Missing single")
    require(all(len(ballot[k]) == 16 for k in ENCODERS), "Incomplete encoder")
    singles = {k: combine({k: ballot[k]}, size=size, limit=16) for k in SINGLES}
    pair = {k: singles[k] for k in ENCODERS}
    return {
        **singles,
        ORDINARY: combine(pair, size=size, limit=16),
        TARGET: reserve(pair, size=size, limit=8),
    }


def audit_call(out, req, expected):
    ex = out["execution"]
    (op,) = out["operations"]
    (event,) = out["evidence"]
    source = event["provenance"]
    result = out["result"]
    spec = req["inputs"]["rank_fusion"]
    quota = 4 if spec["reserve"] else 0
    require(
        out["status"] == "ok"
        and ex["generative_calls"] == ex["models_loaded"] == 0
        and ex["steps_used"] == 1
        and ex["steps"] == ["rerank"]
        and event["capability"] == op["capability"] == "rerank"
        and op["evidence_id"] == event["id"]
        and not event["depends_on"]
        and out["result_evidence"] == {"rerank": [event["id"]]}
        and source == op["provenance"]
        and source["engine"] == "rank_fusion"
        and source["scope"]
        == result["scope"]
        == spec["lists"][0]["scope"]
        == spec["lists"][1]["scope"]
        and source["source"] == result["source"] == "consumer"
        and source["quota"] == result["quota"] == quota
        and result["method"] == ("reserved_rrf" if quota else "rrf")
        and result["participants"] == ["list_00", "list_01"]
        and not result["skipped"]
        and [r["index"] for r in result["ranking"]] == expected
        and len(expected) == len(set(expected)) == 8,
        "Fusion parity",
    )
    for item in result["ranking"]:
        ranks = {
            f"list_{i:02d}": x["positions"].index(item["index"]) + 1
            for i, x in enumerate(spec["lists"])
            if item["index"] in x["positions"]
        }
        require(
            item["ranks"] == ranks
            and item["protected"] is (min(ranks.values()) <= quota)
            and item["score"] == sum(1 / (60 + rank) for rank in ranks.values()),
            "Fusion votes",
        )
    return result


def overlap(parts):
    report = base_overlap(parts)

    def normalized(texts):
        return {" ".join(t.casefold().split()) for t in texts}

    queries = normalized(parts["query"].values())
    previous = math_inventory()
    report["mathematica"] = {
        label: len(queries & normalized(previous[k].values()))
        for k, label in (("query", "queries"), ("passage", "corpus"))
    }
    return report


def evaluate(rows, labels):
    require(
        set(rows) == set(labels)
        and all(set(row) == set(METHODS) for row in rows.values()),
        "Incomplete lists",
    )
    groups = clusters(labels)
    require(len(set(groups.values())) > 1, "Need independent units")
    hits = {
        m: {q for q, x in rows.items() if labels[q].intersection(x[m][:8])}
        for m in METHODS
    }
    union = set.union(*(hits[k] for k in SINGLES))
    encoders = hits[ENCODERS[0]] | hits[ENCODERS[1]]
    comparisons = {
        m: paired.paired(
            [(groups[q], int(q in hit), int(q in hits[TARGET])) for q in rows]
        )
        for m, hit in hits.items()
        if m != TARGET
    }
    return {
        "queries": len(rows),
        "units": len(set(groups.values())),
        "positives": sum(map(len, labels.values())),
        "hits": {m: len(s) for m, s in hits.items()},
        "team_only": len(hits[TARGET] - union),
        "lost_by_team": len(union - hits[TARGET]),
        "any_single": len(union),
        "both_encoders": sum(len(hits[k]) for k in ENCODERS) - len(encoders),
        "lost_from_encoders": len(encoders - hits[TARGET]),
        "beyond_encoders": len(hits[TARGET] - encoders),
        "versus": comparisons,
        "changed_membership": sum(
            set(x[TARGET]) != set(x[ORDINARY][:8]) for x in rows.values()
        ),
        "signal": all(comparisons[k]["interval"][0] > 0 for k in SINGLES),
        "reservation_signal": comparisons[ORDINARY]["interval"][0] > 0,
    }


# Use the sealed build and transport routines without editing historical evaluators.
math_root = trial.build.ROOT
math_files = trial.build.FILES
old_inventory = trial.build.inventory


def math_inventory():
    with patch.multiple(trial.build, ROOT=math_root, FILES=math_files):
        return old_inventory()


@contextmanager
def context():
    with (
        trial.context(),
        patch.multiple(
            baseline,
            ROOT=ROOT,
            WORK=ROOT / "vectors",
            PLAN=PLAN,
            RANKS=ROOT / "ranks.json",
            STAMP=ROOT / "rank-seal",
            EVENTS=ROOT / "fusion-events",
            NAMES=ENCODERS,
            TEAM=ORDINARY,
            TARGET=TARGET,
            plan=plan,
            shortlist=shortlist,
            evaluate=evaluate,
            overlap=overlap,
        ),
        patch.object(baseline.mcp, "audit", audit_call),
    ):
        yield


def run(action):
    with context():
        if action in ("pin", "run"):
            require(not (ROOT / "qrels").exists(), "Premature access")
            if action == "pin":
                save(PLAN, plan())
            else:
                baseline.generate()
        elif action == "audit":
            baseline.audit()
        elif action in ("score", "check"):
            report = baseline.score()
            report["scope"] = (
                "Human review, joint consumer and MCP retrieval. Full shared costs. Batch timings. Same collection as Android, English and Mathematica. No automatic decision."
            )
            if action == "score":
                save(RESULT, report)
            else:
                require(report == read(RESULT), "Receipt changed")
        else:
            raise SystemExit("Expected pin, run, audit, score or check")


if __name__ == "__main__":
    run(sys.argv[1])
