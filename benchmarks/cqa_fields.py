"""Post-study first-stage diagnostic. No model predictions or calls are replaced."""

import json
import resource
import subprocess
import sys
import time

import paired
from check import HERE, LOCK, digest, require, verify
from cqa_score import judgments
from cqa_trial import FILES, ROOT, N, read
from disconnected_trial import network
from horizon_trial import save

from examples.field_search import FieldSearch
from model_pool_mcp.qualification import seal

DIR = ROOT / "fields"
PLAN = HERE / "cqa-fields-plan.json"
SOURCE = HERE / "results/cqa.json"
ARMS = ["words", "expanded", "body", "combined", "combined_expanded"]
CUTOFFS = [1, 8, 16]


def inventory():
    verify()
    network()
    require(
        all(
            digest(ROOT / k) == v
            for k, v in FILES.items()
            if not k.startswith("qrels/")
        ),
        "Files",
    )
    data = json.loads(
        subprocess.check_output(
            [ROOT.parent / "Q05/reader/bin/python", "-I", HERE / "cqa_fields_read.py"],
            timeout=60,
        )
    )
    require(
        data["version"] == "26.0.1"
        and len(data["corpus"]) == 40221
        and len(data["queries"]) == N,
        "Population",
    )
    pool = sorted(data["corpus"], key=lambda p: seal(p[0]))
    queries = sorted(data["queries"], key=lambda p: seal(p[0]))
    return pool, queries


def plan(pool, queries):
    return {
        "protocol": LOCK,
        "prior": digest(SOURCE),
        "files": FILES,
        "partition": seal([pool, queries]),
        "arms": ARMS,
        "cutoffs": CUTOFFS,
        "seconds": 1200,
        "max_mib": 3500,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "cqa_fields.py",
                "cqa_fields_read.py",
                "cqa_trial.py",
                "cqa_score.py",
                "paired.py",
                "../examples/field_search.py",
                "../examples/passage_index.py",
            )
        },
        "primary": "Compare combined title and body against original title BM25 at eight. Equal per-query peak weights. Keep stable digest ID ties. Pair any positive in list by query. Report gained and lost queries. Only English test. No reranking or injected reference.",
        "scope": "Diagnostic after inspecting title retrieval results. Existing words and expanded title controls. Also body alone and body with expanded titles. No quality qualification.",
    }


def measure(arm):
    pool, queries = inventory()
    pin = plan(pool, queries)
    require(pin == read(PLAN), "Plan")
    titles = [r[1].strip() for r in pool]
    bodies = [r[2].strip() for r in pool]
    start = time.monotonic()
    index = FieldSearch(
        bodies if arm == "body" else titles,
        bodies if arm.startswith("combined") else None,
        expand=arm.endswith("expanded"),
    )
    built = time.monotonic()
    preds = {q: index.search(text.strip(), limit=16) for q, text in queries}
    end = time.monotonic()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    require(
        0 < peak <= 1024 * pin["max_mib"] and end - start <= pin["seconds"], "Budget"
    )
    save(
        DIR / (arm + ".json"),
        {
            "plan": digest(PLAN),
            "arm": arm,
            "predictions": preds,
            "build": built - start,
            "search": end - built,
            "peak": peak,
        },
    )


def score():
    pool, queries = inventory()
    pin = plan(pool, queries)
    require(pin == read(PLAN), "Plan")
    receipts = read(DIR / "seal")
    require(
        (DIR / "stamp").read_text().strip() == digest(DIR / "seal")
        and set(receipts) == set(ARMS),
        "Holdout",
    )
    methods = {}
    for arm in ARMS:
        path = DIR / (arm + ".json")
        require(receipts[arm] == digest(path), "Receipt")
        row = read(path)
        require(
            row["plan"] == digest(PLAN)
            and row["arm"] == arm
            and row["predictions"].keys() == dict(queries).keys()
            and all(
                len(p) == len(set(p)) <= 16
                and all(type(i) is int and 0 <= i < len(pool) for i in p)
                for p in row["predictions"].values()
            ),
            "Output",
        )
        methods[arm] = row
    original = read(ROOT / "predictions/seal")
    require(digest(ROOT / "predictions/seal") == read(SOURCE)["receipts"], "Prior")
    for i, (q, query) in enumerate(queries):
        path = ROOT / f"predictions/{i:04}.json"
        require(original["files"][path.name] == digest(path), "Original packet")
        positions = methods["words"]["predictions"][q][:8]
        order = sorted(positions, key=lambda p: seal([q, pool[p][0]]))
        x = {
            "query": query.strip(),
            "passages": [pool[p][1].strip() for p in order],
            "retrieval_mode": "cooperative",
            "retrieval_overflow": "pool",
        }
        ids = [pool[p][0] for p in order]
        require(
            read(path)["input"]
            in (seal([q, x, ids, None]), seal([q, x, ids, order.index(positions[0])])),
            "Prior list mismatch",
        )
    key = "qrels/english/test.tsv"
    require(digest(ROOT / key) == FILES[key], "Labels")
    labels = judgments(ROOT / key, set(dict(queries)), {p[0] for p in pool})
    report = {}
    for arm, row in methods.items():
        stats = {}
        for k in CUTOFFS:

            def hits(name, q, limit):
                return int(
                    any(
                        pool[p][0] in labels[q]
                        for p in methods[name]["predictions"][q][:limit]
                    )
                )

            pairs = [(q, hits("words", q, k), hits(arm, q, k)) for q, _ in queries]
            stats[str(k)] = {
                "hits": sum(t[2] for t in pairs),
                "paired": paired.paired(pairs),
            }
        report[arm] = {
            "stats": stats,
            **{v: row[v] for v in ("build", "search", "peak")},
        }
    require(
        report["words"]["stats"]["8"]["hits"] == read(SOURCE)["groups"]["present"]["n"],
        "Baseline",
    )
    return {
        "plan": digest(PLAN),
        "seal": digest(DIR / "seal"),
        "methods": report,
        "queries": N,
        "promotion": False,
    }


if __name__ == "__main__":
    mode = sys.argv[1]
    if mode == "pin":
        save(PLAN, plan(*inventory()))
    elif mode == "run":
        DIR.mkdir()
        for arm in ARMS:
            subprocess.run([sys.executable, __file__, arm], check=True, timeout=1200)
        save(DIR / "seal", {k: digest(DIR / (k + ".json")) for k in ARMS})
        (DIR / "stamp").write_text(digest(DIR / "seal"))
    elif mode == "score":
        print(json.dumps(score(), sort_keys=True, indent=2))
    else:
        require(mode in ARMS, "Argument")
        measure(mode)
