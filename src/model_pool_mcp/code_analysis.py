import ast

def inspect_python(code: str) -> dict:
    """Parse only; never import or execute the supplied code."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        return {"syntax_valid": False, "diagnostics": [{"line": exc.lineno, "message": exc.msg}]}
    symbols, imports = [], []
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            symbols.append({"name": node.name, "kind": type(node).__name__, "line": node.lineno})
        elif isinstance(node, ast.Import):
            imports.extend({"module": n.name, "line": node.lineno} for n in node.names)
        elif isinstance(node, ast.ImportFrom):
            imports.append({"module": "." * node.level + (node.module or ""), "line": node.lineno})
    return {"syntax_valid": True, "symbols": symbols, "imports": imports,
            "limitations": ["Syntax and structure only; not a correctness or security assessment."]}
