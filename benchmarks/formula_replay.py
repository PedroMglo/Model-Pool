"""Audit only the new output policy over each saved structured document."""

import json
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

from check import HERE, LOCK, digest, require
from olm_inventory import INDEX
from olm_score import read, verified

from model_pool_mcp import extended
from model_pool_mcp.errors import PoolError


def replay():
    source = HERE / "results/d01-analyze-document.json"
    job, pages = verified("analyze_document")
    require(job["sealed"] == read(source)["sealed"], "Seal")
    results = {}
    for key, group in read(INDEX)["groups"].items():
        totals = Counter()
        for sha in group["pdf_sha256"]:
            page = pages[sha]
            totals["documents"] += 1
            if page["status"] != "ok":
                totals["excluded"] += 1
                continue
            totals["previously_truncated"] += page["truncated"]
            wrapper = SimpleNamespace(
                status=SimpleNamespace(value="success"),
                errors=[],
                document=SimpleNamespace(export_to_markdown=lambda p=page: p["text"]),
            )
            try:
                content = extended.document_text(wrapper)
            except PoolError as exc:
                require(exc.code == "empty_document", "Unexpected refusal")
                totals["empty"] += 1
                continue
            result = extended.document_output(content, [])
            require(content == result["markdown"] == page["text"], "Content changed")
            count = result["undecoded_formula_markers"]
            totals["markers"] += count
            if count:
                require(
                    result["errors"]
                    == [
                        {"component": "analyze_document", "code": "formula_not_decoded"}
                    ],
                    "Warning",
                )
                totals["flagged"] += 1
            else:
                require(not result["errors"], "Other error")
                totals["no_marker"] += 1
        results[key] = dict(totals)
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "reader": digest(HERE / "olm_score.py"),
        "inventory": digest(INDEX),
        "source": digest(source),
        "component": digest(Path(extended.__file__)),
        "groups": results,
        "scope": "Post hoc component replay on saved Markdown of previously successful documents. No new OCR, model, contract or score evaluation. Only visible markers counted. Missing markers cannot establish completeness.",
    }


if __name__ == "__main__":
    print(json.dumps(replay(), indent=2))
