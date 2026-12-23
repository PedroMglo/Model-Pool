"""Cross-document coverage on a pinned, pooled HotpotQA validation slice."""

import argparse
import asyncio
import csv
import hashlib
import json
import re
import time
from collections import Counter
from pathlib import Path

from benchmarks import parallel_qa as qa
from benchmarks.campaign_report import timing
from benchmarks.csv_records import project
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_pilot import POLICY
from benchmarks.resource_probe import measured

TABLE = "hotpot_public_evidence_v1"
REVISION = "1908d6afbbead072334abe2965f91bd2709910ab"
SOURCE = (
    f"https://huggingface.co/datasets/hotpotqa/hotpot_qa/tree/{REVISION}/distractor"
)
SHA256 = "c20b638ca82b21d04fe12e14ff417ad05153d4d215a65de54497fca4e972f7c6"
K = 4
POOL = 16
TYPES = ("comparison", "bridge")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def identity(title):
    return "doc-" + hashlib.sha256(title.encode()).hexdigest()[:20]


def select(path, *, independent=False):
    import pyarrow.parquet as pq

    if path.stat().st_size != 27452575 or digest(path) != SHA256:
        raise ValueError("Unexpected public partition")
    file = pq.ParquetFile(path)

    def rows(fields):
        for batch in file.iter_batches(
            batch_size=128, columns=fields, use_threads=False
        ):
            yield from batch.to_pylist()

    count = 200 if independent else 100
    if independent:
        previous, prompts, _ = select(path)
        used_titles = {title for title, _ in previous.values()}
        used_questions = {q.casefold().strip() for q in prompts.values()}
        candidates = [
            {"id": r["id"], "type": r["type"]}
            for r in rows(["id", "type", "question", "context.title"])
            if r["id"] not in prompts
            and r["question"].casefold().strip() not in used_questions
            and not used_titles.intersection(r["context"]["title"])
        ]
    else:
        candidates = list(rows(["id", "type"]))
    chosen = set()
    for kind in TYPES:
        ordered = sorted(
            (r["id"] for r in candidates if r["type"] == kind),
            key=lambda key: hashlib.sha256(key.encode()).digest(),
        )
        chosen.update(ordered[:count])
    texts, questions, gold = {}, {}, {}
    for r in rows(["id", "type", "level", "question", "context", "supporting_facts"]):
        key = r["id"]
        if key not in chosen:
            continue
        if key in questions or r["level"] != "hard":
            raise ValueError("Unexpected question group")
        questions[key] = r["question"]
        context = r["context"]
        articles = dict(zip(context["title"], context["sentences"], strict=True))
        for title, lines in articles.items():
            value = title + "\n" + "".join(lines)
            if texts.setdefault(identity(title), (title, value)) != (title, value):
                raise ValueError("Ambiguous title or document identity")
        evidence = r["supporting_facts"]
        spans = []
        for title, index in zip(evidence["title"], evidence["sent_id"], strict=True):
            lines = articles[title]
            if not 0 <= index < len(lines) or not lines[index].strip():
                raise ValueError("Invalid sentence label")
            start = len(title) + 1 + sum(len(v) for v in lines[:index])
            spans.append([identity(title), start, start + len(lines[index])])
        gold[key] = {"type": r["type"], "spans": spans}
    if len(questions) != 2 * count or Counter(
        x["type"] for x in gold.values()
    ) != dict.fromkeys(TYPES, count):
        raise ValueError("Unexpected group size")
    if not independent and (
        len(texts),
        len(questions),
        sum(len(x["spans"]) for x in gold.values()),
    ) != (
        1975,
        200,
        475,
    ):
        raise ValueError("Missing selected contexts")
    return texts, questions, gold


def flatten(source, folder, *, independent=False):
    texts, questions, gold = select(source, independent=independent)
    docs_file = folder / "hotpot-documents.csv"
    questions_file = folder / "hotpot-questions.csv"
    with docs_file.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["id", "title", "text"])
        writer.writerows((k, *v) for k, v in sorted(texts.items()))
    with questions_file.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["id", "query"])
        writer.writerows(sorted(questions.items()))
    # Keep supervision out of the granted CSVs and out of the index bundle.
    (folder / "hotpot-references.json").write_text(
        json.dumps(gold, sort_keys=True) + "\n"
    )
    receipt = {
        "parquet": SHA256,
        "documents": digest(docs_file),
        "questions": digest(questions_file),
        "references": digest(folder / "hotpot-references.json"),
    }
    (folder / "hotpot-sources.json").write_text(json.dumps(receipt, indent=2) + "\n")
    return receipt


async def prepare(folder, *, expected=None, counts=(1975, 200), table=TABLE):
    receipt = json.loads((folder / "hotpot-sources.json").read_text())
    if receipt != (expected or RECEIPT) or receipt["parquet"] != SHA256:
        raise ValueError("Unexpected CSV projection")
    async with registered_mcp_session() as session:
        texts, docs = await project(
            session,
            folder / "hotpot-documents.csv",
            receipt["documents"],
            ["id", "title", "text"],
        )
        queries, questions = await project(
            session,
            folder / "hotpot-questions.csv",
            receipt["questions"],
            ["id", "query"],
        )
        prompts = [{**r, "alternative": None} for _, _, r in queries]
        query_cost = await qa.batch_queries(session, prompts)
        segments = []
        for index, lines, row in texts:
            key = row["id"]
            if key != identity(row["title"]) or not row["text"].startswith(
                row["title"] + "\n"
            ):
                raise ValueError("Title projection mismatch")
            segments.append(
                {
                    "id": key,
                    "source": {
                        "source_id": key,
                        "document_id": key,
                        "parent_id": key,
                        "modality": "text",
                        "section": row["title"],
                        "revision": REVISION,
                        "locator": f"hotpot-documents.csv#record={index}&column=text",
                        "provenance": {
                            "dataset": SOURCE,
                            "lines": f"{lines[0]}-{lines[1]}",
                            "sha256": receipt["documents"],
                        },
                    },
                    "text": row["text"],
                    "derivation": "native_text",
                }
            )
        by_key = {s["id"]: s["text"] for s in segments}
        if (len(by_key), len({q["id"] for q in prompts})) != counts:
            raise ValueError("Missing documents or questions")
        chunks = []
        for group in qa.groups(segments, 64):
            out = await qa.checked_call(
                session,
                "chunk_v1",
                {
                    "segments": group,
                    "size": 900,
                    "overlap": 120,
                    "strategy": "recursive",
                },
            )
            if out["empty_segments"]:
                raise ValueError("Missing or blank source")
            for c in out["chunks"]:
                if c["text"] != by_key[c["source"]["source_id"]][c["start"] : c["end"]]:
                    raise ValueError("Changed source slice")
                chunks.append(c)
        results = []
        costs = []
        print(
            "CSV projection",
            len(texts),
            len(queries),
            "chunks",
            len(chunks),
            flush=True,
        )
        for group in qa.groups(chunks, 64):
            out = await qa.checked_call(
                session,
                "embed_chunks_v1",
                {
                    "chunks": group,
                    "policy": POLICY.model_dump(),
                    "expected_representation": prompts[0]["query_vector"][
                        "representation"
                    ],
                },
            )
            results.extend(out["items"])
            costs.append(out["execution"])
        return {
            "csv": {"documents": docs, "queries": questions},
            "sha256": receipt,
            "entries": {table: results},
            "queries": prompts,
            "representation": prompts[0]["query_vector"]["representation"],
            "costs": {
                name: {
                    "batches": len(items),
                    "loads": sum(x["models_loaded"] for x in items),
                    "ms": sum(x["elapsed_ms"] for x in items),
                    "peak_tree_kib": max(x["peak_tree_rss_kib"] for x in items),
                }
                for name, items in (("questions", query_cost), ("passages", costs))
            },
        }


RECEIPT = {
    "parquet": SHA256,
    "documents": "379770d1eb1c58c6960530bc02ba7b3ae7b456ccb0bc65950f5916f6817af209",
    "questions": "3901a11be854d80ae37fef35dfac9aad38edaaa1aafaae6e0ddb57dade15c82e",
    "references": "a3390f75144dccd5778f0df0e706a222a7773235a4721f749e31d54f9e9abd9b",
}


def covered(span, sources):
    """Test exact interval coverage. A gap of even one character is a miss."""
    key, start, end = span
    cursor = start
    for lower, upper in sorted(sources.get(key, ())):
        if lower > cursor:
            break
        cursor = max(cursor, upper)
        if cursor >= end:
            return True
    return False


def assess(candidates, targets):
    sources = {}
    ranked = []
    for c in candidates[:K]:
        key = c["source"]["source_id"]
        ranked.append(key)
        sources.setdefault(key, []).append((c["start"], c["end"]))
    parents = {key for key, _, _ in targets}
    exact = sum(covered(span, sources) for span in targets)
    return {
        **qa.scoring(ranked, parents, K),
        "documents_complete": int(parents <= sources.keys()),
        "sentences": len(targets),
        "sentences_covered": exact,
        "sentence_recall": exact / len(targets),
        "complete": int(exact == len(targets)),
    }


def title_matcher(entries):
    titles = {}
    for row in entries:
        source = row["candidate"]["source"]
        folded = source["section"].casefold()
        if len(folded) >= 4 and not folded.isnumeric():
            titles.setdefault(folded, set()).add(source["source_id"])
    names = {k: next(iter(v)) for k, v in titles.items() if len(v) == 1}
    choices = sorted(names, key=lambda s: (-len(s), s))
    pattern = re.compile(
        r"(?<!\w)(?:" + "|".join(re.escape(s) for s in choices) + r")(?!\w)"
    )

    def find(candidates):
        ignored = {c["source"]["source_id"] for c in candidates[:2]}
        linked = []
        for c in candidates[:2]:
            for match in pattern.finditer(c["text"].casefold()):
                target = names[match.group()]
                if target not in ignored and target not in linked:
                    linked.append(target)
        return linked[:4]

    return find


def verify_projection(hit, original, *, dense):
    """FTS-only rows have no vector score or representation attribution."""
    expected = (
        original
        if dense
        else {
            k: v
            for k, v in original.items()
            if k not in {"representation", "embedding_processing"}
        }
    )
    if hit != expected:
        raise ValueError("Projected version or source changed")


async def search(
    session, q, strategy, *, pool=POOL, limit=K, filters=None, rerank=False
):
    search = {
        "strategy": strategy,
        "query": q["query"],
        "pool_size": pool,
        "filters": filters or {},
    }
    if strategy != "lexical":
        search["vector"] = q["query_vector"]
    request = {
        "provider_id": TABLE,
        "query": q["query"],
        "search": search,
        "language": "en",
        "policy": POLICY.model_dump(),
        "limit": limit,
        "rerank": rerank,
    }
    reply = await session.call_tool("knowledge_v1", {"request": request})
    out = reply.structuredContent
    if reply.isError or not out or out["status"] not in ("ok", "insufficient_evidence"):
        raise ValueError("Missing complete retrieval stage")
    if rerank and out["hits"] and out["stages"].get("rerank", {}).get("status") != "ok":
        raise ValueError("Missing requested cross-encoder")
    for h in out["hits"]:
        dense = any(rank["channel"] == "dense" for rank in h["source_ranks"])
        if dense != ("representation" in h["candidate"]):
            raise ValueError("Incorrect channel attribution")
    return [h["candidate"] for h in out["hits"]]


async def expand(session, q, find):
    first = await search(session, q, "dense", pool=8, limit=8)
    links = find(first)
    follow = []
    for key in links:
        extra = await search(
            session, q, "dense", pool=2, limit=2, filters={"source_id": key}
        )
        if any(c["source"]["source_id"] != key for c in extra):
            raise ValueError("Out-of-scope link")
        follow.extend(extra)
    if not follow:
        return first[:K], len(links)
    # First match for each title precedes any second slice from that source.
    follow.sort(key=lambda c: (c["start"] > 0, links.index(c["source"]["source_id"])))
    rankings = [
        {"id": name, "channel": "provided", "hits": [{"candidate": c} for c in rows]}
        for name, rows in (("primary", first), ("linked", follow))
    ]
    out = await qa.checked_call(
        session,
        "knowledge_v1",
        {"rankings": rankings, "limit": K, "selection": "distinct_parents"},
    )
    return [hit["candidate"] for hit in out["hits"]], len(links)


async def evaluate(reader, bundle):
    entries = bundle["entries"]
    canonical = {r["candidate"]["id"]: r["candidate"] for r in entries[TABLE]}
    find = title_matcher(entries[TABLE])
    observations = []
    async with registered_mcp_session(
        reader, entries, profiles={TABLE: qa.PROFILE}
    ) as session:
        for index, q in enumerate(bundle["queries"]):
            for arm in ("lexical", "dense", "hybrid", "hybrid_reranked", "iterative"):
                start = time.perf_counter()
                lookups = 0
                if arm == "iterative":
                    hits, lookups = await expand(session, q, find)
                else:
                    hits = await search(
                        session,
                        q,
                        "hybrid" if arm == "hybrid_reranked" else arm,
                        rerank=arm == "hybrid_reranked",
                    )
                elapsed = round((time.perf_counter() - start) * 1000, 3)
                for hit in hits:
                    verify_projection(
                        hit,
                        canonical[hit["id"]],
                        dense=(
                            arm in {"dense", "iterative"} or "representation" in hit
                        ),
                    )
                observations.append(
                    {
                        "id": q["id"],
                        "arm": arm,
                        "elapsed_ms": elapsed,
                        "extra_lookups": lookups,
                        "ranked": [h["id"] for h in hits],
                    }
                )
            if (index + 1) % 25 == 0:
                print("Complete question sets", index + 1, flush=True)
    return observations


def evaluate_labels(bundle, references, observations):
    canonical = {r["candidate"]["id"]: r["candidate"] for r in bundle["entries"][TABLE]}
    rows = []
    for obs in observations:
        target = references[obs["id"]]
        candidates = [canonical[key] for key in obs["ranked"]]
        rows.append(
            {**obs, "type": target["type"], **assess(candidates, target["spans"])}
        )
    arms = ("lexical", "dense", "hybrid", "hybrid_reranked", "iterative")
    pairs = Counter((r["arm"], r["id"]) for r in rows)
    if set(pairs) != {(a, q) for a in arms for q in references} or any(
        v != 1 for v in pairs.values()
    ):
        raise ValueError("Incomplete paired evaluation")
    summary = []
    for group in (*TYPES, "all"):
        batch = [r for r in rows if group == "all" or r["type"] == group]
        base = {r["id"]: r["complete"] for r in batch if r["arm"] == "dense"}
        for arm in arms:
            samples = [r for r in batch if r["arm"] == arm]
            summary.append(
                {
                    "type": group,
                    "arm": arm,
                    **timing([s["elapsed_ms"] for s in samples]),
                    "extra_lookups": sum(s["extra_lookups"] for s in samples),
                    **{
                        k: sum(s[k] for s in samples)
                        for k in (
                            "sentences",
                            "sentences_covered",
                            "documents_complete",
                            "complete",
                        )
                    },
                    **{
                        k: round(sum(s[k] for s in samples) / len(samples), 6)
                        for k in (
                            "recall",
                            "precision",
                            "ndcg",
                            "mrr",
                            "sentence_recall",
                        )
                    },
                    "complete_gained_vs_dense": sum(
                        s["complete"] > base[s["id"]] for s in samples
                    ),
                    "complete_lost_vs_dense": sum(
                        s["complete"] < base[s["id"]] for s in samples
                    ),
                }
            )
    return summary


def run(folder, output, device, insert=False):
    from benchmarks.complex_databases import DOCS, provision

    bundle = json.loads((folder / "hotpot-index.json").read_text())
    if bundle["sha256"] != RECEIPT or len(bundle["entries"][TABLE]) != 2244:
        raise ValueError("Unexpected corpus")
    reader = provision(DOCS, bundle["entries"], insert=insert)
    with measured(device=device) as resources:
        observations = asyncio.run(evaluate(reader, bundle))
    (folder / "hotpot-ranks.json").write_text(
        json.dumps(observations, allow_nan=False) + "\n"
    )
    labels = folder / "hotpot-references.json"
    if digest(labels) != RECEIPT["references"]:
        raise ValueError("Invalid reference projection")
    summary = evaluate_labels(bundle, json.loads(labels.read_text()), observations)
    report = {
        "schema_version": 1,
        "source": SOURCE,
        "sha256": RECEIPT,
        "k": K,
        "pool": POOL,
        "chunks": len(bundle["entries"][TABLE]),
        "representation": bundle["representation"],
        "csv": bundle["csv"],
        "preparation": bundle["costs"],
        "prepare_resources": bundle["resources"],
        "resources": resources,
        "summary": summary,
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--create-new-fixture-table", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    folder = args.folder
    if not any((args.source, args.prepare, args.output)):
        parser.error("Choose --source, --prepare or --output")
    if args.source and flatten(args.source, folder) != RECEIPT:
        raise ValueError("CSV projection differs from pinned receipt")
    if args.prepare:
        with measured(device=args.measure_device) as resources:
            bundle = asyncio.run(prepare(folder))
        bundle["resources"] = resources
        (folder / "hotpot-index.json").write_text(
            json.dumps(bundle, allow_nan=False) + "\n"
        )
    if args.output:
        run(folder, args.output, args.measure_device, args.create_new_fixture_table)


if __name__ == "__main__":
    main()
