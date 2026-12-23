"""Request-local projections for the versioned source question capability."""

import json
import math
from collections import defaultdict

from .chunking import chunk
from .contracts import RecordWindow, SheetWindow
from .decisions import AUDIO, IMAGE, VIDEO
from .graph import TEXT_CHARACTERS, TEXT_FILE_BYTES
from .knowledge_contracts import Candidate, ChunkRequest, Segment
from .knowledge_evidence import eligible_text
from .media_evidence import MediaEvidenceRequest, project_media
from .native import require
from .source_question import SOURCE_LIMITS
from .table_summary import _records


def _text(
    run, source, body, derivation, *, model=None, quality=None, offset=0, related=()
):
    if not body.strip():
        return
    run.characters += len(body)
    require(run.characters <= SOURCE_LIMITS["text_characters"], "input_limit")
    if run.field_pattern:
        run.read_literal_field(source, body, derivation, offset)
        return
    key = f"{source.source_id}-{len(run.texts)}"
    ref = (
        (model.get("id") or model.get("model") or model.get("engine"))
        if model
        else None
    )
    seg = Segment(
        id=key,
        source=source,
        text=body,
        offset=offset,
        derivation=derivation,
        model=ref,
        model_revision=model["revision"] if ref else None,
        quality=quality or {},
        related_ids=related,
    )
    out = chunk(ChunkRequest(segments=[seg], size=480, overlap=64))
    run.texts.extend(Candidate.model_validate(c) for c in out["chunks"])
    require(len(run.texts) <= SOURCE_LIMITS["chunks"], "input_limit")


def _table(run, spec, source, stream, ext):
    require("rows" not in run.policy.exclude, "excluded")
    fields = spec.record_window
    if fields is None:
        with run.native_slot():
            header, _ = next(_records(stream, ext, None, run.check), ([], 0))
            require(
                0 < len(header) <= 32
                and len(set(header)) == len(header)
                and all(x.strip() and len(x) <= 128 for x in header),
                "column",
            )
        fields = RecordWindow(columns=header, record_count=100)
    total = 0
    while fields:
        _, out = run.analyze("rows", spec.file_ref, record_window=fields)
        result = out["result"]
        for index, lines, row in zip(
            result["records"], result["line_ranges"], result["rows"], strict=True
        ):
            loc = source.model_copy(
                update={
                    "segment_id": f"record-{index}",
                    "locator": f"record={index}&lines={lines[0]}-{lines[1]}",
                }
            )
            body = json.dumps(row, ensure_ascii=False)
            _text(run, loc, body, "structured_record", quality={"view": "json_record"})
            total += 1
        nxt = result["next_record"]
        if nxt is None or spec.record_window is not None:
            run.coverage[-1].update(
                records=total, next_record=nxt, columns=fields.columns
            )
            if nxt and total < fields.record_count:
                run.gap("rows", "record_limit", next_record=nxt)
            return
        require(nxt > fields.first_record, "invalid_output")
        fields = fields.model_copy(update={"first_record": nxt})


def _book(run, spec, source):
    cursor = spec.sheet_window or SheetWindow()
    rows = 0
    sheets = set()
    while cursor:
        _, out = run.analyze("read_sheet", spec.file_ref, sheet_window=cursor)
        sheet = out["result"]
        page = sheet["sheet"]
        sheets.add(page["index"])
        by_row = defaultdict(dict)
        for cell in sheet["cells"]:
            by_row[cell["row"]][cell["coordinate"]] = cell["value"]
        for index, row in by_row.items():
            name = f"sheet={page['index']}&row={index}"
            loc = source.model_copy(
                update={"section": page["title"], "segment_id": name, "locator": name}
            )
            _text(
                run,
                loc,
                json.dumps(row, ensure_ascii=False),
                "structured_record",
                quality={
                    "view": "json_cells",
                    "formulas": "unevaluated",
                    "visibility": page["visibility"],
                },
                model=out["operations"][0]["provenance"],
            )
            rows += 1
        nxt = sheet["next_window"]
        if not nxt or spec.sheet_window is not None:
            run.coverage[-1].update(
                nonempty_rows=rows, sheets=sorted(sheets), next_window=nxt
            )
            if (
                nxt
                and nxt["sheet"] == cursor.sheet
                and nxt["first_row"] < cursor.first_row + cursor.row_count
            ):
                run.gap("read_sheet", "cell_limit", next_window=nxt)
            return
        cursor = SheetWindow.model_validate(nxt)


def _pdf(run, spec, source):
    _, out = run.analyze("count_pages", spec.file_ref)
    pages = out["result"]["pages"]
    first, last = spec.pages or (1, pages)
    require(last <= pages, "invalid_input")
    require(last - first + 1 <= SOURCE_LIMITS["pdf_pages_per_source"], "input_limit")
    run.coverage[-1].update(pages=[first, last], page_count=pages)
    for page in range(first, last + 1):
        _, out = run.analyze(
            "read_page",
            spec.file_ref,
            page=page,
            page_order="scan",
            optional=("empty_document", "empty_result"),
        )
        item = out.get("result")
        if not item:
            run.gaps[-1]["page"] = page
            continue
        require(
            item["page"] == page and item["pages"] == pages and not item["truncated"],
            "coverage_conflict",
        )
        provenance = out["operations"][0]["provenance"]
        ocr = item["method"] != "pdfium_text"
        model = provenance.get("components", {}).get("ocr") if ocr else provenance
        loc = source.model_copy(update={"page": page, "locator": f"page={page}"})
        _text(
            run,
            loc,
            item["text"],
            "ocr" if ocr else "native_text",
            model=model,
            quality={
                "method": item["method"],
                "page_kind": item["page_kind"],
                **(
                    {"flags": ",".join(item["quality"]["flags"])}
                    if item["quality"]["flags"]
                    else {}
                ),
            },
        )


def _observe(run, spec, source, op, **inputs):
    req, out = run.analyze(op, spec.file_ref, optional=("empty_result",), **inputs)
    if not out.get("result"):
        return None
    evidence = project_media(MediaEvidenceRequest(source=source, analysis=req), out)
    cover = evidence["coverage"]
    if cover.get("truncated") or cover.get("window_decoding", {}).get(
        "frame_budget_exhausted"
    ):
        run.gap(op, "incomplete_sampling", window=cover.get("media_window_ms"))
    for entry in evidence["items"]:
        c = entry["candidate"]
        if "vector" in entry:
            require(len(run.frames) < SOURCE_LIMITS["visual_candidates"], "input_limit")
            run.frames.append(entry)
        elif c["derivation"] == "detection":
            run.detections.append(c)
            require(len(run.detections) <= 4096, "input_limit")
        elif eligible_text(entry):
            _text(
                run,
                Candidate.model_validate(c).source,
                c["text"],
                c["derivation"],
                model={"id": c["model"], "revision": c["model_revision"]}
                if c.get("model")
                else None,
                quality=c["quality"],
                offset=c.get("start", 0),
                related=c["related_ids"],
            )
        elif c.get("text"):
            run.gap(op, "incomplete_text", segment_id=c["source"].get("segment_id"))
    return cover


def media_windows(lower, upper):
    """Keep sub-second container tails with the preceding decodable frame."""
    cursor = lower
    while cursor < upper:
        stop = min(upper, cursor + 30_000)
        if upper - stop < 1000:
            stop = upper
        yield cursor, stop
        cursor = stop


def _media(run, spec, source, ext):
    visual = (
        run.request.strategy == "hybrid"
        and "embed_image" not in run.policy.exclude
        and "embed_visual_query" not in run.policy.exclude
    )
    if ext in IMAGE:
        if "ocr" not in run.policy.exclude:
            _observe(run, spec, source, "ocr")
        if "detect_objects" not in run.policy.exclude:
            _observe(run, spec, source, "detect_objects")
        if visual:
            _observe(run, spec, source, "embed_image")
        return
    _, out = run.analyze("media_info", spec.file_ref)
    duration = out["result"]["duration_seconds"]
    end = math.ceil(duration * 1000) if duration and duration > 0 else None
    require(end or spec.media_window_ms, "unknown_duration")
    lower, upper = spec.media_window_ms or (0, end)
    require(end is None or upper <= end, "invalid_input")
    require(0 < upper - lower <= SOURCE_LIMITS["media_ms_per_source"], "input_limit")
    windows = []
    run.coverage[-1].update(
        media_window_ms=[lower, upper], duration_ms=end, windows=windows
    )
    for start, stop in media_windows(lower, upper):
        window = [start, stop]
        info = {"media_window_ms": window}
        if ext in VIDEO:
            cover = _observe(
                run,
                spec,
                source,
                "analyze_video",
                media_window_ms=window,
                video_seconds=math.ceil((stop - start) / 1000),
                video_sampling="uniform",
                video_embeddings=visual,
            )
            if cover:
                info.update(
                    video_coverage=cover["video_coverage"],
                    decoded=cover["decoded"],
                    sampled_limit=cover["sampling"]["limit"],
                    probes=cover["sampling"]["probes"],
                )
                bounds = cover["video_coverage"]
                if (
                    bounds["start"] > 0.25
                    or bounds["end"] < (stop - start) / 1000 - 0.25
                ):
                    run.gap("analyze_video", "incomplete_interval", window=window)
        else:
            _observe(run, spec, source, "transcribe", media_window_ms=window)
        windows.append(info)


def read_source(run, spec, source, stream, ext):
    run.coverage[-1]["scope"] = (
        "selected"
        if any(
            (spec.record_window, spec.media_window_ms, spec.sheet_window, spec.pages)
        )
        else "whole"
    )
    if ext in IMAGE | VIDEO | AUDIO:
        modality = "image" if ext in IMAGE else "video" if ext in VIDEO else "audio"
        _media(run, spec, source.model_copy(update={"modality": modality}), ext)
    elif ext in {"tsv", "csv", "xlsx"}:
        src = source.model_copy(update={"modality": "structured"})
        if ext == "xlsx":
            _book(run, spec, src)
        else:
            _table(run, spec, src, stream, ext)
    else:
        src = source.model_copy(update={"modality": "text"})
        if ext == "pdf":
            _pdf(run, spec, src)
        elif ext in {"docx", "pptx"}:
            _, out = run.analyze("analyze_document", spec.file_ref)
            content = out["result"]
            require(not content["truncated"], "output_limit")
            _text(
                run,
                src,
                content["markdown"],
                "native_text",
                quality={"view": "converted_markdown"},
                model=out["operations"][0]["provenance"],
            )
        else:
            run.options()
            with run.native_slot():
                run.check()
                value = stream.read(TEXT_FILE_BYTES + 1).decode("utf-8-sig")
                require(len(value) <= TEXT_CHARACTERS, "input_limit")
                _text(run, src, value, "native_text")
            run.charge(
                "read_utf8",
                {"status": "ok", "execution": {"steps_used": 1, "models_loaded": 0}},
            )
