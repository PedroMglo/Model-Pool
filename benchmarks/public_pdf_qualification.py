"""Public PDF extraction, chunking and read-only pgvector qualification."""

import argparse
import asyncio
import base64
import hashlib
import json
import re
import subprocess
import tempfile
import time
import unicodedata
from collections import Counter
from pathlib import Path
from statistics import median

from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_pilot import POLICY
from benchmarks.public_postgres_pilot import setup
from benchmarks.ranking_metrics import rank_metrics
from model_pool_mcp.chunking import chunk
from model_pool_mcp.contracts import Request
from model_pool_mcp.knowledge import encode_chunks
from model_pool_mcp.knowledge_contracts import ChunkRequest, EncodeChunksRequest
from model_pool_mcp.service import execute

ASSETS = {
    "echr-pt": (
        "pt",
        [5, 6, 7, 8],
        "f613f212a3a6d276be976992c9796224cffadd6a1d50f5cb57c3492dc87f03d8",
        "https://www.echr.coe.int/documents/d/echr/convention_por",
    ),
    "apollo-presskit": (
        "en",
        [5, 6, 7, 8],
        "fcb1ae7a88e5251559dde0b7d51ec71f06795cf78f64491aa9594fdf9ca89334",
        "https://science.nasa.gov/wp-content/uploads/2023/09/Apollo_11.pdf",
    ),
    "paperless-table": (
        "en",
        [1],
        "45defa986c7f576d1243928126ad7dddc5deb915490a4b42d31c963076cffbe6",
        "https://www.w3.org/WAI/WCAG22/working-examples/pdf-table-headers/table-example-repaired.pdf",
    ),
    "complex-table": (
        "en",
        [1],
        "c0bd0fc65103f2528e2fd6ece4c2529cce9dbbbdc0d333dc0d7e538550cd46c7",
        "https://www.w3.org/WAI/WCAG21/working-examples/pdf-complex-table/complex-table.pdf",
    ),
}
TABLE_SAMPLES = {
    "paperless-table": [
        ["School", "First grade", "Second grade", "Third grade", "Fourth grade"],
        ["Elm Street", "23", "24", "26", "22"],
        ["Spruce Street", "25", "30", "26", "23"],
        ["Locust Street", "24", "28", "22", "27"],
        ["Maple Street", "26", "26", "21", "29"],
    ],
    "complex-table": [
        ["Blind", "5", "1", "4", "34.5%", "1199"],
        ["Dexterity", "5", "4", "1", "98.3%", "1672.1"],
    ],
}
# References identify physical PDF pages and short answer anchors, chosen
# from publisher text or a visual reading of the source before retrieval.
QUESTIONS = {
    "pt_forced_labour": (
        "echr-pt",
        5,
        "Em que disposição se proíbe o trabalho imposto a uma pessoa?",
        ["trabalho forçado"],
    ),
    "pt_custody": (
        "echr-pt",
        6,
        "Que informação deve ser comunicada a uma pessoa detida numa língua que compreenda?",
        ["razões", "prisão"],
    ),
    "pt_correspondence": (
        "echr-pt",
        7,
        "Qual a proteção dada às cartas e ao domicílio de uma pessoa?",
        ["domicílio", "correspondência"],
    ),
    "pt_assembly": (
        "echr-pt",
        8,
        "Os trabalhadores podem juntar-se a uma organização para defender os seus interesses?",
        ["sindicatos"],
    ),
    "en_launch": (
        "apollo-presskit",
        5,
        "What day was the three-person lunar mission expected to launch?",
        ["july 16"],
    ),
    "en_inscription": (
        "apollo-presskit",
        6,
        "What message about peaceful intent was inscribed on the mission plaque?",
        ["peace", "mankind"],
    ),
    "en_school": (
        "paperless-table",
        1,
        "How many pupils attend third grade at Elm Street School?",
        ["elm street", "26"],
    ),
    "en_study": (
        "complex-table",
        1,
        "What completion time was recorded for the Dexterity group?",
        ["dexterity", "1672.1"],
    ),
}
RELATION = "public_pdf_passages"
REVIEW_CASES = {
    "pt_forced_labour": (
        "fixed",
        [
            (
                "protection",
                "A Convenção proíbe o trabalho forçado.",
                "documentary_support",
            ),
            (
                "opposite",
                "A Convenção permite o trabalho forçado sem restrições.",
                "contradictory_evidence",
            ),
            (
                "unknown",
                "Em Portugal, as escolas arrendam computadores por 15 euros.",
                "insufficient_evidence",
            ),
        ],
    ),
    "en_school": (
        "layout",
        [
            (
                "count",
                "Elm Street School has 26 third-grade pupils.",
                "documentary_support",
            ),
            (
                "opposite",
                "Elm Street School has 50 third-grade pupils.",
                "contradictory_evidence",
            ),
            ("unknown", "Elm Street School opened in 1889.", "insufficient_evidence"),
        ],
    ),
    "en_inscription": (
        "fixed",
        [
            (
                "inscription",
                "The Apollo 11 plaque says the crew came in peace.",
                "documentary_support",
            ),
            ("unknown", "The plaque weighs 13 kilograms.", "insufficient_evidence"),
        ],
    ),
}


def payload(data):
    return base64.b64encode(data).decode()


def load(folder, key):
    filename = folder / (key + ".pdf")
    if filename.stat().st_size > 16_000_000:
        raise ValueError(f"Oversize PDF fixture: {key}")
    data = filename.read_bytes()
    if (
        not data.startswith(b"%PDF-")
        or hashlib.sha256(data).hexdigest() != ASSETS[key][2]
    ):
        raise ValueError(f"Unverified PDF fixture: {key}")
    return data


def run_asset(capability, language, **inputs):
    started = time.perf_counter()
    out = execute(
        Request(
            capabilities=[capability], language=language, inputs=inputs, policy=POLICY
        )
    )
    ops = out.get("operations", [])
    receipt = {
        "status": out["status"],
        "errors": [item["code"] for item in out.get("errors", [])],
        "elapsed_ms": round(1000 * (time.perf_counter() - started), 3),
        "peak_tree_rss_kib": max(
            (row.get("peak_tree_rss_kib", 0) for row in ops), default=0
        ),
    }
    return out, receipt


def normalize(value):
    return " ".join(unicodedata.normalize("NFC", value).casefold().split())


def contains(value, terms):
    text = normalize(value)
    return all(
        re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text) for term in terms
    )


def table_segments(block):
    cells = block["table"]["cells"]
    headers = [
        cell["text"] for cell in cells if cell["column_header"] and cell["text"].strip()
    ]
    prefix = " | ".join(headers)
    for index in range(block["table"]["rows"]):
        values = [
            cell["text"]
            for cell in cells
            if cell["row"][0] <= index < cell["row"][1] and cell["text"].strip()
        ]
        if values:
            yield index, " | ".join([prefix, *values]) if prefix else " | ".join(values)


def table_quality(blocks, key):
    tables = [block["table"] for block in blocks if "table" in block]
    rows = [
        " | ".join(
            cell["text"]
            for cell in table["cells"]
            if cell["row"][0] <= index < cell["row"][1]
        )
        for table in tables
        for index in range(table["rows"])
    ]
    expected = TABLE_SAMPLES[key]
    stats = {
        "row_reference_matches": sum(
            any(
                contains(candidate, [normalize(term) for term in row])
                for candidate in rows
            )
            for row in expected
        ),
        "row_reference_count": len(expected),
    }
    if key == "paperless-table":
        reference = {
            (i, j, normalize(value))
            for i, row in enumerate(expected)
            for j, value in enumerate(row)
        }
        actual = {
            (cell["row"][0], cell["column"][0], normalize(cell["text"]))
            for table in tables
            for cell in table["cells"]
            if cell["row"][1] - cell["row"][0]
            == cell["column"][1] - cell["column"][0]
            == 1
        }
        stats.update(
            exact_grid_cells=len(actual & reference),
            reference_grid_cells=len(reference),
        )
    return stats


def segments_for_documents(folder):
    states, fixed, layout_segments = [], [], []
    for key, (language, pages, checksum, link) in ASSETS.items():
        data = payload(load(folder, key))
        source = {
            "source_id": key,
            "document_id": key,
            "modality": "text",
            "revision": checksum,
            "locator": link,
        }
        for page in pages:
            out, receipt = run_asset(
                "read_page",
                language,
                file_type="pdf",
                file_b64=data,
                page_order="scan",
                page=page,
            )
            result = out.get("result") or {}
            states.append(
                {
                    "source": key,
                    "page": page,
                    "action": "read_page",
                    **receipt,
                    "page_kind": result.get("page_kind"),
                    "method": result.get("method"),
                    "characters": len(result.get("text", "")),
                    "quality": result.get("quality"),
                }
            )
            if result.get("text"):
                fixed.append(
                    {
                        "id": f"{key}:{page}",
                        "source": {**source, "page": page},
                        "text": result["text"],
                        "derivation": "native_text"
                        if result["method"] == "pdfium_text"
                        else "ocr",
                    }
                )
        out, receipt = run_asset(
            "analyze_document",
            language,
            file_type="pdf",
            file_b64=data,
            document_pages=[pages[0], pages[-1]],
        )
        layout = (out.get("result") or {}).get("layout") or {}
        blocks = layout.get("blocks", [])
        row = {
            "source": key,
            "action": "analyze_document",
            **receipt,
            "blocks": len(blocks),
            "pages_without_text": layout.get("pages_without_text"),
            "referenced_pages": sorted(
                {r["page"] for b in blocks for r in b["references"]}
            ),
        }
        if key in TABLE_SAMPLES:
            row.update(table_quality(blocks, key))
        states.append(row)
        for block in blocks:
            referenced_pages = {ref["page"] for ref in block["references"]}
            if len(referenced_pages) != 1:
                continue
            page = next(iter(referenced_pages))
            section = {
                **source,
                "page": page,
                "parent_id": f"{key}:{page}:{block['id']}",
            }
            if "table" in block:
                for index, value in table_segments(block):
                    layout_segments.append(
                        {
                            "id": f"{section['parent_id']}:row{index}",
                            "source": section,
                            "text": value,
                            "derivation": "structured_record",
                            "quality": {"text_view": "inferred_table_row"},
                        }
                    )
            elif block.get("text", "").strip():
                layout_segments.append(
                    {
                        "id": section["parent_id"],
                        "source": section,
                        "text": block["text"],
                        "quality": {"text_view": "inferred_layout_block"},
                    }
                )
    return states, fixed, layout_segments


def index_arms(folder):
    states, plain, layout = segments_for_documents(folder)
    arms = {"fixed": plain, "recursive": plain, "layout": layout}
    entries, metrics = [], {}
    for arm, segments in arms.items():
        candidates = []
        for pos in range(0, len(segments), 32):
            rows = [
                {**seg, "id": f"{arm}:{seg['id']}", "metadata": {"arm": arm}}
                for seg in segments[pos : pos + 32]
            ]
            candidates.extend(
                chunk(
                    ChunkRequest(
                        segments=rows,
                        size=560,
                        overlap=64,
                        strategy="fixed" if arm == "fixed" else "recursive",
                    )
                )["chunks"]
            )
        metric = {
            "chunks": len(candidates),
            "characters": sum(len(row["text"]) for row in candidates),
        }
        start = time.perf_counter()
        for pos in range(0, len(candidates), 48):
            out = encode_chunks(
                EncodeChunksRequest(chunks=candidates[pos : pos + 48], policy=POLICY)
            )
            if out["status"] != "ok":
                raise RuntimeError(out["errors"])
            entries.extend(out["items"])
        metric["encoding_ms"] = round((time.perf_counter() - start) * 1000, 3)
        metrics[arm] = metric
    return {"extraction": states, "chunking": metrics, "entries": entries}


def edits(left, right):
    previous = list(range(len(right) + 1))
    for pos, a in enumerate(left, 1):
        row = [pos]
        for j, b in enumerate(right, 1):
            row.append(min(row[-1] + 1, previous[j] + 1, previous[j - 1] + (a != b)))
        previous = row
    return previous[-1]


def errors(reference, prediction):
    ref, pred = normalize(reference), normalize(prediction)
    expected, observed = ref.split(), pred.split()
    shared = sum((Counter(expected) & Counter(observed)).values())
    return {
        "cer": edits(ref, pred) / len(ref),
        "wer": edits(expected, observed) / len(expected),
        "unordered_word_recall": shared / len(expected),
    }


def paired_ocr(folder, paperless_image):
    from PIL import Image

    measurements = []
    for key, page in (("echr-pt", 7), ("paperless-table", 1), ("apollo-presskit", 6)):
        path = folder / (key + ".pdf")
        lang = ASSETS[key][0]
        load(folder, key)
        reference = subprocess.run(
            ["pdftotext", "-f", str(page), "-l", str(page), path, "-"],
            capture_output=True,
            check=True,
            timeout=30,
            text=True,
        ).stdout
        with tempfile.TemporaryDirectory() as work:
            output = Path(work) / "page"
            subprocess.run(
                [
                    "pdftoppm",
                    "-f",
                    str(page),
                    "-l",
                    str(page),
                    "-scale-to",
                    "1800",
                    "-png",
                    "-singlefile",
                    path,
                    output,
                ],
                capture_output=True,
                check=True,
                timeout=30,
            )
            with Image.open(output.with_suffix(".png")) as bitmap:
                bitmap.convert("RGB").save(output.with_suffix(".pdf"), resolution=170)
            raster = output.with_suffix(".pdf").read_bytes()
        out, stat = run_asset(
            "read_page",
            lang,
            page=1,
            page_order="scan",
            file_type="pdf",
            file_b64=payload(raster),
        )
        row = {
            "source": key,
            "page": page,
            "input": "1800px raster derivative",
            "text_reference": "publisher PDF text through Poppler",
            "model_pool": stat,
        }
        prediction = (out.get("result") or {}).get("text", "")
        if key == "apollo-presskit":
            anchors = ["here men from the planet earth", "peace for all mankind"]
            row["text_reference"] = (
                "two visually verified anchors; legacy OCR layer is noisy"
            )
            stat["matched_anchors"] = sum(
                contains(prediction, [term]) for term in anchors
            )
        else:
            stat.update(errors(reference, prediction))
        if paperless_image:
            started = time.perf_counter()
            result = subprocess.run(
                [
                    "docker",
                    "run",
                    "-i",
                    "--rm",
                    "--pull",
                    "never",
                    "--network",
                    "none",
                    "--read-only",
                    "--memory",
                    "768m",
                    "--cpus",
                    "2",
                    "--tmpfs",
                    "/tmp:rw,size=192m",
                    "--entrypoint",
                    "ocrmypdf",
                    paperless_image,
                    "--jobs",
                    "2",
                    "--output-type",
                    "pdfa",
                    "--rotate-pages",
                    "--deskew",
                    "--optimize",
                    "0",
                    "-l",
                    "por" if lang == "pt" else "eng",
                    "-",
                    "-",
                ],
                input=raster,
                capture_output=True,
                check=True,
                timeout=65,
            )
            text = subprocess.run(
                ["pdftotext", "-", "-"],
                input=result.stdout,
                capture_output=True,
                check=True,
                timeout=20,
            ).stdout.decode()
            measure = {
                "elapsed_ms": round((time.perf_counter() - started) * 1000, 3),
                "output_bytes": len(result.stdout),
                "bytes_in": len(raster),
            }
            if key == "apollo-presskit":
                measure["matched_anchors"] = sum(
                    contains(text, [term]) for term in anchors
                )
            else:
                measure.update(errors(reference, text))
            row["paperless_ocr_engine"] = measure
        measurements.append(row)
    return measurements


async def review_claims(session, batch, vectors):
    results = []
    for key, (arm, claims) in REVIEW_CASES.items():
        source, page, query, _ = QUESTIONS[key]
        request = {
            "provider_id": RELATION,
            "query": query,
            "search": {
                "strategy": "dense",
                "vector": vectors[key],
                "query": query,
                "filters": {
                    "source_id": source,
                    "page": page,
                    "metadata": {"arm": arm, "evaluation_batch": batch},
                },
            },
            "claims": [{"id": name, "text": text} for name, text, _ in claims],
            "policy": POLICY.model_dump(),
        }
        for limit, rerank in ((4, False), (2, True)):
            out = (
                await session.call_tool(
                    "knowledge_v1",
                    {"request": {**request, "limit": limit, "rerank": rerank}},
                )
            ).structuredContent
            if out["status"] != "ok":
                raise RuntimeError(out)
            reference = {name: expected for name, _, expected in claims}
            results.append(
                {
                    "case": key,
                    "limit": limit,
                    "rerank": rerank,
                    "stage": out["stages"].get("nli"),
                    "scope": {"source": source, "page": page},
                    "claims": [
                        {
                            "id": row["claim"]["id"],
                            "expected": reference[row["claim"]["id"]],
                            "judgment": row["status"],
                            "checked_excerpts": len(row["checks"]),
                        }
                        for row in out["claims"]
                    ],
                }
            )
    return results


async def retrieve(reader, tables, batch, vectors):
    rows = []
    corpus = [row["candidate"] for row in tables[RELATION]]
    async with registered_mcp_session(reader, tables) as session:
        for key, (source, page, query, terms) in QUESTIONS.items():
            for arm, strategy, rerank in (
                ("recursive", "dense", False),
                ("recursive", "lexical", False),
                ("recursive", "hybrid", False),
                ("recursive", "hybrid", True),
                ("fixed", "dense", False),
                ("layout", "dense", False),
            ):
                gold = {
                    row["id"]: 1
                    for row in corpus
                    if row["metadata"]["arm"] == arm
                    and row["source"]["source_id"] == source
                    and row["source"]["page"] == page
                }
                search = {
                    "strategy": strategy,
                    "query": query,
                    "filters": {"metadata": {"evaluation_batch": batch, "arm": arm}},
                }
                if strategy != "lexical":
                    search["vector"] = vectors[key]
                started = time.perf_counter()
                response = (
                    await session.call_tool(
                        "knowledge_v1",
                        {
                            "request": {
                                "provider_id": RELATION,
                                "query": query,
                                "search": search,
                                "rerank": rerank,
                                "limit": 4,
                                "policy": POLICY.model_dump(),
                            }
                        },
                    )
                ).structuredContent
                if response["status"] not in ("ok", "insufficient_evidence"):
                    raise RuntimeError(response)
                selected = [row["candidate"] for row in response["hits"]]
                elapsed = round((time.perf_counter() - started) * 1000, 3)
                ids = [row["id"] for row in selected]
                rows.append(
                    {
                        "query_id": key,
                        "chunking": arm,
                        "retrieval": strategy,
                        "rerank": rerank,
                        **rank_metrics(ids, gold, 4),
                        "elapsed_ms": elapsed,
                        "page_available": bool(gold),
                        "answer_anchor_at_4": any(
                            row["id"] in gold and contains(row["text"], terms)
                            for row in selected
                        ),
                    }
                )
        reviews = await review_claims(session, batch, vectors)
    return rows, reviews


def live(admin, reader, database, bundle):
    import psycopg

    batch = hashlib.sha256(
        json.dumps(bundle["entries"], sort_keys=True).encode()
    ).hexdigest()[:20]
    tables = {RELATION: bundle.pop("entries")}
    for row in tables[RELATION]:
        row["candidate"]["metadata"]["evaluation_batch"] = batch
    dimension = tables[RELATION][0]["candidate"]["representation"]["dimension"]
    with psycopg.connect(reader, connect_timeout=3) as read:
        db, role = read.execute("SELECT current_database(), current_user").fetchone()
        if db != database:
            raise ValueError("Reader selected another database")
    with psycopg.connect(admin, connect_timeout=3) as writer:
        writer.execute("SET LOCAL lock_timeout = '2s'")
        writer.execute("SET LOCAL statement_timeout = '10s'")
        setup(writer, database, role, tables, relations={RELATION: dimension})
    vectors = bundle.pop("query_vectors")
    rows, reviews = asyncio.run(retrieve(reader, tables, batch, vectors))
    arms = {(r["chunking"], r["retrieval"], r["rerank"]) for r in rows}
    summary = []
    for chunking, strategy, rerank in sorted(arms):
        values = [
            r
            for r in rows
            if (r["chunking"], r["retrieval"], r["rerank"])
            == (chunking, strategy, rerank)
        ]
        summary.append(
            {
                "chunking": chunking,
                "retrieval": strategy,
                "rerank": rerank,
                "queries": len(values),
                "answer_anchor_at_4": sum(r["answer_anchor_at_4"] for r in values),
                "page_available": sum(r["page_available"] for r in values),
                "ndcg_at_4": sum(r["ndcg"] or 0 for r in values) / len(values),
                "wall_p50_ms": median(r["elapsed_ms"] for r in values),
                "wall_p95_ms": max(r["elapsed_ms"] for r in values),
            }
        )
    return {
        **bundle,
        "schema_version": 1,
        "evaluation_batch": batch,
        "rows": len(tables[RELATION]),
        "summary": summary,
        "retrieval_samples": rows,
        "claim_review": reviews,
    }


def prepare(folder, paperless_image=None, *, measured_ocr=None):
    ocr = paired_ocr(folder, paperless_image) if measured_ocr is None else measured_ocr
    bundle = index_arms(folder)
    bundle["paired_ocr"] = ocr
    bundle["public_sources"] = ASSETS
    queries = {}
    for key, (source, _, query, _) in QUESTIONS.items():
        response, _ = run_asset(
            "embed", ASSETS[source][0], texts=[query], embedding_role="query"
        )
        result = response["result"]
        queries[key] = {
            "values": result["vectors"][0],
            "modality": "text",
            "representation": {
                "representation_id": result["representation_id"],
                "revision": response["operations"][0]["provenance"]["revision"],
                "dimension": result["dimension"],
            },
        }
    return {**bundle, "query_vectors": queries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    prep = sub.add_parser("prepare")
    prep.add_argument("--assets", required=True, type=Path)
    baseline = prep.add_mutually_exclusive_group()
    baseline.add_argument("--paperless-image")
    baseline.add_argument("--paired-ocr-file", type=Path)
    db = sub.add_parser("live")
    db.add_argument("--bundle", type=Path, required=True)
    db.add_argument("--admin-dsn-file", type=Path, required=True)
    db.add_argument("--reader-dsn-file", type=Path, required=True)
    db.add_argument("--expected-database", required=True)
    for mode in (prep, db):
        mode.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    result = (
        prepare(
            args.assets,
            args.paperless_image,
            measured_ocr=json.loads(args.paired_ocr_file.read_text())
            if args.paired_ocr_file
            else None,
        )
        if args.action == "prepare"
        else live(
            args.admin_dsn_file.read_text().strip(),
            args.reader_dsn_file.read_text().strip(),
            args.expected_database,
            json.loads(args.bundle.read_text()),
        )
    )
    args.output.write_text(
        json.dumps(result, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
