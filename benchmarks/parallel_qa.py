"""Public Pirá retrieval experiment. No downloads or persistence by the MCP."""

import hashlib
import math
import statistics
import time
from collections import defaultdict

from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_pilot import POLICY, query_vector
from benchmarks.ranking_metrics import rank_metrics

REVISION = "4666d88f1ecec8c3662de3ffaa0d313d924529c2"
SOURCE = f"https://github.com/C4AI/Pira/tree/{REVISION}/Data"
SHA = {
    "test": "29013cdc302139e18f0610d549321b203b1cb01bf901e90f796a24bb58d78841",
    "validation": "f6cf524ce76572086a7a540810326a69d0fa633a236191eb309342893304ef24",
}
TABLE = "pira_public_passages_v2"
PROFILE = {
    "queries": [{"modality": "text", "processing": "e5_query_prefix"}],
    "indexed": [{"modality": "text", "processing": "e5_passage_prefix"}],
}
K = 4
POOL = 16


def groups(values, width):
    for i in range(0, len(values), width):
        yield values[i : i + width]


COLUMNS = [
    "corpus",
    "abstract",
    "abstract_translated_pt",
    "id_qa",
    "at_labels",
    "question_en_origin",
    "question_pt_origin",
    "question_pt_paraphase",
    "question_en_paraphase",
    "question_generic",
    "answer_difficulty",
]


async def checked_call(session, tool, request):
    reply = await session.call_tool(tool, {"request": request})
    out = reply.structuredContent
    if reply.isError or not out or out.get("status") != "ok":
        problem = (out or {}).get("error") or ((out or {}).get("errors") or [{}])[0]
        code = problem.get("code", "failed")
        raise RuntimeError(f"MCP component {tool} unavailable ({code})")
    return out


async def read_inputs(session, root):
    """The client selects fields. MCP alone parses CSV via short-lived grants."""
    from benchmarks.csv_records import project

    docs, questions, locations, receipts = {}, [], {}, {}
    for split, expected in SHA.items():
        records, receipts[split] = await project(
            session,
            root / f"pira-{split}.csv",
            expected,
            COLUMNS,
            equals={"corpus": "2"},
            count=50,
        )
        for index, lines, row in records:
            key = hashlib.sha256(row["abstract"].encode()).hexdigest()[:20]
            for lang, field in (
                ("pt", "abstract_translated_pt"),
                ("en", "abstract"),
            ):
                body = row[field]
                if not body.strip() or docs.setdefault((key, lang), body) != body:
                    raise ValueError("Missing or inconsistent parallel text")
                locations.setdefault(
                    (key, lang),
                    {
                        "locator": f"{split}.csv#record={index}&column={field}",
                        "provenance": {
                            "dataset": SOURCE,
                            "language": lang,
                            "lines": f"{lines[0]}-{lines[1]}",
                            "sha256": expected,
                        },
                    },
                )
                if split == "test":
                    questions.append(
                        {
                            "id": f"{lang}-{row['id_qa']}",
                            "parent": key,
                            "language": lang,
                            "query": row[f"question_{lang}_origin"],
                            "alternative": row[f"question_{lang}_paraphase"],
                            "answerability": row["at_labels"] or "unlabeled",
                            "generic": row["question_generic"] == "1.0",
                            "difficulty": row["answer_difficulty"] or "unlabeled",
                        }
                    )
    if len(docs) != 142 or len({q["id"] for q in questions}) != 92:
        raise ValueError("Unexpected corpus size")
    return docs, locations, questions, receipts


def segments(docs, locations, strategy):
    for (key, lang), text in sorted(docs.items()):
        yield {
            "id": f"pira-{strategy}-{key}-{lang}",
            "source": {
                "source_id": "pira-un",
                "revision": REVISION,
                "document_id": f"{key}-{lang}",
                "parent_id": key,
                "modality": "text",
                **locations[key, lang],
            },
            "text": text,
            "derivation": "native_text" if lang == "en" else "translated_text",
            "metadata": {"language": lang, "strategy": strategy},
        }


async def chunk_documents(session, docs, locations, strategy):
    passages = []
    for group in groups(list(segments(docs, locations, strategy)), 16):
        out = await checked_call(
            session,
            "chunk_v1",
            {
                "segments": group,
                "strategy": strategy,
                "size": 520,
                "overlap": 64,
            },
        )
        if out["empty_segments"]:
            raise ValueError("Empty segment on a non-empty projection")
        for item in out["chunks"]:
            key = item["source"]["parent_id"]
            text = docs[key, item["metadata"]["language"]]
            if text[item["start"] : item["end"]] != item["text"]:
                raise RuntimeError("Source offsets drifted")
            passages.append(item)
    return passages


async def batch_queries(session, questions):
    tasks = [
        (q, field) for q in questions for field in ("query", "alternative") if q[field]
    ]
    receipts = []
    for batch in groups(tasks, 64):
        texts = [q[field] for q, field in batch]
        result = await checked_call(
            session,
            "analyze",
            {
                "capabilities": ["embed"],
                "language": "multilingual",
                "policy": POLICY.model_dump(),
                "inputs": {
                    "embedding_batches": list(groups(texts, 16)),
                    "embedding_role": "query",
                },
            },
        )
        vector = query_vector(result, "text")
        for (row, field), values in zip(
            batch, result["result"]["vectors"], strict=True
        ):
            row[field + "_vector"] = {**vector, "values": values}
        receipts.append(result["execution"])
    return receipts


async def prepare(root):
    entries, costs = [], {}
    async with registered_mcp_session() as session:
        docs, locations, questions, csv_receipts = await read_inputs(session, root)
        for strategy in ("fixed", "recursive"):
            passages = await chunk_documents(session, docs, locations, strategy)
            receipts = []
            for batch in groups(passages, 64):
                out = await checked_call(
                    session,
                    "embed_chunks_v1",
                    {"chunks": batch, "policy": POLICY.model_dump()},
                )
                entries.extend(out["items"])
                receipts.append(out["execution"])
            costs[strategy] = {
                "runs": receipts,
                "chunks": len(passages),
                "characters": sum(len(r["text"]) for r in passages),
            }
        costs["questions"] = {"runs": await batch_queries(session, questions)}
    return {
        "revision": REVISION,
        "sha256": SHA,
        "source": SOURCE,
        "costs": costs,
        "documents": len(docs),
        "source_characters": sum(map(len, docs.values())),
        "entries": {TABLE: entries},
        "questions": questions,
        "csv": csv_receipts,
    }


def summary(rows):
    by_arm = defaultdict(list)
    for row in rows:
        by_arm[row["arm"], row["language"]].append(row)
    result = []
    for (arm, lang), samples in sorted(by_arm.items()):
        elapsed = sorted(r["elapsed_ms"] for r in samples)
        result.append(
            {
                "arm": arm,
                "language": lang,
                "n": len(samples),
                "p50_ms": round(statistics.median(elapsed), 2),
                "p95_ms": elapsed[math.ceil(0.95 * len(elapsed)) - 1],
                **{
                    metric: round(statistics.mean(row[metric] for row in samples), 5)
                    for metric in (
                        "precision",
                        "recall",
                        "mrr",
                        "ndcg",
                        "distinct_documents",
                        "hit_one",
                    )
                },
            }
        )
    return result


def scoring(ids, parents, k):
    # A parent can occupy several slots but can contribute relevance only once.
    seen = set()
    unique = []
    for index, key in enumerate(ids[:k]):
        unique.append(key if key not in seen else f"duplicate-{index}")
        seen.add(key)
    return {
        **rank_metrics(unique, dict.fromkeys(parents, 1), k),
        "distinct_documents": len(seen),
        "hit_one": bool(ids and ids[0] in parents),
    }


def route(
    row, strategy, *, chunks="recursive", alternative=False, cross=False, pool=POOL
):
    field = "alternative" if alternative else "query"
    lang = row["language"]
    if cross:
        lang = "en" if lang == "pt" else "pt"
    search = {
        "strategy": strategy,
        "query": row[field],
        "pool_size": pool,
        "filters": {"metadata": {"language": lang, "strategy": chunks}},
    }
    if strategy != "lexical":
        search["vector"] = row[field + "_vector"]
    return search


def arms(row):
    for arm, opts in (
        ("fixed_dense", {"chunks": "fixed"}),
        ("dense", {}),
        ("cross_language_dense", {"cross": True}),
        ("lexical", {}),
        ("hybrid", {}),
        ("hybrid_reranked", {}),
        ("distinct_parents", {}),
    ):
        strategy = (
            "hybrid"
            if arm.startswith("hybrid")
            else "lexical"
            if arm == "lexical"
            else "dense"
        )
        yield (
            arm,
            {
                "query": row["query"],
                "provider_id": TABLE,
                "search": route(row, strategy, **opts),
                "rerank": arm == "hybrid_reranked",
                "selection": "distinct_parents"
                if arm == "distinct_parents"
                else "ranked",
            },
        )
    if row["alternative"]:
        yield (
            "paraphrase_rrf",
            {
                "query": row["query"],
                "searches": [
                    {
                        "id": name,
                        "provider_id": TABLE,
                        "search": route(
                            row, "dense", alternative=alternate, pool=POOL // 2
                        ),
                    }
                    for name, alternate in (("original", False), ("paraphrase", True))
                ],
            },
        )


def consensus(hits):
    """Fixed diagnostic rule, based on retriever ranks alone."""
    leaders = {
        rank["channel"]: hit["candidate"]["source"]["parent_id"]
        for hit in hits
        for rank in hit["source_ranks"]
        if rank["position"] == 1
    }
    return "dense" in leaders and leaders["dense"] == leaders.get("lexical")


async def evaluate(reader, bundle):
    async with registered_mcp_session(
        reader, bundle["entries"], profiles={TABLE: PROFILE}
    ) as session:
        return await run_queries(session, bundle)


async def run_queries(session, bundle, *, sample=False):
    rows = []
    seen = set()
    for q in bundle["questions"]:
        if q["answerability"] != "1.0":
            continue
        if sample and q["language"] in seen:
            continue
        seen.add(q["language"])
        hybrid = None
        for arm, options in arms(q):
            request = {"limit": K, "policy": POLICY.model_dump(), **options}
            started = time.perf_counter()
            response = await session.call_tool("knowledge_v1", {"request": request})
            elapsed = round((time.perf_counter() - started) * 1000, 2)
            out = response.structuredContent
            if (
                response.isError
                or not out
                or out["status"] not in ("ok", "insufficient_evidence")
            ):
                raise RuntimeError(f"Retrieval stage unavailable in {arm}")
            for hit in out["hits"]:
                source = hit["candidate"]["source"]
                if (
                    source.get("revision") != REVISION
                    or not source.get("locator")
                    or "lines" not in source["provenance"]
                ):
                    raise ValueError("CSV provenance was lost in retrieval")
            ids = [hit["candidate"]["source"]["parent_id"] for hit in out["hits"]]
            if (
                arm == "hybrid_reranked"
                and out["stages"].get("rerank", {}).get("status") != "ok"
            ):
                raise RuntimeError("Reranking did not run")
            rows.append(
                {
                    "id": q["id"],
                    "language": q["language"],
                    "arm": arm,
                    "generic": q["generic"],
                    "difficulty": q["difficulty"],
                    "elapsed_ms": elapsed,
                    "rerank_rss_kib": out["stages"]
                    .get("rerank", {})
                    .get("peak_tree_rss_kib"),
                    **scoring(ids, [q["parent"]], K),
                }
            )
            if arm == "hybrid":
                hybrid = (rows[-1], consensus(out["hits"]))
            if arm == "hybrid_reranked":
                previous, agreed = hybrid
                # Two-call simulation. Charge the first hybrid call even on a retry.
                rows.append(
                    {
                        **(previous if agreed else rows[-1]),
                        "arm": "consensus_gate",
                        "reranked": not agreed,
                        "elapsed_ms": round(
                            previous["elapsed_ms"] + (0 if agreed else elapsed), 2
                        ),
                    }
                )
    return rows


def report(bundle, rows):
    costs = {}
    for key, stats in bundle["costs"].items():
        costs[key] = {
            **{k: v for k, v in stats.items() if k != "runs"},
            "elapsed_ms": sum(r["elapsed_ms"] for r in stats["runs"]),
            "peak_tree_rss_kib": max(r["peak_tree_rss_kib"] for r in stats["runs"]),
            "loads": sum(r["models_loaded"] for r in stats["runs"]),
        }
    return {
        "dataset": "Pirá 2.0, UN reports, test questions, test and validation documents",
        "source": SOURCE,
        "sha256": SHA,
        "k": K,
        "pool": POOL,
        "costs": costs,
        "documents": bundle["documents"],
        "source_characters": bundle["source_characters"],
        "representation": bundle["entries"][TABLE][0]["candidate"]["representation"],
        "summary": summary(rows),
        "csv": bundle["csv"],
        "preparation_resources": bundle.get("resources"),
        "gate_reranked": sum(r.get("reranked", False) for r in rows),
        "peak_rerank_tree_kib": max((r.get("rerank_rss_kib") or 0) for r in rows),
        "by_case": rows,
    }


def main():
    import argparse
    import asyncio
    import json
    from pathlib import Path

    from benchmarks.resource_probe import measured

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        data = asyncio.run(prepare(args.folder))
    args.bundle.write_text(
        json.dumps({**data, "resources": resources}, allow_nan=False)
    )


if __name__ == "__main__":
    main()
