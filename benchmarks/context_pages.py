"""Supplementary D03 diagnostic on frozen text. No model invocation or answers."""

import json
import resource
import subprocess
import sys
import time

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save
from mmlong_inventory import DATA, INDEX, READER, TABLE
from mmlong_rank import PAGES, load_pages, questions, read
from paired import paired

from examples.source_search import SourceSearch

PLAN = HERE / "context-pages-plan.json"
FILE = DATA / "context-pages.json"
STAMP = DATA / "context-pages-seal"
ORIGINAL = HERE / "results/d03-rank.json"


def plan():
    return {
        "protocol": LOCK,
        "pages": digest(PAGES),
        "inventory": digest(INDEX),
        "previous": digest(ORIGINAL),
        "code": {
            k: digest(HERE.parent / k)
            for k in (
                "examples/source_search.py",
                "examples/field_search.py",
                "examples/passage_index.py",
                "benchmarks/context_pages.py",
                "benchmarks/mmlong_rank.py",
                "benchmarks/mmlong_score.py",
                "benchmarks/mmlong_inventory.py",
                "benchmarks/paired.py",
                "benchmarks/horizon_trial.py",
            )
        },
        "scope": "Secondary, previously evaluated D03 population. Only the original MCP page material is shared. No reranking, answers, extra model calls or promotion. Keep every question and every reference, including invalid references. No PDF identifier provided in a query.",
        "rule": "Equal maximum BM25 word score for the individual page and its entire source. Only positive page matches may enter. Compare the same page index without context and the exact frozen BM25 control. Stable ties by input order. Cut at 16.",
        "criterion": "Mean reference recall by answerable query, paired descriptive interval over document hashes. Report complete sets, any hit, introduced and lost references. Repeat independently only if both lower bounds are positive. Report unanswerable queue load separately.",
        "seconds": 180,
        "peak_kib": 3500 * 1024,
        "threads": 1,
        "amortized_input_seconds": read(PAGES)["amortized"],
    }


def verify_inputs():
    network()
    verify()
    require(
        plan() == read(PLAN) and digest(TABLE) == read(INDEX)["table_sha256"], "Drift"
    )


def run():
    verify_inputs()
    start = time.monotonic()
    pages = load_pages()
    queries = questions()
    keys = list(pages)
    require(len(pages) == 6232 and len(queries) == 1091, "Inputs")
    index = SourceSearch(list(pages.values()), [k.split("/")[0] for k in keys])
    setup = time.monotonic() - start
    rows = []
    for i, query in queries.items():
        require(len(rows) == i, "Order")
        rows.append(
            {
                "local": [keys[j] for j in index.pages.search(query, limit=16)],
                "context": [keys[j] for j in index.search(query, limit=16)],
            }
        )
    elapsed = time.monotonic() - start
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    require(elapsed <= plan()["seconds"] and peak <= plan()["peak_kib"], "Budget")
    save(
        FILE,
        {
            "rows": rows,
            "setup": setup,
            "seconds": elapsed,
            "peak_kib": peak,
            "plan": digest(PLAN),
        },
    )
    save(STAMP, {"sha256": digest(FILE)})


def compare(cases, name):
    yes = [
        (doc, targets, set(row[name]), set(row["context"]))
        for doc, targets, row in cases
        if targets
    ]
    gain = paired(
        (doc, len(t & a) / len(t), len(t & b) / len(t)) for doc, t, a, b in yes
    )
    return {
        "recall": gain,
        "gained": sum(len(t & (b - a)) for _, t, a, b in yes),
        "lost": sum(len(t & (a - b)) for _, t, a, b in yes),
        "shared": sum(len(t & a & b) for _, t, a, b in yes),
    }


def summary(cases, name):
    answerable = [(t, set(r[name])) for _, t, r in cases if t]
    return {
        "found": sum(len(t & s) for t, s in answerable),
        "complete": sum(t <= s for t, s in answerable),
        "any": sum(bool(t & s) for t, s in answerable),
        "mean_recall": sum(len(t & s) / len(t) for t, s in answerable)
        / len(answerable),
        "unsupported_lists": sum(bool(r[name]) for _, t, r in cases if not t),
    }


def score():
    verify_inputs()
    require(read(STAMP)["sha256"] == digest(FILE), "Proposals")
    data = read(FILE)
    rows = data.pop("rows")
    require(data["plan"] == digest(PLAN) and len(rows) == 1091, "Plan")
    (path,) = [
        p
        for p in DATA.glob("rank-*/predictions.json")
        if digest(p) == read(ORIGINAL)["sealed"]
    ]
    hashes = read(path)
    available = set(load_pages())
    for i, row in enumerate(rows):
        source = path.parent / f"query-{i}.json"
        require(
            digest(source) == hashes[source.name] and read(source)["question"] == i,
            "Original",
        )
        row["original"] = read(source)["shortlist"]
        require(
            set(row) == {"original", "local", "context"}
            and all(
                len(set(r)) == len(r) <= 16 and set(r) <= available
                for r in row.values()
            ),
            "Lists",
        )
    labels = json.loads(
        subprocess.check_output(
            [READER, HERE / "mmlong_score.py", "labels"], timeout=60
        )
    )
    cases = [
        (doc, {f"{doc}/{i}" for i in refs}, row)
        for (doc, refs), row in zip(labels, rows, strict=True)
    ]
    methods = {name: summary(cases, name) for name in ("original", "local", "context")}
    require(
        methods["original"]["found"] == 686
        and sum(len(t) for _, t, _ in cases) == 1586,
        "Reference",
    )
    gains = {k: compare(cases, k) for k in ("original", "local")}
    return {
        **data,
        "seal": digest(FILE),
        "methods": methods,
        "comparisons": gains,
        "repeat": all(g["recall"]["interval"][0] > 0 for g in gains.values()),
        "promotion": False,
    }


if __name__ == "__main__":
    (action,) = sys.argv[1:]
    if action == "pin":
        save(PLAN, plan())
    elif action == "run":
        run()
    else:
        require(action == "score", "Action")
        print(json.dumps(score(), sort_keys=True, allow_nan=False, indent=2))
