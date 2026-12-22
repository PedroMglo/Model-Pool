"""Prepare detached documentation, code fragments and a private join key offline."""

import ast
from collections import Counter, defaultdict

import orphan_inventory as old
from check import HERE, digest, require
from horizon_trial import save

from examples.parameter_review import parameters
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/signature"
PACKAGES = {
    "numpy": (
        "numpy-2.5.5",
        "licenses/LICENSE.txt",
        "BSD-3-Clause AND 0BSD AND MIT AND Zlib AND CC0-1.0",
    ),
    "fsspec": ("fsspec-2026.9.0", "licenses/LICENSE", "BSD-3-Clause"),
    "shapely": ("shapely-2.2.0", "licenses/LICENSE.txt", "BSD-3-Clause"),
    "scipy": ("scipy-1.18.1", "LICENSE.txt", "BSD-3-Clause"),
}
TRACKS = ("complete", "decoys")


def inventory():
    manifest = {}
    tasks = {}
    answers = {}
    used = set()
    for package, (dist, license_file, terms) in PACKAGES.items():
        meta = old.library.SITE / (dist + ".dist-info")
        files = {}
        candidates = []
        counts = Counter()
        for path in old.library.paths(package):
            rel = path.relative_to(old.library.SITE)
            if old.EXCLUDE.intersection(rel.parts) or path.name.startswith("test_"):
                continue
            require(
                path.resolve().is_relative_to(old.library.SITE.resolve()),
                "External source",
            )
            files[rel.as_posix()] = digest(path)
            source = old.library.source(path)
            groups = defaultdict(set)
            for node in ast.walk(ast.parse(source)):
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
                    doc := ast.get_docstring(node)
                ):
                    groups[" ".join(doc.split("\n\n")[0].split())].add(doc)
            for reason, pair in old.extract(source):
                counts[reason] += 1
                if pair:
                    q, c = pair
                    if len(groups[q]) == 1:
                        candidates.append((q, c, parameters(next(iter(groups[q])))))
                    else:
                        counts["ambiguous"] += 1
        chosen = []
        for q, c, names in sorted(candidates, key=lambda row: seal(row[:2])):
            if q in used or c in used:
                continue
            chosen.append((q, c, names))
            used.update([q, c])
            if len(chosen) == 60:
                break
        require(len(chosen) == 60, "Insufficient candidates")
        selected = sorted(chosen, key=lambda row: seal(["query", row[0]]))
        docs = [q for q, _, _ in selected[:48]]
        names = [params for _, _, params in selected[:48]]
        targets = [c for _, c, _ in selected[:48]]
        ordered = sorted(targets, key=lambda c: seal(["source", c]))
        retained = [c for i, c in enumerate(ordered) if i % 4]
        decoys = sorted(
            retained + [c for _, c, _ in selected[48:]],
            key=lambda c: seal(["source", c]),
        )
        snippets = {"complete": ordered, "decoys": decoys}
        tasks[package] = {"docs": docs, "names": names, "codes": snippets}
        answers[package] = {
            k: [v.index(c) if c in v else None for c in targets]
            for k, v in snippets.items()
        }
        manifest[package] = {
            "distribution": dist,
            "license": terms,
            "metadata": digest(meta / "METADATA"),
            "terms": digest(meta / license_file),
            "modules": len(files),
            "sources": seal(files),
            "order": seal(tasks[package]),
            "counts": dict(counts),
            "named": sum(map(bool, names)),
        }
    return manifest, tasks, answers


if __name__ == "__main__":
    manifest, tasks, answers = inventory()
    for name, obj in (("tasks", tasks), ("key", answers), ("inventory", manifest)):
        save(ROOT / (name + ".json"), obj)
    print({k: v["named"] for k, v in manifest.items()})
