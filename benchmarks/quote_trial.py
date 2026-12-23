"""Test one external, offline reader on the same top-five MCP lexical evidence."""

import argparse
import asyncio
import hashlib
import json
import tempfile
import time
from pathlib import Path

from benchmarks import answerability as study
from benchmarks import csv_records, parallel_qa, quote_reader
from benchmarks.campaign_report import timing
from benchmarks.complex_inputs import granted
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.resource_probe import measured

FAQUAD = "151a53fe71720a7d26024ea577f9edfd2b89d67bb7c05afbc843942cf3e7731e"
PROFILE = {
    "repository": quote_reader.REPO,
    "revision": quote_reader.REVISION,
    "files": quote_reader.FILES,
    "max_span_tokens": quote_reader.LIMIT,
    "threads": 2,
    "provider": "CPUExecutionProvider",
}


def native(path):
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != FAQUAD:
        raise ValueError("Unexpected FaQuAD release")
    rows = []
    for doc in json.loads(raw)["data"]:
        for p in doc["paragraphs"]:
            body = p["context"]
            if not all(study.spans(q, body) for q in p["qas"]):
                raise ValueError("Invalid answer reference")
            rows.append(
                (
                    "faquad",
                    "pt",
                    body,
                    [{**q, "is_impossible": False} for q in p["qas"]],
                )
            )
    if sum(len(r[-1]) for r in rows) != 63:
        raise ValueError("Missing FaQuAD question")
    return rows


async def pira(session, folder):
    rows = []
    stats = {}
    for split, expected in parallel_qa.SHA.items():
        data, summary = await csv_records.project(
            session,
            folder / f"pira-{split}.csv",
            expected,
            [
                "abstract",
                "abstract_translated_pt",
                "at_labels",
                "question_en_origin",
                "question_pt_origin",
            ],
            count=20,
        )
        stats[split] = summary
        for _, _, row in data:
            if row["at_labels"] not in {"0.0", "1.0"}:
                summary["unlabelled"] = summary.get("unlabelled", 0) + 1
                continue
            for lang in study.DATA:
                body = row["abstract" if lang == "en" else "abstract_translated_pt"]
                question = row[f"question_{lang}_origin"]
                if not body.strip() or not question.strip():
                    raise ValueError("Missing Pirá source")
                q = {"is_impossible": row["at_labels"] == "0.0", "question": question}
                rows.append(("pira", lang, body, [q]))
    if len(rows) != 780:
        raise ValueError("Wrong Pirá transfer population")
    return rows, stats


def exact_spans(q, body):
    result = set()
    for a, b in study.spans(q, body):
        piece = body[a:b]
        result.add((a + len(piece) - len(piece.lstrip()), a + len(piece.rstrip())))
    return result


async def evaluate_case(session, token, body, lang, q, reader):
    out, elapsed = await study.search(session, token, lang, q["question"])
    hits = out["hits"]
    refs = exact_spans(q, body)
    covered = study.locate(hits, body, study.spans(q, body))
    score = None
    exact = False
    overlap = False
    review = None
    count = 0
    if not out["abstained"]:
        started = time.perf_counter()
        score, a, b = reader.select(q["question"], hits)
        review = 1000 * (time.perf_counter() - started)
        if not (
            0 <= a < b <= len(body)
            and body[a:b].strip()
            and any(
                hit["candidate"]["start"] <= a < b <= hit["candidate"]["end"]
                for hit in hits
            )
        ):
            raise ValueError("Reader returned an uncited span")
        count = len(hits)
        exact = (a, b) in refs
        overlap = any(max(a, left) < min(b, right) for left, right in refs)
    return {
        "negative": q["is_impossible"],
        "contact": not out["abstained"],
        "cited": any(covered),
        "exact": exact,
        "overlap": overlap,
        "score": score,
        "evaluations": count,
        "search_ms": elapsed,
        "review_ms": review,
    }


async def evaluate(args):
    async with registered_mcp_session(queue_ms=10000) as session:
        transfers = {}
        if args.transfer:
            if not args.pira or not args.faquad:
                raise ValueError("Supply both independent inputs")
            samples, transfers = await pira(session, args.pira)
            samples.extend(native(args.faquad))
        else:
            datasets = study.read(args.folder)
            samples = study.pairs(datasets["en"], datasets["pt"])
        reader = quote_reader.QuoteReader(args.model)
        rows = []
        with tempfile.TemporaryDirectory(dir=args.folder) as temp:
            path = Path(temp) / "context.txt"
            for index, (split, lang, body, questions) in enumerate(samples):
                path.write_bytes(body.encode("utf-8"))
                with granted(path) as token:
                    for q in questions:
                        item = await evaluate_case(
                            session, token, body, lang, q, reader
                        )
                        rows.append({"split": split, "lang": lang, **item})
                if index % 100 == 1:
                    print("Paragraphs", index + 1, "questions", len(rows), flush=True)
    return rows, transfers


def summarize(rows, threshold):
    result = []
    for split, lang in sorted({(r["split"], r["lang"]) for r in rows}):
        group = [r for r in rows if r["lang"] == lang and r["split"] == split]
        for method, bound in (("positive", 0), ("calibrated", threshold)):
            selected = [r for r in group if r["contact"] and r["score"] > bound]
            judged = split != "pira"
            result.append(
                {
                    "split": split,
                    "language": lang,
                    "method": method,
                    "positives": sum(not r["negative"] for r in group),
                    "negatives": sum(r["negative"] for r in group),
                    "negative_contact": sum(
                        r["negative"] and r["contact"] for r in group
                    ),
                    "positive_contact": sum(
                        not r["negative"] and r["contact"] for r in group
                    ),
                    "available_spans": sum(r["contact"] and r["cited"] for r in group)
                    if judged
                    else None,
                    "false_accept": sum(r["negative"] for r in selected),
                    "positive_accept": sum(not r["negative"] for r in selected),
                    "exact": sum(r["exact"] for r in selected) if judged else None,
                    "overlap": sum(r["overlap"] for r in selected) if judged else None,
                }
            )
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--model", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    parser.add_argument(
        "--transfer", type=Path, help="Use fixed threshold from previous SQuAD report"
    )
    parser.add_argument("--pira", type=Path)
    parser.add_argument("--faquad", type=Path)
    args = parser.parse_args()
    threshold = None
    if args.transfer:
        previous = json.loads(args.transfer.read_text())
        if previous["model"] != PROFILE or previous["calls"] != 4808:
            raise ValueError("Unexpected threshold origin")
        threshold = previous["threshold_exclusive"]
    with measured(device=args.measure_device) as resources:
        rows, transfers = asyncio.run(evaluate(args))
    if threshold is None:
        threshold = study.cutoff(rows)
    report = {
        "schema_version": 1,
        "model": PROFILE,
        "scope": "client_review_only",
        "calls": len(rows),
        "pairs_scored": sum(r["evaluations"] for r in rows),
        "csv": transfers,
        "threshold_exclusive": threshold,
        "summary": summarize(rows, threshold),
        "search_stdio": timing([r["search_ms"] for r in rows]),
        "reader_offline": timing(
            [r["review_ms"] for r in rows if r["review_ms"] is not None]
        ),
        "resources": resources,
    }
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
