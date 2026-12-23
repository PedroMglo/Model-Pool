"""Bounded deterministic and specialized providers. Input data is never executed."""
import base64
import binascii
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from .errors import EmptyOCR, PoolError


def _matrix(rows):
    if not rows or len(rows) > 1024 or not rows[0] or len(rows[0]) > 32 or any(len(row) != len(rows[0]) for row in rows):
        raise PoolError("invalid_input", "Rectangular matrix required (max 1024 x 32)")
    return rows

def builtins(cap, data):
    if cap == "inspect_code":
        language = data["code_language"]
        if language == "sql":
            import sqlglot
            expressions = sqlglot.parse(data["code"], read=data.get("sql_dialect") or None)
            from sqlglot.optimizer.scope import traverse_scope

            statements = [x for x in expressions if x]
            if not statements:
                raise PoolError("empty_result", "No SQL statements")
            tables = []
            for statement in statements:
                virtual = {
                    id(node)
                    for scope in traverse_scope(statement)
                    for node, source in scope.selected_sources.values()
                    if not isinstance(source, sqlglot.exp.Table)
                }
                for table in statement.find_all(sqlglot.exp.Table):
                    if id(table) not in virtual:
                        tables.append(".".join(part.sql() for part in table.parts))
            return {
                "references": [c.sql() for x in statements for c in x.find_all(sqlglot.exp.Column)][:500],
                "statements": [x.key for x in statements],
                "tables": list(dict.fromkeys(tables)),
                "limitations": ["Syntax only. No database execution or view resolution."],
            }
        import importlib

        from tree_sitter import Language, Parser
        grammar = importlib.import_module("tree_sitter_" + language)
        tree = Parser(Language(grammar.language())).parse(data["code"].encode())
        # A JSON key is represented by its pair. Escape fragments are lexical
        # details and should not consume the bounded structural traversal.
        compact_json = language == "json" and not tree.root_node.has_error
        key_cut = False
        nodes = []
        symbols, imports, references, diagnostics = [], [], [], []
        todo = [tree.root_node]
        while todo and len(nodes) < 500:
            node = todo.pop()
            line = node.start_point.row + 1
            if node.is_error or node.is_missing:
                diagnostics.append({"line":line,"type":node.type})
            if node.type in ("function_item","struct_item","enum_item","trait_item","mod_item","function_definition","class_definition","pair","block_mapping_pair","flow_pair"):
                name = node.child_by_field_name("name") or node.child_by_field_name("key")
                if name:
                    if compact_json:
                        try:
                            encoded = json.loads(name.text.decode()).encode()
                        except (ValueError, UnicodeError) as exc:
                            raise PoolError("invalid_input", "Invalid JSON key") from exc
                        key_cut |= len(encoded) > 256
                        label = encoded[:256].decode(errors="ignore")
                    else:
                        label = name.text[:256].decode(errors="replace").strip('"')
                    symbols.append({"name": label, "kind": node.type, "line": line})
            if node.type in ("use_declaration","extern_crate_declaration","import_statement","import_from_statement"):
                imports.append({"module":node.text[:512].decode(errors="replace"),"line":line})
            if node.type in ("identifier","alias","type_identifier"):
                references.append({"name":node.text[:256].decode(errors="replace"),"line":line})
            if node.is_named:
                nodes.append({"type": node.type, "line": node.start_point.row + 1})
            if compact_json and node.type == "string":
                continue
            if compact_json and node.type == "pair":
                value = node.child_by_field_name("value")
                if value is not None:
                    todo.append(value)
                    continue
            todo.extend(reversed(node.children))
        result = {"symbols":symbols,"imports":imports,"references":references,"diagnostics":diagnostics,"truncated":bool(todo),"has_error": tree.root_node.has_error, "nodes": nodes, "limitations": ["Up to 500 AST nodes; no code execution or semantic proof."]}
        if compact_json:
            result["truncated"] |= key_cut
            result["limitations"].append(
                "JSON pairs represent decoded keys up to 256 UTF-8 bytes. "
                "Strings are leaves. Key tokens are omitted from the node list."
            )
        if language == "python":
            from .code_analysis import lint_python

            result.update(lint_python(data["code"]))
            result["truncated"] |= result["ruff_status"] == "truncated"
        return result
    if cap == "solve_linear":
        import sympy as sp
        a, b = _matrix(data["matrix"]), data["values"]
        if len(a) > 32 or len(a) != len(b):
            raise PoolError("invalid_input", "At most 32 equations and one RHS per row")
        A = sp.Matrix([[sp.Rational(str(x)) for x in row] for row in a])
        B = sp.Matrix([sp.Rational(str(x)) for x in b])
        sol = sp.linsolve((A, B))
        unique = sol != sp.EmptySet and all(v.is_Rational for v in next(iter(sol)))
        return {"rational_values": [str(v) for v in next(iter(sol))] if unique else None, "solution": str(sol), "consistent": sol != sp.EmptySet, "limitations": ["Exact rational linear system; not arbitrary expression evaluation."]}
    if cap == "check_constraints":
        from z3 import Int, Solver, sat
        variables = [Int(f"x{i}") for i in range(len(data["matrix"][0]))]
        solver = Solver()
        solver.set(timeout=5000)
        rows, rhs = _matrix(data["matrix"]), data["values"]
        if len(rows) != len(rhs) or len(rows) > 64 or any(int(v) != v for v in rhs + [x for row in rows for x in row]):
            raise PoolError("invalid_input", "Integer linear inequalities only; one RHS per row, maximum 64")
        for row, bound in zip(rows, rhs):
            solver.add(sum(int(a)*x for a,x in zip(row, variables)) <= int(bound))
        status = solver.check()
        return {"status": str(status), "witness": [solver.model().eval(x, model_completion=True).as_long() for x in variables] if status == sat else None}
    if cap == "optimize_selection":
        from ortools.sat.python import cp_model
        weights, values, capacity = data["weights"], data["values"], data["capacity"]
        if len(weights) != len(values) or not weights or len(weights) > 100 or any(x < 0 or int(x) != x or x > 1000000 for x in weights + values + [capacity]):
            raise PoolError("invalid_input", "Nonnegative integer weights, values and capacity required (max 100 items)")
        model = cp_model.CpModel()
        xs = [model.new_bool_var(f"x{i}") for i in range(len(weights))]
        model.add(sum(int(w)*x for w,x in zip(weights,xs)) <= int(capacity))
        if data.get("selection_max_items") is not None:
            model.add(sum(xs) <= data["selection_max_items"])
        model.maximize(sum(int(v)*x for v,x in zip(values,xs)))
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 5
        solver.parameters.num_search_workers = 1
        status = solver.solve(model)
        chosen = [i for i,x in enumerate(xs) if solver.value(x)] if status in (cp_model.OPTIMAL,cp_model.FEASIBLE) else []
        return {"status": solver.status_name(status), "selected": chosen, "total_value": sum(values[i] for i in chosen), "limitations": ["Single bounded knapsack objective; only OPTIMAL is proven optimal."]}
    if cap == "forecast":
        from .statistics import forecast
        return forecast(data)
    if cap == "estimate_rate":
        from .statistics import posterior
        return posterior(data["values"])
    if cap == "detect_anomalies":
        if data.get("anomaly_windows"):
            # A fresh fit/context for each window. Share only the worker process.
            windows = data["anomaly_windows"]
            parts = [
                builtins(cap, {"matrix": rows, "anomaly_mode": data.get("anomaly_mode")})
                for rows in windows
            ]
            scores = [v for part in parts for v in part["scores"]]
            merged = {
                "scores": scores,
                "anomalies": [i for i, v in enumerate(scores) if v < 0],
                "window_sizes": list(map(len, windows)),
                "limitations": parts[0]["limitations"],
            }
            if data.get("anomaly_mode") == "temporal":
                merged.update(
                    method=parts[0]["method"],
                    contexts=[p["context"] for p in parts],
                    channels=[j for p in parts for j in p["channels"]],
                )
            return merged
        if data.get("anomaly_mode") == "temporal":
            from .temporal import temporal_anomalies

            return temporal_anomalies(_matrix(data["matrix"]))
        from sklearn.ensemble import IsolationForest
        rows = _matrix(data["matrix"])
        if len(rows) < 10:
            raise PoolError("invalid_input", "At least ten observations required")
        model = IsolationForest(n_estimators=64, random_state=42, n_jobs=1).fit(rows)
        return {"anomalies": [i for i,p in enumerate(model.predict(rows)) if p == -1], "scores": model.decision_function(rows).tolist(), "limitations": ["Unsupervised scores; no proof of anomalies."]}
    raise PoolError("unsupported_capability", cap)

def _file(data, temp, allowed):
    ext = data.get("file_type")
    if ext not in allowed:
        raise PoolError("invalid_input", f"Supported file types: {', '.join(sorted(allowed))}")
    try:
        raw = base64.b64decode(data["file_b64"], validate=True)
    except (ValueError,binascii.Error):
        raise PoolError("invalid_input", "Invalid base64 file") from None
    if not raw or len(raw) > 16*1024**2:
        raise PoolError("invalid_input", "File must be between 1 byte and 16 MiB")
    file = Path(temp)/("input."+ext)
    file.write_bytes(raw)
    return file

def specialized(job):
    cap, data = job["capability"], job["inputs"]
    directory = Path(job["directory"])
    deps = {k:Path(v) for k,v in job.get("dependencies", {}).items()}
    if job.get("diagnostics") is True:
        logging.basicConfig(level=logging.INFO, stream=sys.stderr)
    if cap == "extract_entities":
        import torch
        from gliner import GLiNER
        torch.set_num_threads(job["threads"])
        with tempfile.TemporaryDirectory() as tmp:
            local = Path(tmp)
            cfg = json.loads((directory/"gliner_config.json").read_text())
            cfg["model_name"] = str(deps["gliner-backbone"])
            (local/"gliner_config.json").write_text(json.dumps(cfg))
            (local/"model.safetensors").symlink_to(directory/"model.safetensors")
            # Include the backbone model type for AutoTokenizer fallback.
            for filename in ("config.json","spm.model","tokenizer_config.json"):
                (local/filename).symlink_to(deps["gliner-backbone"]/filename)
            model = GLiNER.from_pretrained(str(local), local_files_only=True, map_location="cpu")
            from .entity_spans import extract
            model.eval()
            job["loaded"] = time.monotonic()
            with torch.no_grad():
                return extract(model, data, cfg["max_len"])
    with tempfile.TemporaryDirectory() as tmp:
        if cap == "ocr":
            if not shutil.which("tesseract"):
                raise PoolError("dependency_missing", "Install system tesseract via repository setup")
            file = _file(data,tmp,{"png","jpg","jpeg","tiff"})
            # Tesseract also accepts a text manifest of local image paths.
            # Decode as a single raster before sending pixels on stdin.
            from PIL import Image, ImageOps

            from .media import recognize
            with Image.open(file) as image:
                if image.format not in {"JPEG","PNG","TIFF"} or image.width * image.height > 24000000:
                    raise PoolError("invalid_input", "Expected one image up to 24 MP")
                text = recognize(ImageOps.exif_transpose(image).convert("RGB"), str(directory), job["language"], limit=100001)
            if not text:
                raise EmptyOCR()
            return {"text":text[:100000],"text_detected":True,"truncated":len(text)>100000,
                    "limitations":["OCR can misread characters. First image only, limited to 100k chars."]}
        if cap == "transcribe":
            from .decisions import AUDIO, VIDEO
            from .media import speech, window_bounds
            file = Path(job["local_file"]) if job.get("local_file") else _file(data,tmp,AUDIO | VIDEO)
            # Internal paired qualification only. No consumer precision override.
            offset, seconds = window_bounds(data, 300)
            result,lang,job["loaded"] = speech(
                file,directory,job["language"],job["threads"],seconds,
                offset=offset,clip=bool(data.get("media_window_ms")),
                compute_type=job.get("options",{}).get("speech_precision","int8"),
                provider=job.get("asr_provider"),
                fixed=job.get("fixed_speech", False),
                guard=job.get("speech_repetition_guard", False),
            )
            return {"language":lang, "segments":result, "limitations":["Speech recognition may omit or misrecognize words."]}
        if cap == "analyze_document":
            from docling.datamodel.accelerator_options import (
                AcceleratorDevice,
                AcceleratorOptions,
            )
            from docling.datamodel.base_models import InputFormat
            from docling.datamodel.pipeline_options import (
                PdfPipelineOptions,
                TableFormerMode,
                TesseractCliOcrOptions,
            )
            from docling.document_converter import DocumentConverter, PdfFormatOption
            file = _file(data,tmp,{"pdf","docx","xlsx","pptx"})
            page_range = data.get("document_pages")
            total_pages = None
            if page_range and file.suffix != ".pdf":
                raise PoolError("unsupported_format", "Structured page ranges require PDF")
            if file.suffix == ".pdf":
                import pypdfium2 as pdf

                with pdf.PdfDocument(file) as document:
                    total_pages = len(document)
                if page_range:
                    first, last = page_range
                    if not 1 <= first <= last <= total_pages or last - first >= 30:
                        raise PoolError("page_limit", "Choose up to 30 existing PDF pages")
                elif total_pages > 30:
                    raise PoolError("page_limit", "Select up to 30 PDF pages per range")
            # Explicit prefetched layout paths; no auto-download at inference.
            artifacts = Path(tmp)/"artifacts"
            artifacts.mkdir()
            (artifacts/"docling-project--docling-layout-heron").symlink_to(directory, target_is_directory=True)
            (artifacts/"docling-project--docling-models").symlink_to(deps["docling-tableformer"],target_is_directory=True)
            tessdata = prepare_tessdata(artifacts, deps["tesseract-fast"])
            os.environ["TESSDATA_PREFIX"] = str(tessdata)
            lang = ["por"] if job["language"]=="pt" else ["eng"] if job["language"]=="en" else ["por","eng"]
            opts = PdfPipelineOptions(artifacts_path=artifacts, do_ocr=True, do_table_structure=True,
                ocr_options=TesseractCliOcrOptions(lang=lang),
                accelerator_options=AcceleratorOptions(device=AcceleratorDevice.CPU,num_threads=job["threads"]))
            opts.table_structure_options.mode = TableFormerMode.FAST
            converter = DocumentConverter(format_options={InputFormat.PDF:PdfFormatOption(pipeline_options=opts)})
            conversion = converter.convert(
                file,
                max_num_pages=total_pages if page_range else 30,
                max_file_size=16 * 1024**2,
                **({"page_range": (first, last)} if page_range else {}),
            )
            markdown = document_text(conversion)
            if page_range:
                from .document_layout import project

                layout = project(conversion.document, first, last, total_pages)
                errors = [
                    {"component": "layout", "code": "page_without_text", "page": page}
                    for page in layout["pages_without_text"]
                ]
                return {
                    **document_output(markdown, errors),
                    "layout": layout,
                    "cell_evidence": [],
                    "pages": len(conversion.document.pages),
                    "tables": len(conversion.document.tables),
                }
            cells=[]
            errors=[]
            if file.suffix==".pdf" and conversion.document.tables:
                from .table_ocr import supplement
                try:
                    cells=supplement(file,deps["tesseract-fast"],job["language"])
                except (OSError,ValueError,RuntimeError,subprocess.SubprocessError):
                    errors.append({"component":"grid_ocr","code":"inference_failed"})
            return {
                **document_output(markdown, errors),
                "cell_evidence": cells,
                "pages": len(conversion.document.pages),
                "tables": len(conversion.document.tables),
            }
    raise PoolError("unsupported_capability",cap)


def prepare_tessdata(parent, weights):
    """The CLI silently outputs plain text when configs/tsv is absent."""
    directory = parent / "tessdata"
    (directory / "configs").mkdir(parents=True)
    (directory / "configs/tsv").write_text("tessedit_create_tsv 1\n")
    for lang in ("eng", "por", "osd"):
        name = f"{lang}.traineddata"
        (directory / name).symlink_to(weights / name)
    return directory


MARKDOWN_LIMIT = 100000
FORMULA_PLACEHOLDER = re.compile(r"<!--\s*formula-not-decoded\s*-->", re.IGNORECASE)


def document_output(markdown, errors):
    """Unresolved layout markers are gaps even when the surrounding text is useful."""
    markers = sum(1 for _ in FORMULA_PLACEHOLDER.finditer(markdown))
    issues = list(errors)
    if markers:
        issues.append({"component": "analyze_document", "code": "formula_not_decoded"})
    return {
        "markdown": markdown[:MARKDOWN_LIMIT],
        "truncated": len(markdown) > MARKDOWN_LIMIT,
        "undecoded_formula_markers": markers,
        "errors": issues,
        "limitations": [
            "At most 30 pages and 100k output chars. Verify extracted table values.",
            "Supply upright scans. Formula recognition is unsupported even if no markers were emitted.",
        ],
    }


def document_text(conversion):
    if conversion.status.value != "success" or conversion.errors:
        raise PoolError("conversion_failure", "Incomplete document conversion")
    text = conversion.document.export_to_markdown()
    # Check only the delivered prefix. A comment may straddle its boundary.
    prefix = text[:MARKDOWN_LIMIT]
    for overlap in (1, 2, 3):
        if text.startswith("<!--", MARKDOWN_LIMIT - overlap):
            prefix = prefix[:-overlap]
            break
    visible = re.sub(r"<!--.*?(?:-->|\Z)", "", prefix, flags=re.DOTALL)
    if not re.sub(r"[|#*_\s:-]", "", visible):
        raise PoolError("empty_document", "No readable document content")
    return text
