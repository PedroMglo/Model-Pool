"""Direct and caller-indexed costs for identical public sources, queries and target locations."""

import argparse
import asyncio
import json
import math
import statistics
import time
from contextlib import ExitStack
from pathlib import Path

from benchmarks import complex_databases as db
from benchmarks import read_again as prep
from benchmarks import timeline_qualification as timeline
from benchmarks.campaign_report import timing
from benchmarks.complex_inputs import granted
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_pilot import query_vector
from benchmarks.paired_documents import normalized
from benchmarks.parallel_qa import checked_call
from benchmarks.resource_probe import measured
from model_pool_mcp.source_ranking import alignment

ARMS = ("direct_lexical", "indexed_lexical", "direct_hybrid", "indexed_hybrid")
K = 5


def cases(kind):
    if kind == "csv":
        for ticket in (6101, 6104, 6105, 6108, 6111, 6116, 6119, 6120):
            code = f"EX-{ticket}"
            record = 1 + (ticket - 6101) * 7
            for lang, prompt in (
                ("pt", f"Em que data e para onde vai o envio {code}?"),
                ("en", f"When and where is shipment {code} going?"),
            ):
                yield lang, prompt, (code, record) if ticket < 6120 else None
        return
    for i, (key, count) in enumerate(zip(prep.WINDOWS, (3, 1, 3), strict=True), 1):
        for j in range(count):
            low, high, phrase = timeline.references(key)[0][j]
            pt, en = timeline.PROMPTS[key][j]
            for lang, prompt in (
                ("pt", f"Quando se vê {pt} no ecrã?"),
                ("en", f"When is {en} shown on screen?"),
            ):
                yield lang, prompt, (f"source-{i}", low, high, phrase)
    yield "pt", "Em que segundo aparece o código ZQ-775?", None
    yield "en", "At what time is code ZQ-775 displayed?", None


async def direct(session, files, question, mode):
    with ExitStack() as stack:
        sources = [
            {"file_ref": stack.enter_context(granted(path)), **scope}
            for path, _, scope in files
        ]
        request = {
            "question": question,
            "sources": sources,
            "policy": prep.POLICY,
            "limit": K,
            "strategy": mode,
        }
        reply = await session.call_tool("ask_sources_v1", {"request": request})
        out = reply.structuredContent
        if (
            reply.isError
            or not out
            or out.get("status") not in {"ok", "insufficient_evidence"}
            or out["gaps"]
        ):
            codes = [
                r["code"]
                for r in (out or {}).get("errors", []) + (out or {}).get("gaps", [])
            ]
            raise ValueError(f"Direct failure {codes}")
        if [s["revision"] for s in out["sources"]] != [v for _, v, _ in files]:
            raise ValueError("Wrong content revision")
        return out["hits"], out["visual_hits"], out["contact"]["has_anchor"], 0.0


async def indexed(session, kind, question, mode, *, cached_text=None):
    q_ms = 0
    results = []
    for table in [prep.RECORDS] if kind == "csv" else [prep.CAPTIONS, prep.VISUAL]:
        visual = table == prep.VISUAL
        if visual and mode == "lexical":
            continue
        search = {
            "query": question,
            "strategy": "dense" if visual else mode,
            "pool_size": 64,
        }
        if mode == "hybrid" and cached_text is not None and not visual:
            search["vector"] = cached_text
        elif mode == "hybrid":
            before = time.perf_counter()
            out = await checked_call(
                session,
                "analyze",
                {
                    "capabilities": ["embed_visual_query" if visual else "embed"],
                    "inputs": {"query": question}
                    if visual
                    else {"texts": [question], "embedding_role": "query"},
                    "policy": prep.POLICY,
                    "language": "multilingual",
                },
            )
            search["vector"] = query_vector(out, "text")
            q_ms += 1000 * (time.perf_counter() - before)
        req = {
            "query": question,
            "limit": K,
            "provider_id": table,
            "search": search,
            "policy": prep.POLICY,
            "selection": "distinct_parents",
        }
        reply = await session.call_tool("knowledge_v1", {"request": req})
        out = reply.structuredContent
        if (
            reply.isError
            or not out
            or out.get("status") not in {"ok", "insufficient_evidence"}
        ):
            codes = [r.get("code") for r in (out or {}).get("errors", [])]
            raise ValueError(f"Provider failure {codes}")
        results.append(out["hits"])
    return (
        results[0],
        results[1] if len(results) > 1 else [],
        alignment(question, results[0])["has_anchor"],
        q_ms,
    )


def candidate_key(c):
    src = c["source"]
    return (
        src["source_id"],
        src["revision"],
        src.get("locator"),
        src.get("timestamp_start"),
        c["derivation"],
        c.get("text"),
    )


def credit(kind, target, c, *, frame=False):
    if not target:
        return False
    src = c["source"]
    if kind == "csv":
        code, n = target
        return (
            src["locator"].startswith(f"record={n}&")
            and json.loads(c["text"])["ticket"] == code
        )
    key, lo, hi, text = target
    return (
        src["source_id"] == key
        and lo <= src["timestamp_start"] < hi
        and (
            frame
            or (c["derivation"] == "ocr" and normalized(text) in normalized(c["text"]))
        )
    )


def score(kind, target, hits, frames, inventory):
    for hit in hits + frames:
        if candidate_key(hit["candidate"]) not in inventory:
            raise ValueError("The direct and indexed evidence identities differ")
    first = next(
        (i for i, h in enumerate(hits, 1) if credit(kind, target, h["candidate"])), 0
    )
    return {
        "correct": bool(first),
        "first_correct": first == 1,
        "mrr": 1 / first if first else 0,
        "frame_in_range": any(
            credit(kind, target, h["candidate"], frame=True) for h in frames
        ),
    }


def metrics(rows):
    positives = [r for r in rows if r["target"]]
    result = {}
    for arm in ARMS:
        data = [r[arm] for r in rows]
        result[arm] = {
            "elapsed": timing([s["elapsed_ms"] for s in data]),
            "query_encoding": timing([s["encoding_ms"] for s in data])
            if arm == "indexed_hybrid"
            else None,
            "positive": len(positives),
            "negative": len(rows) - len(positives),
            "correct_top_k": sum(r[arm]["correct"] for r in positives),
            "correct_first": sum(r[arm]["first_correct"] for r in positives),
            "mrr": round(sum(r[arm]["mrr"] for r in positives) / len(positives), 6),
            "correct_with_contact": sum(
                r[arm]["correct"] and r[arm]["contact"] for r in positives
            ),
            "negative_with_contact": sum(
                r[arm]["contact"] for r in rows if not r["target"]
            ),
            "frame_in_range": sum(r[arm]["frame_in_range"] for r in positives),
        }
    return result


def compare(rows, preparation):
    savings = [
        r["direct_hybrid"]["elapsed_ms"] - r["indexed_hybrid"]["elapsed_ms"]
        for r in rows
    ]
    median = statistics.median(savings)
    cost = preparation["total_ms"] if preparation["created"] else None
    return {
        "median_saved_ms": round(median, 3),
        "break_even": math.ceil(cost / median)
        if cost is not None and median > 0
        else None,
        "identical_text_order": sum(r["same_text"] for r in rows),
        "identical_visual_order": sum(r["same_frames"] for r in rows)
        if len(preparation["tables"]) > 1
        else None,
        "paired_positives": sum(
            r["target"]
            and r["direct_hybrid"]["correct"]
            and r["indexed_hybrid"]["correct"]
            for r in rows
        ),
    }


async def evaluate(args, kind, preparation):
    files = prep.sources(kind, args.folder, args.assets)
    data = json.loads((args.cache / f"{kind}.json").read_text())
    scope = {prep.RECORDS} if kind == "csv" else {prep.VISUAL, prep.CAPTIONS}
    if set(data) != scope:
        raise ValueError("Wrong test relation set")
    inventory = {
        candidate_key(i["candidate"]) for values in data.values() for i in values
    }
    if {key[1] for key in inventory} != {rev for _, rev, _ in files}:
        raise ValueError("Stored files changed")
    reader = db.provision(prep.DATABASES[kind], data)
    rows = []
    async with registered_mcp_session(
        reader, data, profiles=prep.PROFILES, queue_ms=10000
    ) as session:
        for i, (lang, question, target) in enumerate(cases(kind)):
            row = {"language": lang, "target": bool(target)}
            orders = {}
            start = i % len(ARMS)
            for arm in ARMS[start:] + ARMS[:start]:
                route, mode = arm.split("_")
                begin = time.perf_counter()
                hits, frames, contact, encoded = await (
                    direct(session, files, question, mode)
                    if route == "direct"
                    else indexed(session, kind, question, mode)
                )
                elapsed = 1000 * (time.perf_counter() - begin)
                row[arm] = {
                    "elapsed_ms": round(elapsed, 3),
                    "encoding_ms": round(encoded, 3),
                    "contact": contact,
                    **score(kind, target, hits, frames, inventory),
                }
                if mode == "hybrid":
                    orders[route] = [
                        [candidate_key(h["candidate"]) for h in group]
                        for group in (hits, frames)
                    ]
            row.update(
                same_text=orders["direct"][0] == orders["indexed"][0],
                same_frames=orders["direct"][1] == orders["indexed"][1],
            )
            rows.append(row)
            print(kind, i + 1, [round(row[a]["elapsed_ms"]) for a in ARMS], flush=True)
    return {
        "preparation": preparation,
        "results": metrics(rows),
        "comparison": compare(rows, preparation),
        "observations": rows,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--kind", choices=prep.DATABASES, required=True)
    parser.add_argument("--measure-device", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    preparation = json.loads((args.cache / "preparation.json").read_text())
    with measured(device=args.measure_device) as resources:
        trial = asyncio.run(evaluate(args, args.kind, preparation["timing"][args.kind]))
    report = {
        "schema_version": 1,
        "kind": args.kind,
        "k": K,
        "resources": resources,
        "joint_preparation_resources": preparation["resources"],
        **trial,
    }
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
