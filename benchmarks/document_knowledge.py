"""Paired synthetic document/retrieval campaign. Uses installed weights only."""

import argparse
import base64
import json
import math
import platform
import statistics
import tempfile
import time
from collections import defaultdict
from pathlib import Path

from fixtures.knowledge.documents import EN, GRID, NATIVE, PT, generate

from benchmarks.ranking_metrics import rank_metrics
from model_pool_mcp.chunking import chunk
from model_pool_mcp.contracts import Inputs, Policy, Request
from model_pool_mcp.knowledge import ProviderRegistry, compose, encode_chunks
from model_pool_mcp.knowledge_contracts import (
    ChunkRequest,
    EncodeChunksRequest,
    KnowledgeRequest,
)
from model_pool_mcp.retrieval import lexical
from model_pool_mcp.service import execute

FIXTURES = Path(__file__).resolve().parents[1] / "tests/fixtures/knowledge"
POLICY = Policy(max_threads=2, max_mib=6144, max_seconds=60)
REGISTRY = ProviderRegistry()


def elapsed(started):
    return round((time.perf_counter() - started) * 1000, 3)


def percentile(values, p):
    order = sorted(values)
    return order[math.ceil(p * len(order)) - 1] if order else None


def runtime(out, started):
    ops = out.get("operations", [])
    values = [op["peak_tree_rss_kib"] for op in ops if "peak_tree_rss_kib" in op]
    return {
        "status": out["status"],
        "errors": [
            error["code"]
            for error in (
                out.get("errors") or ([out["error"]] if out.get("error") else [])
            )
        ],
        "elapsed_ms": elapsed(started),
        "peak_tree_rss_kib": max(values, default=None),
        "revisions": [
            {
                "provider": op["provenance"].get("model", op["provenance"]["engine"]),
                "revision": op["provenance"]["revision"],
                "components": op["provenance"].get("components", {}),
                "dependencies": op["provenance"].get("dependencies", {}),
            }
            for op in ops
            if "provenance" in op
        ],
    }


def evidence_metrics(result, case, ids):
    row = {
        "support_correct": 0,
        "support_proposed": 0,
        "support_reference": 0,
        "contradiction_correct": 0,
        "contradiction_proposed": 0,
        "contradiction_reference": 0,
    }
    row.update(
        unavailable=result["stages"].get("nli", {}).get("status") != "ok",
        abstained=result["abstained"],
        unsupported_claims_accepted=0,
        conflicts_correct=0,
        conflicts_reference=0,
    )
    for judgment, gold in zip(result["claims"], case["claims"], strict=True):
        for kind in ("support", "contradiction"):
            expected = {ids[key] for key in gold[kind]}
            proposed = set(judgment[kind])
            row[kind + "_correct"] += len(expected & proposed)
            row[kind + "_proposed"] += len(proposed)
            row[kind + "_reference"] += len(expected)
        row["unsupported_claims_accepted"] += not gold["support"] and bool(
            judgment["support"]
        )
        if gold["support"] and gold["contradiction"]:
            row["conflicts_reference"] += 1
            row["conflicts_correct"] += judgment["status"] == "conflicting_evidence"
    return row


def ranked_record(name, out, case, ids, k, timing, base_peak):
    rows = out["hits"]
    values = [
        stage["peak_tree_rss_kib"]
        for stage in out["stages"].values()
        if "peak_tree_rss_kib" in stage
    ]
    if base_peak is not None:
        values.append(base_peak)
    gold = {ids[key]: value for key, value in case["relevant"].items()}
    item = {
        "stage": name,
        "query": case["id"],
        "language": case["language"],
        "answerable": bool(gold),
        "status": out["status"],
        "peak_tree_rss_kib": max(values, default=None),
        "elapsed_ms": round(timing, 3),
        **rank_metrics([r["candidate"]["id"] for r in rows], gold, k),
    }
    if out["claims"]:
        item["evidence"] = evidence_metrics(out, case, ids)
    return item


def evaluate_retrieval(repeats, k):
    data = json.loads((FIXTURES / "retrieval.json").read_text())
    out = chunk(
        ChunkRequest(
            segments=[
                {
                    "id": key,
                    "text": text,
                    "source": {"source_id": key, "document_id": doc, "page": page},
                    "metadata": {"language": language},
                }
                for key, language, doc, page, text in data["corpus"]
            ]
        )
    )
    chunks = out["chunks"]
    ids = {candidate["source"]["source_id"]: candidate["id"] for candidate in chunks}
    start = time.perf_counter()
    indexed = encode_chunks(EncodeChunksRequest(chunks=chunks, policy=POLICY))
    if indexed["status"] != "ok":
        raise RuntimeError(indexed.get("errors"))
    index_ms = elapsed(start)
    rep = indexed["representation"]
    single_ms = 0
    batch_parity = []
    for i in range(0, len(chunks), 4):
        group = chunks[i : i + 4]
        start = time.perf_counter()
        single = encode_chunks(
            EncodeChunksRequest(
                chunks=group, policy=POLICY, expected_representation=rep
            )
        )
        single_ms += elapsed(start)
        expected = {
            item["candidate"]["id"]: item["vector"] for item in indexed["items"]
        }
        batch_parity.extend(
            item["vector"] == expected[item["candidate"]["id"]]
            for item in single["items"]
        )

    candidate_rows = [item["candidate"] for item in indexed["items"]]
    vectors = [item["vector"] for item in indexed["items"]]
    texts = [row["text"] for row in candidate_rows]
    samples = []
    provenance = {}
    for trial in range(repeats):
        for case in (
            data["queries"][trial % 2 :: 2] + data["queries"][1 - trial % 2 :: 2]
        ):
            query, lang = case["query"], case["language"]
            start = time.perf_counter()
            review = {}
            sparse = lexical(query, texts, review=review)
            lex_ms = elapsed(start)
            start = time.perf_counter()
            encoded = execute(
                Request(
                    capabilities=["embed"],
                    language=lang,
                    policy=POLICY,
                    inputs=Inputs(texts=[query], embedding_role="query"),
                )
            )
            query_runtime = runtime(encoded, start)
            if encoded["status"] != "ok":
                raise RuntimeError(query_runtime)
            vector = encoded["result"]["vectors"][0]
            if (
                encoded["result"]["representation_id"] != rep["representation_id"]
                or encoded["result"]["dimension"] != rep["dimension"]
                or encoded["operations"][0]["provenance"]["revision"] != rep["revision"]
            ):
                raise ValueError("Query and passage representations differ")
            dense = [
                math.fsum(a * b for a, b in zip(vector, item, strict=True))
                for item in vectors
            ]
            dense_ms = elapsed(start)
            rankings = []
            for name, scores in (("lexical", sparse), ("dense", dense)):
                order = sorted(
                    range(len(scores)),
                    key=lambda i: (-scores[i], candidate_rows[i]["id"]),
                )
                ranks = {
                    "id": name,
                    "channel": name,
                    "hits": [
                        {"candidate": candidate_rows[i], "raw_score": scores[i]}
                        for i in order
                        if name == "dense" or scores[i] > 0
                    ],
                }
                if name == "dense":
                    ranks["representation"] = rep
                rankings.append(ranks)

            for name, ballot, rerank, verify, base_ms in (
                ("lexical", rankings[:1], False, False, lex_ms),
                ("dense", rankings[1:], False, False, dense_ms),
                ("hybrid", rankings, False, False, lex_ms + dense_ms),
                ("hybrid_rerank", rankings, True, False, lex_ms + dense_ms),
                ("hybrid_rerank_nli", rankings, True, True, lex_ms + dense_ms),
                (
                    "adaptive_lexical_stop",
                    rankings[:1] if review["stop"] else rankings,
                    False,
                    False,
                    lex_ms if review["stop"] else lex_ms + dense_ms,
                ),
            ):
                request = KnowledgeRequest(
                    query=query,
                    language=lang,
                    rankings=ballot,
                    limit=k,
                    rerank=rerank,
                    policy=POLICY,
                    claims=[
                        {"id": f"claim-{i}", "text": gold["text"]}
                        for i, gold in enumerate(case["claims"])
                    ]
                    if verify
                    else [],
                )
                start = time.perf_counter()
                response = compose(request, REGISTRY)
                for key, stage in response["stages"].items():
                    if stage.get("provenance"):
                        provenance[key] = stage["provenance"]
                row = ranked_record(
                    name,
                    response,
                    case,
                    ids,
                    k,
                    elapsed(start) + base_ms,
                    query_runtime["peak_tree_rss_kib"]
                    if len(ballot) > 1 or name == "dense"
                    else None,
                )
                row["lexical_stop"] = name == "adaptive_lexical_stop" and review["stop"]
                samples.append(row)

    aggregates = {}
    for name in dict.fromkeys(row["stage"] for row in samples):
        rows = [r for r in samples if r["stage"] == name]
        quality = {}
        for metric in ("precision", "recall", "mrr", "ndcg"):
            values = [
                r[metric] for r in rows if r["answerable"] and r[metric] is not None
            ]
            quality[metric] = statistics.mean(values)
        aggregates[name] = {
            **summarize(rows),
            **quality,
            "lexical_stops": sum(r["lexical_stop"] for r in rows),
        }
        evidence = [r["evidence"] for r in rows if "evidence" in r]
        if evidence:
            aggregates[name]["evidence_totals"] = {
                key: sum(r[key] for r in evidence) for key in evidence[0]
            }
    return {
        "k": k,
        "index": {
            "batch_12_ms": index_ms,
            "three_4_item_loads_ms": single_ms,
            "same_vectors_for_overlap": all(batch_parity),
            "representation": rep,
            "execution": indexed["execution"],
        },
        "provenance": provenance,
        "summary": aggregates,
        "samples": samples,
    }


def edits(expected, actual):
    row = list(range(len(actual) + 1))
    for i, first in enumerate(expected, 1):
        next_row = [i]
        for j, second in enumerate(actual, 1):
            next_row.append(
                min(row[j] + 1, next_row[-1] + 1, row[j - 1] + (first != second))
            )
        row = next_row
    return row[-1]


def text_scores(reference, text):
    expected = " ".join(reference.split())
    actual = " ".join(text.split())
    char_edits = edits(expected, actual)
    word_edits = edits(expected.split(), actual.split())
    return {
        "cer": char_edits / len(expected),
        "wer": word_edits / len(expected.split()),
        "exact_text": expected == actual,
    }


def summarize(rows):
    latency = [row["elapsed_ms"] for row in rows]
    peaks = [
        row["peak_tree_rss_kib"] for row in rows if row["peak_tree_rss_kib"] is not None
    ]
    return {
        "observations": len(rows),
        "p50_ms": percentile(latency, 0.50),
        "p95_ms": percentile(latency, 0.95),
        "peak_tree_rss_kib": max(peaks, default=None),
        "non_ok": sum(row["status"] != "ok" for row in rows),
    }


def evaluate_documents(repeats, paperless):
    samples = []
    with tempfile.TemporaryDirectory() as path:
        long_en = generate(path)
        references = {
            "native.pdf": ("en", NATIVE),
            "scanned.pdf": ("pt", PT),
            "hybrid.pdf": ("en", EN),
            "rotated.pdf": ("en", long_en),
            "skewed.pdf": ("en", long_en),
        }

        def read(name, cap, language, **kwargs):
            payload = base64.b64encode((Path(path) / name).read_bytes()).decode()
            start = time.perf_counter()
            out = execute(
                Request(
                    capabilities=[cap],
                    language=language,
                    policy=POLICY,
                    inputs=Inputs(file_type="pdf", file_b64=payload, **kwargs),
                )
            )
            return out, {"case": name, "capability": cap, **runtime(out, start)}

        for _ in range(repeats):
            for name, (lang, expected) in references.items():
                out, row = read(name, "read_page", lang, page_order="scan")
                row.update(text_scores(expected, out.get("result", {}).get("text", "")))
                row["quality"] = out.get("result", {}).get("quality")
                samples.append(row)
            _, row = read("blank.pdf", "read_page", "en", page_order="scan")
            row["expected_empty"] = row["errors"] == ["empty_document"]
            samples.append(row)
            for name, lang, page in (
                ("scanned.pdf", "pt", 1),
                ("combined.pdf", "en", 5),
            ):
                out, row = read(
                    name, "analyze_document", lang, document_pages=[page, page]
                )
                layout = out.get("result", {}).get("layout", {})
                blocks = layout.get("blocks", [])
                refs = [ref["page"] for block in blocks for ref in block["references"]]
                row["correct_page_references"] = bool(refs) and all(
                    n == page for n in refs
                )
                if page == 5:
                    expected = {
                        (i, j, value)
                        for i, values in enumerate(GRID)
                        for j, value in enumerate(values)
                    }
                    extracted = {
                        (cell["row"][0], cell["column"][0], cell["text"].strip())
                        for block in blocks
                        for cell in block.get("table", {}).get("cells", [])
                    }
                    row["cells"] = {
                        "reference": len(expected),
                        "extracted": len(extracted),
                        "exact_matches": len(expected & extracted),
                    }
                else:
                    text = " ".join(b.get("text", "") for b in blocks)
                    row.update(text_scores(PT, text))
                samples.append(row)

        for lang, line, expected in (
            (
                "pt",
                "Maria Silva trabalha na Universidade de Lisboa em Portugal.",
                {
                    "Maria Silva": "person",
                    "Universidade de Lisboa": "organization",
                    "Portugal": "country",
                },
            ),
            (
                "en",
                "Mary Smith works at the University of Oxford in England.",
                {
                    "Mary Smith": "person",
                    "University of Oxford": "organization",
                    "England": "country",
                },
            ),
        ):
            for _ in range(repeats):
                start = time.perf_counter()
                out = execute(
                    Request(
                        capabilities=["extract_entities"],
                        language=lang,
                        policy=POLICY,
                        inputs=Inputs(
                            text=line, labels=["person", "organization", "country"]
                        ),
                    )
                )
                predicted = {
                    (line[item["start"] : item["end"]], item["label"])
                    for item in out.get("result", {}).get("entities", [])
                }
                correct = len(predicted & set(expected.items()))
                samples.append(
                    {
                        "case": lang,
                        "capability": "extract_entities",
                        **runtime(out, start),
                        "span_precision": correct / len(predicted) if predicted else 0,
                        "span_recall": correct / len(expected),
                    }
                )

    groups = defaultdict(list)
    for row in samples:
        groups[row["capability"]].append(row)
    baseline = {}
    if paperless:
        supplied = json.loads(paperless.read_text())
        baseline = {
            name: text_scores(ref, supplied[name])
            for name, (_, ref) in references.items()
            if name in supplied
        }
    return {
        "samples": samples,
        "summary": {name: summarize(rows) for name, rows in groups.items()},
        "paperless": baseline or None,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--section", choices=["all", "retrieval", "documents"], default="all"
    )
    parser.add_argument("--repeat", type=int, default=2)
    parser.add_argument("--k", type=int, default=3)
    parser.add_argument("--paperless-export", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not 1 <= args.repeat <= 20 or not 1 <= args.k <= 16:
        parser.error("Use 1–20 repetitions and K between 1 and 16")
    report = {
        "schema_version": 1,
        "scope": "synthetic_smoke",
        "python": platform.python_version(),
        "machine": platform.machine(),
        "policy": POLICY.model_dump(),
        "vram": {"worker_gpu_enabled": False, "measured_mib": None},
        "external_generation": None,
        "repeat": args.repeat,
    }
    if args.section in ("all", "documents"):
        report["documents"] = evaluate_documents(args.repeat, args.paperless_export)
    if args.section in ("all", "retrieval"):
        report["retrieval"] = evaluate_retrieval(args.repeat, args.k)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    args.output.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
