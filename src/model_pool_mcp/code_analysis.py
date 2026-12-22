import ast
import json
import shutil
import subprocess
import sys
from pathlib import Path


def lint_python(code):
    """Keep structural inspection usable even if the optional linter fails."""
    local = Path(sys.executable).parent / "ruff"
    binary = str(local) if local.is_file() else shutil.which("ruff")
    if not binary:
        return {"ruff_status": "unavailable"}
    try:
        process = subprocess.run(
            [
                binary,
                "check",
                "--isolated",
                "--no-cache",
                "--output-format",
                "json",
                "--stdin-filename",
                "input.py",
                "-",
            ],
            input=code,
            capture_output=True,
            encoding="utf-8",
            timeout=10,
            check=False,
        )
        if process.returncode not in (0, 1):
            return {"ruff_status": "failed"}
        diagnostics = json.loads(process.stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {"ruff_status": "failed"}
    if (
        not isinstance(diagnostics, list)
        or bool(diagnostics) != bool(process.returncode)
        or not all(
            isinstance(d, dict)
            and isinstance(d.get("message"), str)
            and d["message"].strip()
            for d in diagnostics
        )
    ):
        return {"ruff_status": "failed"}
    # Ruff resolves the stdin filename against the worker's private directory.
    return {
        "ruff_status": "truncated" if len(diagnostics) > 200 else "complete",
        "ruff_diagnostics": [
            {**item, "filename": "input.py"} for item in diagnostics[:200]
        ],
    }


def inspect_python(code: str) -> dict:
    """Parse only; never import or execute the supplied code."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return {
            "syntax_valid": False,
            "diagnostics": [{"line": exc.lineno, "message": exc.msg}],
        }
    symbols, imports, references = [], [], []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbols.append(
                {"name": node.name, "kind": type(node).__name__, "line": node.lineno}
            )
        elif isinstance(node, ast.Name) and isinstance(node.ctx, ast.Load):
            references.append({"name": node.id, "line": node.lineno})
        elif isinstance(node, ast.Import):
            imports.extend({"module": n.name, "line": node.lineno} for n in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.append(
                {"module": "." * node.level + (node.module or ""), "line": node.lineno}
            )
    return {
        "syntax_valid": True,
        "references": references,
        "symbols": symbols,
        "imports": imports,
        "limitations": [
            "Syntax and structure only; not a correctness or security assessment."
        ],
    }
