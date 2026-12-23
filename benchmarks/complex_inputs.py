"""Real MCP source reading and encoding for the constructed cross-source trial."""

import argparse
import asyncio
import json
import re
from collections import Counter, defaultdict
from contextlib import contextmanager
from pathlib import Path

from benchmarks import complex_sources as inputs
from benchmarks import parallel_qa as qa
from benchmarks.csv_records import project
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_pilot import POLICY, query_vector
from benchmarks.resource_probe import measured
from model_pool_mcp.references import grant, revoke

DOCUMENTS = "complex_documents_v1"
RECORDS = "complex_records_v1"
TIMELINE = "complex_timeline_v1"
FRAMES = "complex_frames_v1"
TABLES = {
    DOCUMENTS: ["fee", "surcharge", "credit"],
    RECORDS: ["manifest", "rate"],
    TIMELINE: ["sign", "radio"],
}

SINGLE = {
    "pt": (
        (
            "Quanto custa a transferência {} em cêntimos com a tarifa do mês, manuseamento, suplemento e crédito? "
            "Confirma a porta apenas se o painel e o anúncio de voz coincidirem. Indica conflitos ou dados em falta."
        ),
        (
            "Posso aceitar a reserva {}? Cruza a linha do manifesto com a tabela válida, a taxa fixa e os dois avisos de zona. "
            "Dá o total em cêntimos e compara a indicação do vídeo com a gravação da rota."
        ),
    ),
    "en": (
        (
            "What is the total in cents for transfer {} after monthly pricing, handling, surcharge and credit? "
            "Confirm a gate only if the display and the radio announcement agree. Flag conflicts or missing records."
        ),
        (
            "May I accept booking {}? Match the manifest row to the effective rate sheet, handling and both zone notices. "
            "Give the total in cents and compare the video sign with the voice recording for this route."
        ),
    ),
}
DOUBLE = {
    "pt": "Entre {} e {}, qual custa mais e por quantos cêntimos? Usa a tabela do mês, a taxa fixa e os dois avisos de zona para cada transferência. Exige acordo entre vídeo e áudio para ambas. Suspende se faltar informação ou houver conflito.",
    "en": "Between {} and {}, which costs more and by how many cents? Apply the price sheet for each month, the handling fee and both zone notices. Require the sign and the recording to agree on each gate. Withhold the comparison if information is missing or conflicting.",
}
PAIRS = (
    (6101, 6107),
    (6102, 6103),
    (6108, 6119),
    (6104, 6102),
    (6113, 6114),
    (6116, 6117),
)


def questions():
    rows = []
    for language in ("pt", "en"):
        for i in range(6101, 6121):
            rows.append(SINGLE[language][i % 2].format(f"EX-{i}"))
        for a, b in PAIRS:
            rows.append(DOUBLE[language].format(f"EX-{a}", f"EX-{b}"))
    return [
        {
            "id": i + 1,
            "language": "pt" if i < len(rows) // 2 else "en",
            "query": q,
            "alternative": None,
        }
        for i, q in enumerate(rows)
    ]


def visual_prompt(q):
    identifiers = re.findall(r"\bEX-\d+\b", q["query"])
    if not identifiers:
        raise ValueError("Missing visual query scope")
    if q["language"] == "pt":
        return "O painel de chegadas com a porta indicada para " + " e ".join(
            identifiers
        )
    return "An arrivals sign with the gate for " + " and ".join(identifiers)


@contextmanager
def granted(path):
    token = grant(path, ttl=300)["file_ref"]
    try:
        yield token
    finally:
        revoke(token)


def reference(name, hashes, modality, **fields):
    return {
        "provenance": {},
        "source_id": name,
        "document_id": name,
        "revision": hashes[name],
        "modality": modality,
        **fields,
    }


def segment(kind, text, source, derivation, *, keys=None, observed=None):
    """Only keys actually parsed from the selected input go into search metadata."""
    key = source.get("locator") or source.get("segment_id") or "page"
    fields = {
        "id": f"{source['source_id']}-{key}",
        "text": text,
        "source": source,
        "derivation": derivation,
        "metadata": {"kind": kind, **(keys or {})},
    }
    if observed is not None:
        for field in ("model", "model_revision", "quality", "related_ids"):
            if field in observed:
                fields[field] = observed[field]
    return fields


async def analysis(session, token, capability, **data):
    return await qa.checked_call(
        session,
        "analyze",
        {
            "file_ref": token,
            "capabilities": [capability],
            "inputs": data,
            "language": "en",
            "policy": POLICY.model_dump(),
        },
    )


async def documents(session, folder, hashes, report):
    segments = []
    kinds = Counter()
    for name in ("handbook.pdf", "notice.pdf"):
        with granted(folder / name) as token:
            pages = (await analysis(session, token, "count_pages"))["result"]["pages"]
            for page in range(1, pages + 1):
                out = await analysis(
                    session, token, "read_page", page=page, page_order="scan"
                )
                r = out["result"]
                if (
                    r["truncated"]
                    or r["page"] != page
                    or r["pages"] != pages
                    or not r["text"].strip()
                ):
                    raise ValueError("Incomplete PDF page")
                kinds[r["page_kind"]] += 1
                src = reference(name, hashes, "text", page=page, locator=f"page={page}")
                month = re.search(r"period (\d{4}-\d{2})", r["text"])
                kind = "fee" if name == "handbook.pdf" else "surcharge"
                observed = {"quality": {"page_kind": r["page_kind"]}}
                op = out["operations"][0]["provenance"]
                if op.get("id") and op.get("revision"):
                    observed.update(model=op["id"], model_revision=op["revision"])
                segments.append(
                    segment(
                        kind,
                        r["text"],
                        src,
                        "native_text" if r["page_kind"] == "native" else "ocr",
                        keys={"month": month[1]} if month else {},
                        observed=observed,
                    )
                )
    report["pdf_pages"] = dict(kinds)
    return segments


async def records(session, folder, hashes, report):
    name = "manifest.csv"
    rows, report["csv"] = await project(
        session,
        folder / name,
        hashes[name],
        inputs.COLUMNS,
        count=37,
    )
    segments = []
    for index, lines, row in rows:
        src = reference(
            name,
            hashes,
            "structured",
            locator=f"record={index}",
            provenance={"lines": f"{lines[0]}-{lines[1]}"},
        )
        # Keep the projected row lossless, including newlines inside quoted fields.
        text = json.dumps(row, ensure_ascii=False)
        segments.append(
            segment(
                "manifest",
                text,
                src,
                "structured_record",
                keys={"ticket": row["ticket"]},
            )
        )
    name = "prices.xlsx"
    cursor = {"sheet": 1, "first_row": 1, "row_count": 10}
    seen = set()
    formulas = 0
    with granted(folder / name) as token:
        while cursor:
            pos = (cursor["sheet"], cursor["first_row"])
            if pos in seen or len(seen) >= 30:
                raise ValueError("Invalid worksheet cursor")
            seen.add(pos)
            sheet = (await analysis(session, token, "read_sheet", sheet_window=cursor))[
                "result"
            ]
            month = sheet["sheet"]["title"]
            cells = defaultdict(dict)
            for cell in sheet["cells"]:
                formulas += cell["type"] == "formula"
                cells[cell["row"]][cell["column"]] = cell
            for index, entry in cells.items():
                if index == 1:
                    continue
                if entry[2]["type"] != "number":
                    raise ValueError("Non-numeric rate")
                product = entry[1]["value"]
                rate = entry[2]["value"]
                src = reference(
                    name,
                    hashes,
                    "structured",
                    section=month,
                    locator=f"{month}!A{index}:B{index}",
                )
                segments.append(
                    segment(
                        "rate",
                        f"Period {month}. Class {product}. Unit price {rate} cents.",
                        src,
                        "structured_record",
                        keys={"month": month, "class": product},
                    )
                )
            cursor = sheet["next_window"]
    report["xlsx"] = {"windows": len(seen), "inert_formulas": formulas}
    return segments


def route(text, kind):
    raw = " ".join(re.findall(r"[a-z]+", text.lower()))
    expression = {
        "sign": r"([a-z]+) gate ([a-z]+)",
        "radio": r"for ([a-z]+) use the ([a-z]+) gate",
    }[kind]
    found = re.fullmatch(expression, raw)
    return found.groups() if found else (None, None)


async def media(session, folder, hashes, report):
    segments = []
    frames = []
    counts = Counter()
    for name in inputs.FILES[4:]:
        mod, cap = {
            ".png": ("image", "ocr"),
            ".wav": ("audio", "transcribe"),
            ".mp4": ("video", "analyze_video"),
        }[Path(name).suffix]
        video = mod == "video"
        src = reference(name, hashes, mod)
        with granted(folder / name) as token:
            out = await qa.checked_call(
                session,
                "observe_media_v1",
                {
                    "source": src,
                    "include_scene_evidence": video,
                    "analysis": {
                        "capabilities": [cap],
                        "file_ref": token,
                        "language": "en",
                        "policy": {
                            **POLICY.model_dump(),
                            "exclude": ["detect_objects", "transcribe"]
                            if video
                            else [],
                        },
                        "inputs": {
                            "video_sampling": "scene",
                            "video_cut_mode": "sensitive",
                            "video_embeddings": True,
                        }
                        if video
                        else {},
                    },
                },
            )
        if out.get("coverage", {}).get("truncated"):
            raise ValueError("Media truncation")
        for item in out["items"]:
            c = item["candidate"]
            counts[mod + "_" + c["derivation"]] += 1
            if c["derivation"] == "direct_observation" and "vector" in item:
                frames.append(item)
            if c["derivation"] not in {"ocr", "transcript"}:
                continue
            if c.get("quality", {}).get("truncated") == "true":
                raise ValueError("Truncated text")
            kind = {"image": "credit", "video": "sign", "audio": "radio"}[mod]
            city = route(c["text"], kind)[0] if kind != "credit" else None
            segments.append(
                segment(
                    kind,
                    c["text"],
                    c["source"],
                    c["derivation"],
                    keys={"city": city} if city else {},
                    observed=c,
                )
            )
    report["media"] = dict(counts)
    return segments, frames


async def encode(session, segments, rep):
    rows = []
    for group in qa.groups(segments, 64):
        result = await qa.checked_call(
            session,
            "chunk_v1",
            {
                "segments": group,
                "size": 900,
                "overlap": 0,
                "strategy": "recursive",
            },
        )
        if result["empty_segments"] or len(result["chunks"]) != len(group):
            raise ValueError("Missing or split record")
        for c, original in zip(result["chunks"], group, strict=True):
            if (
                c["source"] != original["source"]
                or c["text"] != original["text"]
                or c["metadata"] != original["metadata"]
            ):
                raise ValueError(f"Record projection changed for {original['id']}")
        out = await qa.checked_call(
            session,
            "embed_chunks_v1",
            {
                "chunks": result["chunks"],
                "expected_representation": rep,
                "policy": POLICY.model_dump(),
            },
        )
        rows.extend(out["items"])
    return rows


async def prepare(folder):
    hashes = json.loads((folder / "inventory.json").read_text())
    if hashes != {name: inputs.digest(folder / name) for name in inputs.FILES}:
        raise ValueError("Inconsistent source inventory")
    report = {"input_files": len(hashes)}
    async with registered_mcp_session() as session:
        passages = await documents(session, folder, hashes, report)
        passages.extend(await records(session, folder, hashes, report))
        extra, frames = await media(session, folder, hashes, report)
        passages.extend(extra)
        prompts = questions()
        await qa.batch_queries(session, prompts)
        # One visual representation per prompt. Search the independent frame
        # table as an extra arm. No visual result can stand in for a transcript.
        for q in prompts:
            q["visual_prompt"] = visual_prompt(q)
            result = await qa.checked_call(
                session,
                "analyze",
                {
                    "capabilities": ["embed_visual_query"],
                    "language": q["language"],
                    "inputs": {"query": q["visual_prompt"]},
                    "policy": POLICY.model_dump(),
                },
            )
            q["visual"] = query_vector(result, "text")
        text = await encode(
            session, passages, prompts[0]["query_vector"]["representation"]
        )
        tables = {
            name: [x for x in text if x["candidate"]["metadata"]["kind"] in kinds]
            for name, kinds in TABLES.items()
        }
        tables[FRAMES] = frames
        identifiers = [r["candidate"]["id"] for rows in tables.values() for r in rows]
        if len(set(identifiers)) != len(text) + len(frames) or not all(tables.values()):
            raise ValueError("Missing or conflicting evidence")
        if any(
            set(c["candidate"].get("related_ids", [])) - set(identifiers) for c in text
        ):
            raise ValueError("Untraceable frame")
        report["table_sizes"] = {k: len(v) for k, v in tables.items()}
        return {
            "sources": hashes,
            "entries": tables,
            "questions": prompts,
            "extraction": report,
        }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        bundle = asyncio.run(prepare(args.folder))
    bundle["resources"] = resources
    args.output.write_text(json.dumps(bundle, allow_nan=False) + "\n")
    print(bundle["extraction"], flush=True)
