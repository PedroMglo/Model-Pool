"""Measure shortlist recall separately from the downstream model decisions."""

import json
import resource
import sys
import time

import faquad
import paired
import squad_context as corpus
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save

from examples.passage_index import PassageIndex
from model_pool_mcp.qualification import seal
from model_pool_mcp.retrieval import lexical

PLAN = HERE / "index-plan.json"
ROOT = corpus.BASE / "index"
METHODS = ("words", "expanded")
GROUPS = ("squad", "support", "faquad")


def population(group, *, labels=False):
    require(group in GROUPS, "Unknown group")
    pool = set()
    rows = {}
    if group == "faquad":
        docs = faquad.read("dev")
        pool.update(
            p["context"].strip() for d in faquad.read("train") for p in d["paragraphs"]
        )
    else:
        path = corpus.BASE / "dev.json"
        require(digest(path) == corpus.SHA, "Source")
        docs = corpus.read(path)["data"]
    for doc in docs:
        records = {}
        for p in doc["paragraphs"]:
            passage = p["context"].strip()
            pool.add(passage)
            for q in p["qas"]:
                key = seal(q["id"])
                require(key not in records, "Duplicate")
                records[key] = (
                    (seal(doc["title"]), passage) if labels else q["question"].strip()
                )
        keys = sorted(records)
        if group == "squad":
            keys = keys[2:18]
        if group == "support":
            keys = keys[1:2]
        require(not rows.keys() & set(keys), "Overlap")
        rows.update({k: records[k] for k in keys})
    require(
        (len(rows), len(pool))
        == {"squad": (768, 2067), "support": (48, 2067), "faquad": (63, 249)}[group],
        "Population",
    )
    return sorted(pool, key=seal), dict(sorted(rows.items()))


def plan():
    verify()
    return {
        "protocol": LOCK,
        "isolation": network(),
        "files": {
            p: digest(HERE.parent / p)
            for p in (
                "examples/passage_index.py",
                "benchmarks/index_trial.py",
                "benchmarks/paired.py",
                "benchmarks/support-plan.json",
                "benchmarks/faquad-plan.json",
                "benchmarks/squad-context-plan.json",
                "benchmarks/faquad.py",
                "benchmarks/squad_context.py",
                "src/model_pool_mcp/retrieval.py",
            )
        },
        "samples": {group: seal(population(group)) for group in GROUPS},
        "primary": "SQuAD v1.1 dev question ID hash positions 3 to 18 per article. Measure source recall at 8. Require a positive lower bound on paired improvement by article, plus no net losses on the previously used 48 second questions and FaQuAD dev.",
        "secondary": "Recall at 1 and 16. Identify recovered misses and lost hits. Count changed lists and short lists. No downstream answer claim.",
        "methods": "BM25 word index versus same index plus adjacent word pairs and within-word four-character fragments, each additional score scaled to a quarter of the maximum word score (or one before weighting if no word matched). Natural ties in stable passage hash order. Only positive scores.",
        "max_seconds": 120,
        "max_mib": 1024,
        "scope": "Consumer component only. No model. No promotion. Previous SQuAD articles, new question IDs. FaQuAD is retrospective.",
    }


def measure(group, name, pin):
    require(name in METHODS and group in GROUPS, "Arm")
    pool, queries = population(group)
    require(seal((pool, queries)) == pin["samples"][group], "Inputs")
    start = time.monotonic()
    index = PassageIndex(pool, expand=name == "expanded")
    built = time.monotonic()
    predictions = {k: index.search(q, limit=16) for k, q in queries.items()}
    end = time.monotonic()
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    require(
        0 < end - start <= pin["max_seconds"] and 0 < peak <= 1024 * pin["max_mib"],
        "Budget",
    )
    return {
        "build": built - start,
        "search": end - built,
        "peak": peak,
        "predictions": predictions,
        "plan": digest(PLAN),
        "group": group,
        "name": name,
    }


def score(group, pin):
    pool, queries = population(group)
    texts, labels = population(group, labels=True)
    require(pool == texts and queries.keys() == labels.keys(), "Alignment")
    positions = {p: i for i, p in enumerate(pool)}
    costs, lists, receipts = {}, {}, {}
    for name in METHODS:
        path = ROOT / f"{group}-{name}.json"
        data = json.loads(path.read_text())
        rows = data["predictions"]
        require(
            data["plan"] == digest(PLAN)
            and data["group"] == group
            and data["name"] == name
            and 0 < data["build"]
            and 0 < data["search"]
            and data["build"] + data["search"] <= pin["max_seconds"]
            and 0 < data["peak"] <= pin["max_mib"] * 1024
            and rows.keys() == queries.keys()
            and all(
                len(r) == len(set(r)) <= 16
                and all(type(i) is int and 0 <= i < len(pool) for i in r)
                for r in rows.values()
            ),
            "Receipt",
        )
        costs[name] = {k: data[k] for k in ("build", "search", "peak")}
        receipts[name] = digest(path)
        lists[name] = rows
    for k in list(queries)[:8]:
        values = lexical(queries[k], pool)
        require(
            lists["words"][k]
            == sorted(
                (i for i, v in enumerate(values) if v > 0), key=lambda i: -values[i]
            )[:16],
            "BM25 mismatch",
        )
    results = {}
    for cutoff in (1, 8, 16):
        hits = {}
        for name, rows in lists.items():
            hits[name] = {
                k: int(positions[labels[k][1]] in r[:cutoff]) for k, r in rows.items()
            }
        results[str(cutoff)] = {
            "hits": {name: sum(v.values()) for name, v in hits.items()},
            "short": {
                name: sum(len(r) < cutoff for r in rows.values())
                for name, rows in lists.items()
            },
            "changed": sum(
                set(lists["words"][k][:cutoff]) != set(lists["expanded"][k][:cutoff])
                for k in queries
            ),
            "paired": paired.paired(
                [(labels[k][0], hits["words"][k], hits["expanded"][k]) for k in queries]
            ),
        }
    return {"costs": costs, "receipts": receipts, "results": results}


def report(pin):
    files = {p.name: digest(p) for p in ROOT.glob("*.json")}
    require(
        files
        == json.loads((ROOT / "seal").read_text())
        == {
            f"{g}-{m}.json": files.get(f"{g}-{m}.json") for g in GROUPS for m in METHODS
        },
        "Seal",
    )
    groups = {g: score(g, pin) for g in GROUPS}
    changes = {k: v["results"]["8"]["paired"] for k, v in groups.items()}
    return {
        "plan": digest(PLAN),
        "seal": digest(ROOT / "seal"),
        "groups": groups,
        "passed": changes["squad"]["interval"][0] > 0
        and all(changes[k]["delta"] >= 0 for k in ("support", "faquad")),
        "promotion": False,
    }


if __name__ == "__main__":
    args = sys.argv[1:]
    pin = plan()
    if args == ["pin"]:
        save(PLAN, pin)
    else:
        require(json.loads(PLAN.read_text()) == pin, "Plan drift")
        if args == ["score"]:
            print(json.dumps(report(pin), indent=2, sort_keys=True, allow_nan=False))
        elif args == ["seal"]:
            files = {p.name: digest(p) for p in ROOT.glob("*.json")}
            require(len(files) == len(METHODS) * len(GROUPS), "Incomplete")
            save(ROOT / "seal", files)
        else:
            group, name = args
            save(ROOT / f"{group}-{name}.json", measure(group, name, pin))
