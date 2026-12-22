"""Confirm the fixed two-encoder shortlist on a new CQADupStack community."""

import json
import subprocess
import sys
from unittest.mock import patch

import math_titles as build
from check import HERE, digest, require

from model_pool_mcp.qualification import seal

ROOT = build.ROOT.parent / "cqa-gaming"
PLAN = HERE / "gaming-titles-plan.json"
FILES = {
    "corpus/gaming/corpus/corpus-00000-of-00001.parquet": "ef92a072759e33f928359eb8effe78b8f9974f5f56773d61b644cec6fa9c1809",
    "corpus/gaming/queries/queries-00000-of-00001.parquet": "f1b84faced354806826860e6a16d93ecf0bd3225841ab2242dcea33d84c935f7",
}
baseline_plan = build.plan


def inventory():
    build.network()
    require(all(digest(ROOT / k) == v for k, v in FILES.items()), "Inputs")
    data = json.loads(
        subprocess.check_output(
            [ROOT.parent / "Q05/reader/bin/python", "-I", HERE / "gaming_read.py"],
            timeout=60,
        )
    )
    require(data["version"] == "26.0.1", "Reader")
    parts = {}
    for key, role, n in (("corpus", "passage", 45301), ("queries", "query", 1595)):
        rows = sorted(data[key], key=lambda x: seal(x[0]))
        parts[role] = {i: s.strip() for i, s in rows}
        require(
            len(parts[role]) == len(rows) == n
            and all(0 < len(t) <= 150 for t in parts[role].values()),
            "Inventory",
        )
    require(parts["query"].keys().isdisjoint(parts["passage"]), "IDs")
    return parts


def plan(parts):
    pin = baseline_plan(parts)
    pin["helpers"].update(
        {k: digest(HERE / k) for k in ("gaming_titles.py", "gaming_read.py")}
    )
    pin.update(
        source=pin["source"].replace("Mathematica", "Gaming"),
        consumer="math-titles",
        judgments={
            "path": "gaming/test.tsv",
            "bytes": 35653,
            "blob": "dbbea2813ab5c6531a90d74e1a6568d6196ca5f4",
        },
        budget=pin["budget"].replace("804", "1595"),
        ranking="English titles only. Top 16 BM25 positive hits and 16 per encoder by cosine. Stable order by seal of ID. Equal weights, reciprocal rank fusion k=60. Protect four from each encoder then fill from fusion. MCP fusion for ordinary and protected encoder pair.",
        primary="Hit at eight over all queries. Protected E5 and MiniLM pair must beat E5, MiniLM and BM25, each with strictly positive lower bound of a paired 95% interval. 2000 bootstrap draws seed 20261218 over components linked by shared positive judgments. Human review only.",
        secondary="Effect of reservation versus ordinary pair evaluated separately. Report exclusive wins, losses, cost per model, overlap with Android, English and Mathematica. No exclusions. Same dataset family, no qualification.",
    )
    return pin


def context():
    return patch.multiple(
        build,
        ROOT=ROOT,
        WORK=ROOT / "vectors",
        EVENTS=ROOT / "events",
        PLAN=PLAN,
        FILES=FILES,
        inventory=inventory,
        plan=plan,
    )


if __name__ == "__main__":
    with context():
        require(not (ROOT / "qrels").exists(), "Premature access")
        build.run(sys.argv[1])
