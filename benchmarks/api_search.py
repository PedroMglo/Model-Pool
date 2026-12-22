"""Direct MCP replay on static Python source. Never execute a candidate."""

import ast
import asyncio
import itertools
import json
import math
import os
import re
import sys
import time
from collections import defaultdict
from statistics import median

import symbol_inventory as library
from check import HERE, LOCK, digest, require
from disconnected_trial import network
from isolation_probe import connect
from wheel_inventory import peak

from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.retrieval import lexical

PLAN = HERE / "api-search-plan.json"
LABELS = {
    "jinja2": "rendering templates and processing text",
    "packaging": "packaging Python software and managing versions",
}
MODELS = {
    "embed": "e5-small",
    "embed_code": "jina-code",
    "classify": "nli-minilm",
    "rerank": "mmarco-minilm",
    "semantic": "e5-small",
}
POLICY = {"max_seconds": 45, "max_steps": 3, "max_threads": 1, "max_mib": 3500}
LIMIT = 360
DIMS = {"embed": 384, "embed_code": 768}


def sample(text):
    for node in ast.parse(text).body:
        if not isinstance(node, ast.FunctionDef) or node.name.startswith("_"):
            continue
        doc = ast.get_docstring(node)
        if not doc or len(node.body) < 2:
            continue
        query = " ".join(doc.split("\n\n")[0].split())
        if not 30 <= len(query) <= 200 or node.name.casefold() in query.casefold():
            continue
        node.body = node.body[1:]
        node.decorator_list = []
        code = ast.unparse(node)
        if 35 <= len(code) <= 800 and query not in code:
            yield node.name, query, code


def groups():
    ready = {}
    seen = set()
    for name in LABELS:
        rows = [r for p in library.paths(name) for r in sample(library.source(p))]
        distinct = []
        for record in sorted(rows, key=seal):
            if not seen.intersection(record):
                distinct.append([name, *record])
                seen.update(record)
        ready[name] = distinct
    size = min(16, *(len(v) for v in ready.values()))
    require(size >= 8, "Population")
    size = 8 * (size // 8)
    return {k: len(v) for k, v in ready.items()}, [
        sorted([r for v in ready.values() for r in v[i : i + 8]], key=seal)
        for i in range(0, size, 8)
    ]


def plan(sizes, blocks):
    require(os.getenv("MODEL_POOL_CONSUMER") == "api-search", "Consumer")
    ref = library.receipt()
    require(
        ref["packages"] == json.loads(library.PLAN.read_text())["packages"], "Packages"
    )
    models = {}
    for model in sorted(set(MODELS.values())):
        state = verify_artifacts(model)
        require(state["status"] == "ok", "Installed model")
        models[model] = state["revision"]
    return {
        "protocol": LOCK,
        "dataset": seal(ref["packages"]),
        "engine": ref["engine"],
        "hardware": ref["hardware"],
        "isolation": network(),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "api_search.py",
                "symbol_inventory.py",
                "symbols-plan.json",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "wheel_inventory.py",
            )
        },
        "pool": sizes,
        "partition": seal(blocks),
        "labels": LABELS,
        "models": models,
        "providers": MODELS,
        "blocks": len(blocks),
        "policy": POLICY,
        "case_seconds": LIMIT,
        "scope": "Known modules. Top-level public functions, first documentation paragraph 30-200 chars excluding own literal name, decommented and unparsed code 35-800 chars without decorator or own docstring. Deduplicate names, queries and code by hash order. Up to two blocks of eight functions per package. Shuffle passages independently from queries. No imports, project changes or automatic execution.",
        "method": "Find implementation from English documentation. Primary unique top-one match. Native mMARCO rerank vs cooperative semantic BM25/E5. Separate diagnostics from two batched embedding roles per encoder per block, BM25 and equal rank fusion with Jina. A score tie at the top abstains. Also measure package association from the first classification label and exact locations via literal on the same snippets with a supplied function name. Only literal locations represent exact answers. This is a replay, with no qualification.",
    }


def leader(scores):
    ordered = sorted(range(len(scores)), key=lambda i: -scores[i])
    return (
        ordered[0]
        if not math.isclose(scores[ordered[0]], scores[ordered[1]], rel_tol=1e-12)
        else None
    )


def fusion(*scores):
    return [
        sum(1 / (61 + sum(t > s[i] for t in s)) for s in scores)
        for i in range(len(scores[0]))
    ]


def exact(text, query):
    return [
        (line, m.start() + 1)
        for line, s in enumerate(text.splitlines(), 1)
        for m in re.finditer(re.escape(query), s)
    ]


async def invoke(client, cap, inputs, stats, audit):
    req = {"capabilities": [cap], "inputs": inputs, "policy": POLICY}
    pre = await client.tool("preview", request=req)
    require(pre["status"] == "preview" and not pre["execution"]["steps"], "Preview")
    if audit:
        policy = (
            {**POLICY, "exclude": [cap]}
            if cap == "literal"
            else {**POLICY, "exclude_models": [MODELS[cap]]}
        )
        control = await client.tool("analyze", request={**req, "policy": policy})
        ex = control["execution"]
        require(
            not ex["models_loaded"] and not ex["generative_calls"], "Excluded model"
        )
        if cap != "semantic":
            require(
                control["status"] != "ok" and not control.get("result"),
                "Excluded result",
            )
        elif control["status"] == "ok":
            require(control["result"]["participants"] == ["bm25"], "Lexical fallback")
    start = time.monotonic()
    out = await client.tool("analyze", request=req)
    seconds = time.monotonic() - start
    ex = out["execution"]
    result = out.get("result")
    require(
        out["status"] == "ok"
        and result
        and out["result_evidence"][cap]
        and out["evidence"],
        f"Missing {cap} result",
    )
    require(
        ex["steps"] == (["embed", "rerank"] if cap == "semantic" else [cap])
        and not ex["generative_calls"]
        and ex["models_loaded"] == int(cap != "literal"),
        "Execution",
    )
    memory = max(peak(client), ex.get("peak_tree_rss_kib") or 0)
    require(
        seconds < POLICY["max_seconds"] and memory <= POLICY["max_mib"] * 1024,
        "Resource limits",
    )
    stats[cap].append([seal(result), seconds, memory, audit])
    return result


async def encode(client, cap, queries, codes, stats, pin):
    vectors = []
    for role, strings in (("passage", codes), ("query", queries)):
        result = await invoke(
            client,
            cap,
            {"texts": strings, "embedding_role": role},
            stats,
            role == "passage",
        )
        require(
            result["role"] == role
            and pin["models"][MODELS[cap]] in result["representation_id"]
            and len(result["vectors"]) == len(strings)
            and all(
                len(v) == DIMS[cap] and abs(math.hypot(*v) - 1) < 1e-4
                for v in result["vectors"]
            ),
            "Vectors",
        )
        vectors.append(result["vectors"])
    return [
        [math.fsum(x * y for x, y in zip(a, b, strict=True)) for b in vectors[0]]
        for a in vectors[1]
    ]


def summary(rows):
    times = sorted(r[1] for r in rows)
    return {
        "calls": len(rows),
        "p50": median(times),
        "p95": times[math.ceil(0.95 * len(times)) - 1],
        "max": max(times),
        "seconds": sum(times),
        "evidence": seal(rows),
        "peak": max(r[2] for r in rows),
        "controls": sum(r[3] for r in rows),
    }


def compare(records):
    table = {}
    for key in records[0]["answers"]:
        hits = [r["answers"][key] == r["gold"] for r in records]
        base = [r["answers"]["rerank"] == r["gold"] for r in records]
        table[key] = {
            "first": sum(hits),
            "answered": sum(r["answers"][key] is not None for r in records),
            "gained": sum(a and not b for a, b in zip(hits, base, strict=True)),
            "lost": sum(b and not a for a, b in zip(hits, base, strict=True)),
            "shared_errors": sum(
                not a and not b for a, b in zip(hits, base, strict=True)
            ),
        }
    return {
        "n": len(records),
        "ranks": table,
        "classified": sum(r["classified"] for r in records),
        "class_answers": sum(r["class_answer"] for r in records),
        "exact": sum(r["exact"] for r in records),
    }


async def run(pin, blocks):
    stats = defaultdict(list)
    records = []
    times = []
    start = time.monotonic()
    async with connect({}, ["api_search_private_marker", str(HERE.parent)]) as client:
        for index, block in enumerate(blocks):
            tick = time.monotonic()
            text = "\n\n".join(row[-1] for row in block)
            ordered = sorted(block, key=lambda row: seal(row[2]))
            docs = [row[2] for row in ordered]
            codes = [row[-1] for row in block]
            scores = {}
            for cap in list(DIMS)[:: 1 if index == 0 else -1]:
                scores[cap] = await encode(client, cap, docs, codes, stats, pin)
            for i, (name, ident, query, code) in enumerate(ordered):
                needle = "def " + ident + "("
                loc = await invoke(
                    client, "literal", {"text": text, "query": needle}, stats, i == 0
                )
                expected = exact(text, needle)
                hit = (
                    loc["count"] == len(expected) == 1
                    and [(m["line"], m["column"]) for m in loc["matches"]] == expected
                )
                classification = await invoke(
                    client,
                    "classify",
                    {"text": query, "labels": list(LABELS.values())},
                    stats,
                    i == 0,
                )
                labels = classification["labels"]
                require(
                    sorted(r["label"] for r in labels) == sorted(LABELS.values()),
                    "Labels",
                )
                top = leader([r["score"] for r in labels])
                picked = {k: v[i] for k, v in scores.items()}
                picked["lexical"] = lexical(query, codes)
                for cap in ["semantic", "rerank"] if i % 2 else ["rerank", "semantic"]:
                    result = await invoke(
                        client,
                        cap,
                        {
                            "passages": codes,
                            "query": query,
                            "retrieval_mode": "cooperative"
                            if cap == "semantic"
                            else "rerank",
                        },
                        stats,
                        i == 0,
                    )
                    ranking = result["ranking"]
                    require(
                        sorted(r["index"] for r in ranking) == list(range(16))
                        and all(r["text"] == codes[r["index"]] for r in ranking)
                        and all(
                            a["score"] >= b["score"]
                            for a, b in itertools.pairwise(ranking)
                        ),
                        "Permutation",
                    )
                    picked[cap] = [
                        v["score"] for v in sorted(ranking, key=lambda h: h["index"])
                    ]
                picked["fusion"] = fusion(picked["rerank"], picked["embed_code"])
                answers = {k: leader(s) for k, s in picked.items()}
                answers["agreement"] = (
                    answers["rerank"]
                    if answers["embed_code"] == answers["rerank"]
                    else None
                )
                records.append(
                    {
                        "package": name,
                        "gold": codes.index(code),
                        "answers": answers,
                        "classified": top is not None
                        and labels[top]["label"] == LABELS[name],
                        "class_answer": top is not None,
                        "exact": hit,
                    }
                )
            times.append(time.monotonic() - tick)
            print(f"Completed block {index}", file=sys.stderr, flush=True)
    require(plan(*groups()) == pin, "Drift")
    result = {
        "receipt": pin,
        "resources": {k: summary(v) for k, v in stats.items()},
        "pooled": compare(records),
        "packages": {
            name: compare([r for r in records if r["package"] == name])
            for name in LABELS
        },
        "measurements": records,
    }
    result["max_case"] = time.monotonic() - start - sum(times) + max(times)
    require(result["max_case"] < LIMIT, "Deadline")
    return result


if __name__ == "__main__":
    sizes, blocks = groups()
    pin = plan(sizes, blocks)
    if sys.argv[1] == "plan":
        print(json.dumps(pin, indent=2))
    else:
        require(sys.argv[1] == "run" and pin == json.loads(PLAN.read_text()), "Drift")
        print(json.dumps(asyncio.run(run(pin, blocks)), indent=2, allow_nan=False))
