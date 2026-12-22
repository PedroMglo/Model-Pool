"""Static inventory for orphaned help entries. Keep the answer key local."""

import ast
import json
import sys
import textwrap
from collections import Counter

import symbol_inventory as library
from check import HERE, digest, require

from model_pool_mcp.qualification import seal

PACKAGES = {
    "rich": ("rich-15.0.0", "MIT", "licenses/LICENSE"),
    "sqlglot": ("sqlglot-30.41.0", "MIT", "licenses/LICENSE"),
    "openpyxl": ("openpyxl-3.1.5", "MIT", "LICENCE.rst"),
    "sympy": ("sympy-1.14.0", "BSD", "licenses/LICENSE"),
    "sklearn": ("scikit_learn-1.10.0", "BSD-3-Clause", "licenses/COPYING"),
    "pandas": ("pandas-2.3.3", "BSD-3-Clause", "LICENSE"),
}
EXCLUDE = {
    "test",
    "tests",
    "examples",
    "benchmarks",
    "_vendor",
    "vendor",
    "externals",
    "third_party",
}
CAP = 48
ROOT = HERE.parent / "artifacts/benchmarks/v1/orphan"


def extract(source):
    tree = ast.parse(source)
    for node in tree.body:
        for fn in node.body if isinstance(node, ast.ClassDef) else [node]:
            if not isinstance(
                fn, (ast.FunctionDef, ast.AsyncFunctionDef)
            ) or fn.name.startswith("_"):
                continue
            doc = ast.get_docstring(fn)
            if not doc or len(fn.body) < 2:
                yield "undocumented", None
                continue
            query = " ".join(doc.split("\n\n")[0].split())
            if (
                not 30 <= len(query) <= 200
                or len(query.encode()) > 260
                or fn.name.casefold() in query.casefold()
            ):
                yield "query", None
                continue
            fn.body = fn.body[1:]
            fn.decorator_list = []
            code = textwrap.dedent(ast.unparse(fn))
            if (
                not 35 <= len(code.encode()) <= 400
                or query.casefold() in " ".join(code.split()).casefold()
            ):
                yield "code", None
                continue
            yield "candidate", (query, code)


def inventory():
    manifest = {}
    tasks = {}
    answers = {}
    texts = set()
    for name, (dist, license_id, license_file) in PACKAGES.items():
        meta = library.SITE / (dist + ".dist-info")
        counts = Counter()
        modules = {}
        candidates = []
        for path in library.paths(name):
            rel = path.relative_to(library.SITE)
            if EXCLUDE.intersection(rel.parts) or path.name.startswith("test_"):
                continue
            require(
                path.resolve().is_relative_to(library.SITE.resolve()), "External source"
            )
            modules[rel.as_posix()] = digest(path)
            for reason, pair in extract(library.source(path)):
                counts[reason] += 1
                if pair:
                    candidates.append(pair)
        selected = []
        for pair in sorted(candidates, key=seal):
            if texts.intersection(pair):
                counts["duplicate"] += 1
                continue
            texts.update(pair)
            selected.append(pair)
        selected = selected[:CAP]
        docs = sorted((q for q, c in selected), key=seal)
        snippets = sorted((c for q, c in selected), key=seal)
        manifest[name] = {
            "distribution": dist,
            "license": license_id,
            "terms": digest(meta / license_file),
            "metadata": digest(meta / "METADATA"),
            "modules": len(modules),
            "sources": seal(modules),
            "counts": dict(counts),
            "used": len(selected),
            "order": seal([docs, snippets]),
        }
        tasks[name] = (docs, snippets)
        lookup = dict(selected)
        answers[name] = [snippets.index(lookup[q]) for q in docs]
    return manifest, tasks, answers


if __name__ == "__main__":
    require(sys.argv[1:] == ["inventory"], "Action")
    print(json.dumps(inventory()[0], indent=2))
