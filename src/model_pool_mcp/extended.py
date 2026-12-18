"""Bounded deterministic and specialized providers. Input data is never executed."""
import base64
import binascii
import json
import logging
import sys
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from .contracts import PoolError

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
            return {"statements": [x.key for x in expressions if x], "tables": [t.sql() for x in expressions if x for t in x.find_all(sqlglot.exp.Table)], "limitations": ["Syntax only; no database execution."]}
        import importlib
        from tree_sitter import Language, Parser
        grammar = importlib.import_module("tree_sitter_" + language)
        tree = Parser(Language(grammar.language())).parse(data["code"].encode())
        nodes = []
        todo = [tree.root_node]
        while todo and len(nodes) < 500:
            node = todo.pop()
            if node.is_named:
                nodes.append({"type": node.type, "line": node.start_point.row + 1})
            todo.extend(reversed(node.children))
        result = {"has_error": tree.root_node.has_error, "nodes": nodes, "limitations": ["Up to 500 AST nodes; no code execution or semantic proof."]}
        if language == "python" and shutil.which("ruff"):
            r = subprocess.run(["ruff","check","--isolated","--no-cache","--output-format","json","--stdin-filename","input.py","-"],
                               input=data["code"],capture_output=True,text=True,timeout=10)
            if r.returncode in (0,1):
                result["ruff_diagnostics"] = json.loads(r.stdout)[:200]
        return result
    if cap == "solve_linear":
        import sympy as sp
        a, b = _matrix(data["matrix"]), data["values"]
        if len(a) > 32 or len(a) != len(b):
            raise PoolError("invalid_input", "At most 32 equations and one RHS per row")
        A = sp.Matrix([[sp.Rational(str(x)) for x in row] for row in a])
        B = sp.Matrix([sp.Rational(str(x)) for x in b])
        sol = sp.linsolve((A, B))
        return {"solution": str(sol), "consistent": sol != sp.EmptySet, "limitations": ["Exact rational linear system; not arbitrary expression evaluation."]}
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
        model.maximize(sum(int(v)*x for v,x in zip(values,xs)))
        solver = cp_model.CpSolver()
        solver.parameters.max_time_in_seconds = 5
        solver.parameters.num_search_workers = 1
        status = solver.solve(model)
        chosen = [i for i,x in enumerate(xs) if solver.value(x)] if status in (cp_model.OPTIMAL,cp_model.FEASIBLE) else []
        return {"status": solver.status_name(status), "selected": chosen, "total_value": sum(values[i] for i in chosen), "limitations": ["Single bounded knapsack objective; only OPTIMAL is proven optimal."]}
    if cap == "forecast":
        import numpy as np
        from sklearn.linear_model import LinearRegression
        y = np.asarray(data["values"], dtype=float)
        if len(y) < 5:
            raise PoolError("invalid_input", "At least five regularly spaced observations")
        x = np.arange(len(y)).reshape(-1,1)
        model = LinearRegression().fit(x, y)
        pred = model.predict(np.arange(len(y),len(y)+data["horizon"]).reshape(-1,1))
        return {"forecast": pred.tolist(), "method": "linear_trend", "limitations": ["Simple in-request fitted baseline; no seasonality or calibrated uncertainty."]}
    if cap == "detect_anomalies":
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
            if len(list(model.data_processor.words_splitter(data["text"]))) > cfg["max_len"]:
                raise PoolError("token_limit", "Split entity inputs into shorter spans")
            model.eval()
            with torch.no_grad():
                entities = model.predict_entities(data["text"], data["labels"], threshold=.5)
        return {"entities": entities, "limitations": ["Uncalibrated entity scores; benchmark multilingual precision and recall."]}
    with tempfile.TemporaryDirectory() as tmp:
        if cap == "ocr":
            if not shutil.which("tesseract"):
                raise PoolError("dependency_missing", "Install system tesseract via repository setup")
            file = _file(data,tmp,{"png","jpg","jpeg","tiff"})
            lang = {"pt":"por","en":"eng","multilingual":"por+eng"}[job["language"]]
            r = subprocess.run(["tesseract",str(file),"stdout","--tessdata-dir",str(directory),"-l",lang],capture_output=True,text=True,timeout=45)
            if r.returncode:
                raise PoolError("ocr_failure", "Tesseract failed on supplied image")
            return {"text": r.stdout[:100000], "text_detected": bool(r.stdout.strip()),
                    "truncated": len(r.stdout) > 100000,
                    "limitations": ["OCR may misread characters; empty output means no text recognized, not proof of no text; limited to 100k chars."]}
        if cap == "transcribe":
            from faster_whisper import WhisperModel
            file = _file(data,tmp,{"wav","mp3","flac","m4a","ogg"})
            model = WhisperModel(str(directory), device="cpu", compute_type="int8", cpu_threads=job["threads"], local_files_only=True)
            segments, info = model.transcribe(str(file), language=None if job["language"]=="multilingual" else job["language"], vad_filter=False)
            result = [{"start":s.start,"end":s.end,"text":s.text} for s in segments]
            return {"language":info.language, "segments":result, "limitations":["Speech recognition may omit or misrecognize words."]}
        if cap == "analyze_document":
            from docling.datamodel.base_models import InputFormat
            from docling.datamodel.pipeline_options import PdfPipelineOptions, TableFormerMode, TesseractCliOcrOptions
            from docling.datamodel.accelerator_options import AcceleratorOptions, AcceleratorDevice
            from docling.document_converter import DocumentConverter, PdfFormatOption
            file = _file(data,tmp,{"pdf","docx","xlsx","pptx"})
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
            conversion = converter.convert(file,max_num_pages=30,max_file_size=16*1024**2)
            markdown = document_text(conversion)
            return {"pages":len(conversion.document.pages),"tables":len(conversion.document.tables),"markdown":markdown[:100000],"truncated":len(markdown)>100000,"limitations":["At most 30 pages and 100k output chars; verify extracted table values. No orientation weights, supply upright scans."]}
    raise PoolError("unsupported_capability",cap)


def prepare_tessdata(parent, weights):
    """The CLI silently outputs plain text when configs/tsv is absent."""
    directory = parent / "tessdata"
    (directory / "configs").mkdir(parents=True)
    (directory / "configs/tsv").write_text("tessedit_create_tsv 1\n")
    for lang in ("eng", "por"):
        name = f"{lang}.traineddata"
        (directory / name).symlink_to(weights / name)
    return directory


def document_text(conversion):
    if conversion.status.value != "success" or conversion.errors:
        raise PoolError("conversion_failure", "Incomplete document conversion")
    text = conversion.document.export_to_markdown()
    if not text.replace("<!-- image -->", "").strip():
        raise PoolError("empty_document", "No readable document content")
    return text
