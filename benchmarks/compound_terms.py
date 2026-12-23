"""Replay the PostgreSQL identifier failure and compare held-out ticket families."""

import argparse
import asyncio
import json
import time
from pathlib import Path

from benchmarks import complex_databases as db
from benchmarks import complex_sources
from benchmarks import read_again as prep
from benchmarks import read_again_search as trial
from benchmarks.campaign_report import timing
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.parallel_qa import batch_queries
from benchmarks.resource_probe import measured

MODES = ("any_terms", "compound_terms")
METHODS = ("lexical", "hybrid")


def heldout():
    excluded = {target[0] for _, _, target in trial.cases("csv") if target}
    for i, line in enumerate(complex_sources.MANIFEST.splitlines()):
        stem = "EX-" + line.split()[0]
        if stem in excluded:
            continue
        for j, suffix in enumerate(("", "0", "1", "2", "3", "4", "5", "6")):
            code = stem + suffix
            for lang, prompt in (
                ("pt", f"Qual o destino e a data do bilhete {code}?"),
                ("en", f"What is the route and date on ticket {code}?"),
            ):
                yield {
                    "language": lang,
                    "query": prompt,
                    "alternative": None,
                    "target": (code, 1 + i * 7 + j) if j < 7 else None,
                }


def group(scores):
    positive = [s for s in scores if s["target"]]
    negative = [s for s in scores if not s["target"]]
    return {
        "elapsed": timing([s["elapsed_ms"] for s in scores]),
        "positive": len(positive),
        "negative": len(negative),
        "correct_first": sum(s["first_correct"] for s in positive),
        "correct_top_k": sum(s["correct"] for s in positive),
        "negative_with_hits": sum(s["candidates"] > 0 for s in negative),
        "negative_with_contact": sum(s["contact"] for s in negative),
        "missing_correct_despite_contact": sum(
            s["contact"] and not s["correct"] for s in positive
        ),
    }


async def evaluate(args):
    tables = json.loads((args.cache / "csv.json").read_text())
    if set(tables) != {prep.RECORDS}:
        raise ValueError("Unexpected projection")
    inventory = {trial.candidate_key(r["candidate"]) for r in tables[prep.RECORDS]}
    if len(inventory) != 133:
        raise ValueError("Wrong number of tickets")
    reader = db.provision(db.DOCS, tables)
    new = list(heldout())
    repeat = [
        {"language": lang, "query": question, "target": target}
        for lang, question, target in trial.cases("csv")
    ]
    if len(new) != 192 or len(repeat) != 16:
        raise ValueError("Changed test set")
    async with registered_mcp_session(queue_ms=10000) as session:
        begin = time.perf_counter()
        batches = await batch_queries(session, new)
        embedding_ms = round(1000 * (time.perf_counter() - begin), 3)
    summary = []
    for mode in MODES:
        async with registered_mcp_session(
            reader,
            tables,
            profiles=prep.PROFILES,
            queue_ms=10000,
            lexical_query_mode=mode,
        ) as session:
            for name, questions in (("replay", repeat), ("heldout", new)):
                for method in METHODS:
                    stats = []
                    for q in questions:
                        start = time.perf_counter()
                        hits, frames, contact, encoded = await trial.indexed(
                            session,
                            "csv",
                            q["query"],
                            method,
                            cached_text=q.get("query_vector"),
                        )
                        elapsed = (time.perf_counter() - start) * 1000
                        if frames or bool(encoded) != (
                            method == "hybrid" and name == "replay"
                        ):
                            raise ValueError("Unexpected encoding work")
                        stats.append(
                            {
                                "language": q["language"],
                                "elapsed_ms": elapsed,
                                "target": bool(q["target"]),
                                "contact": contact,
                                "candidates": len(hits),
                                **trial.score(
                                    "csv", q["target"], hits, frames, inventory
                                ),
                            }
                        )
                    for lang in ("pt", "en", "all"):
                        rows = [s for s in stats if lang in ("all", s["language"])]
                        summary.append(
                            {
                                "mode": mode,
                                "split": name,
                                "language": lang,
                                "method": method,
                                **group(rows),
                            }
                        )
                    print(mode, name, method, len(stats), flush=True)
    return {
        "summary": summary,
        "query_embedding_batches": len(batches),
        "heldout_encoding_ms": embedding_ms,
        "searches": sum(s["elapsed"]["n"] for s in summary if s["language"] == "all"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        data = asyncio.run(evaluate(args))
    report = {"schema_version": 1, "k": trial.K, "resources": resources, **data}
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
