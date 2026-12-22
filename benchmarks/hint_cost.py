"""Audit per-query timings without projecting batch averages onto individual users."""

import json
import math
from pathlib import Path

import hint_latency as run
import hint_trial as trial
import hint_vectors as build
from check import HERE, digest, require
from ledger import store
from minds_trial import measure
from squad_context import read
from title_rank import checked

from examples.field_search import FieldSearch
from examples.semantic_index import combine
from model_pool_mcp.qualification import (
    Budget,
    Decisions,
    Experiment,
    Resources,
    Scope,
    seal,
)
from model_pool_mcp.review_selection import review_report

METHODS = {"e5.unanimous": "single", "pair.unanimous": "joint"}


def quantiles(seconds):
    ms = sorted(t * 1000 for t in seconds)
    return {
        "n": len(ms),
        "p50_ms": ms[math.ceil(0.5 * len(ms)) - 1],
        "p95_ms": ms[math.ceil(0.95 * len(ms)) - 1],
        "max_ms": max(ms),
        "total_ms": sum(ms),
    }


def verify_rows(part, stamp):
    voter = trial.voter_for(run.SERVICE, part)
    bm25 = FieldSearch(list(part["passage"].values()))
    previous = read(HERE / "results/hint.json")
    require(digest(trial.FILE) == previous["file"], "Historical predictions")
    historical = read(trial.FILE)["results"]["team"][run.SERVICE]
    rows = []
    for i, (query, checksum) in enumerate(
        zip(part["query"], stamp["hashes"], strict=True)
    ):
        r = checked(run.ROOT / f"{i}.json", checksum)
        require(
            r["query"] == query
            and r["protocol"] == previous["stats"]["team"]["protocol"]
            and all(0 < r[k] <= 60 for k in ("prefix", "single", "joint"))
            and r["prefix"] + r["single"] + r["joint"] <= 120
            and 0 < r["embed_peak"] <= 3500 * 1024
            and r["fusion_peak"] == 0
            and r["server_hwm"] > 0
            and r["consumer_hwm"] > 0,
            "Runtime",
        )
        lexical = bm25.search(part["query"][query], limit=16)
        fused = combine(
            {"lex": lexical, "e5": r["dense"]}, size=len(voter.keys), limit=8
        )
        labels = {k: r[k] for k in METHODS}
        before = historical[query]
        require(
            len(r["dense"]) == 16
            and lexical == r["lex"] == before["lex"]
            and fused == r["pair"]
            and len(r["trace"]) == 64
            and voter.ballot(r["dense"][:8])[1] == labels["e5.unanimous"]
            and voter.ballot(fused)[1] == labels["pair.unanimous"],
            "Proposals",
        )
        rows.append({**r, "labels": labels, "prior": before})
    truth = build.column(run.SERVICE, "query", "label")
    for r in rows:
        r["intent"] = truth[r["query"]]
        r["supported"] = r["intent"] in voter.labels
    return rows


def metrics(rows, suffix):
    sample = quantiles(r["prefix"] + r[suffix] for r in rows)
    # RSS describes the subprocess tree. Native fusion has no separate worker.
    return Resources(
        p50_ms=sample["p50_ms"],
        p95_ms=sample["p95_ms"],
        max_rss_kib=max(r["embed_peak"] for r in rows),
        total_ms=sample["total_ms"],
    )


def records(config, stamp, rows):
    facts = read(build.PLAN)
    for name, suffix in METHODS.items():
        scores = measure(rows, name)
        for inside in (True, False):
            group = [r for r in rows if r["supported"] == inside]
            known = scores["supported"]
            yield Experiment(
                scope=Scope(
                    protocol=facts["protocol"],
                    dataset=seal(facts["files"]),
                    partition=seal([config["ordering"], inside]),
                    origin="hint3",
                    split="diagnostic",
                    capability="embed",
                    language="en",
                    domain="open-set",
                    difficulty="3",
                    risk="standard",
                    hardware=config["hardware"],
                    channel="joint",
                    universe=len(rows),
                    eligible=len(group),
                    budget=Budget(
                        seconds=60,
                        mib=3500,
                        threads=1,
                        steps=1,
                        case_seconds=config["query_seconds"],
                    ),
                ),
                engine=config["engine"],
                evaluator=digest(Path(__file__)),
                evidence=seal(stamp),
                configuration=run.SERVICE + "." + name,
                configuration_sha256=seal([config, name]),
                metric="loss_per_source_10" if inside else "unsupported_false_rate",
                direction="min",
                score=(known["cost"]["10"] if inside else scores["unsupported_false"])
                / len(group),
                cases=len(group),
                decisions=Decisions(
                    accepted=known["correct"] + known["wrong"],
                    correct=known["correct"],
                    failures=0,
                )
                if inside
                else None,
                resources=metrics(group, suffix),
                preregistration=digest(run.PLAN),
            )


def analyze():
    config, part, _ = run.inputs()
    stamp = read(run.ROOT / "seal")
    require(
        config == read(run.PLAN)
        and stamp["plan"] == digest(run.PLAN)
        and 0 < stamp["seconds"] <= config["seconds"],
        "Registration",
    )
    rows = verify_rows(part, stamp)
    experiments = list(records(config, stamp, rows))
    folder = run.ROOT / "experiments"
    store(experiments, folder)
    paths = [folder / (r.key + ".json") for r in experiments]
    decisions = {}
    for floor in (0.01, 0.30):
        for cap in (1000, 3000, 60000):
            limits = {"minimum_coverage": floor, "error_cost": 10, "max_p95_ms": cap}
            decisions[f"{floor}.{cap}"] = review_report(paths, limits)
    return {
        "adapter": digest(Path(__file__)),
        "plan": stamp["plan"],
        "receipt": seal(stamp),
        "wall_seconds": stamp["seconds"],
        "cases": len(rows),
        "supported": sum(r["supported"] for r in rows),
        "rank_changes": {
            k: sum(r[k] != r["prior"][k] for r in rows) for k in ("dense", "pair")
        },
        "proposal_changes": {
            k: sum(r[k] != r["prior"]["labels"][k] for r in rows) for k in METHODS
        },
        "max_kib": {
            k: max(r[k] for r in rows)
            for k in ("server_hwm", "consumer_hwm", "embed_peak", "fusion_peak")
        },
        "first_prefix": quantiles(r["prefix"] for r in rows[: run.JOBS]),
        "steady_prefix": quantiles(r["prefix"] for r in rows[run.JOBS :]),
        "suffix": {k: quantiles(r[k] for r in rows) for k in METHODS.values()},
        "records": {r.key: r.model_dump(mode="json") for r in experiments},
        "reviews": decisions,
        "promotion": False,
        "scope": "Service time in five sessions with separate stores. Includes preview, analyze, ranking and checks. Shared E5 prefix once per query. No external queue, installation, index build or CLI startup. Worker-tree RSS excludes the consumer and the persistent server. Their high-water marks are separate. Native fusion has no separate worker. No memory certification. Standalone diagnostic records excluded from promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(analyze(), sort_keys=True, allow_nan=False, indent=2))
