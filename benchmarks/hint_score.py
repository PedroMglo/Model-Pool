"""Audit both private paths before scoring HINT3 open-world proposals."""

import json

import hint_trial as trial
import hint_vectors as build
import paired
from check import digest, require
from minds_trial import loss, measure
from squad_context import read
from title_rank import checked

from examples.field_search import FieldSearch
from examples.semantic_index import SemanticIndex, combine
from model_pool_mcp.qualification import seal


def summarize(rows):
    methods = {name: measure(rows, name) for name in trial.METHODS}
    savings = {
        name: paired.paired(
            (r["intent"], -loss(r, name), -loss(r, trial.PRIMARY)) for r in rows
        )
        for name in trial.CONTROLS
    }
    eligible = sum(r["supported"] for r in rows)
    primary = methods[trial.PRIMARY]
    return {
        "methods": methods,
        "savings": savings,
        "eligible": eligible,
        "unsupported": len(rows) - eligible,
        "units": len({r["intent"] for r in rows}),
        "rare_eligible": sum(r["rare"] for r in rows),
        "hit_at_8": {
            key: sum(r["hits"][key] for r in rows) for key in ("dense", "lex", "pair")
        },
        "pooled_intervals": {
            key: paired.interval(
                (r["intent"], int(r["labels"][key] == r["intent"]), 1)
                for r in rows
                if r["labels"][key] is not None
            )
            for key in trial.METHODS
        },
        "rare_correct": {
            k: sum(r["rare"] and r["labels"][k] == r["intent"] for r in rows)
            for k in trial.METHODS
        },
        "signal": (primary["pooled_precision"] or 0) >= 0.98
        and primary["pooled_coverage"] >= 0.30
        and all(s["interval"] and s["interval"][0] > 0 for s in savings.values()),
    }


def verify_rows(parts, data):
    results = data["results"]
    require(set(results) == set(data["stats"]) == set(build.ARMS), "Paths")
    ranks = {}
    for arm in build.ARMS:
        packs, stats = trial.audit(parts, arm)
        stats_saved = data["stats"][arm]
        require(
            stats_saved
            == {
                **stats,
                "seconds": stats_saved["seconds"],
                "search_seconds": stats_saved["search_seconds"],
            }
            and set(stats_saved["search_seconds"]) == set(parts) == set(results[arm])
            and all(v > 0 for v in stats_saved["search_seconds"].values())
            and sum(stats_saved["search_seconds"].values())
            <= stats_saved["seconds"]
            <= 600,
            "Usage",
        )
        for service, part in parts.items():
            batch = packs[service]
            rows = results[arm][service]
            require(set(rows) == set(part["query"]), "Queries")
            index = SemanticIndex(
                (checked(*p)["result"] for p in batch["passage"]),
                size=len(part["passage"]),
            )
            dense = [
                r
                for p in batch["query"]
                for r in index.search(checked(*p)["result"], limit=16)
            ]
            require(
                dense == [rows[q]["dense"] for q in part["query"]]
                and ranks.setdefault(service, dense) == dense,
                "Recomputed E5",
            )
    for service, part in parts.items():
        voter = trial.voter_for(service, part)
        lexical = FieldSearch(list(part["passage"].values()))
        for q, text in part["query"].items():
            single = results["single"][service][q]
            team = results["team"][service][q]
            dense = single["dense"]
            lex = lexical.search(text, limit=16)
            pair = combine({"bm25": lex, "e5": dense}, size=len(voter.keys), limit=8)
            require(
                team["lex"] == lex
                and team["pair"] == pair
                and len(team["trace"]) == 64
                and single["labels"] == trial.vote(voter, "e5", dense)
                and team["labels"] == trial.propose(voter, dense, lex, pair),
                "Recomputed vote",
            )


def evaluate(service, part, proposals):
    voter = trial.voter_for(service, part)
    truth = build.column(service, "query", "label")
    known = set(voter.labels)
    train = set(voter.keys)
    rows = []
    for q, text in part["query"].items():
        label = truth[q]
        rows.append(
            {
                "intent": label,
                "labels": proposals[q]["labels"],
                "supported": label in known,
                "rare": label in known and voter.support[label] < 8,
                "hits": {
                    key: any(voter.labels[i] == label for i in proposals[q][key][:8])
                    for key in ("dense", "lex", "pair")
                },
                "overlap": " ".join(text.casefold().split()) in train,
            }
        )
    disjoint = [r for r in rows if not r["overlap"]]
    return {
        "classes": len(known),
        "rare_classes": sum(voter.support[k] < 8 for k in known),
        "conflicts": len(voter.conflicts),
        "overlap": len(rows) - len(disjoint),
        "case_only": sum(
            not r["supported"]
            and r["intent"].casefold() in {k.casefold() for k in known}
            for r in rows
        ),
        "full": summarize(rows),
        "disjoint": summarize(disjoint) if len(disjoint) != len(rows) else None,
    }


def score():
    parts = trial.verify()
    stamp = read(trial.STAMP)
    require(stamp == {"plan": digest(trial.PLAN), "file": digest(trial.FILE)}, "Seal")
    data = read(trial.FILE)
    require(data["plan"] == stamp["plan"], "Registration")
    verify_rows(parts, data)
    result = data["results"]["team"]
    views = {k: evaluate(k, part, result[k]) for k, part in parts.items()}
    return {
        **stamp,
        "stats": data["stats"],
        "services": views,
        "transport": {
            "fusions": sum(len(v) for v in result.values()),
            "controls": 6 * len(result),
            "traces": seal(
                [
                    r["trace"]
                    for rows in result.values()
                    for _, r in sorted(rows.items())
                ]
            ),
        },
        "repeat": all(
            v["full"]["signal"] and (v["disjoint"] is None or v["disjoint"]["signal"])
            for v in views.values()
        ),
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(score(), sort_keys=True, indent=2, allow_nan=False))
