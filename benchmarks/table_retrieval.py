"""Run scoped TAT-QA retrieval via read-only pgvector through MCP stdio."""

import argparse
import asyncio
import json
import time
from collections import Counter, defaultdict
from pathlib import Path

from benchmarks import multihop as hop
from benchmarks import report_contexts as corpus
from benchmarks.campaign_report import timing
from benchmarks.complex_databases import DOCS, provision
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_pilot import POLICY
from benchmarks.ranking_metrics import rank_metrics
from benchmarks.resource_probe import measured

K, POOL, BUDGET = 4, 16, 900
ARMS = tuple(
    (layout, method)
    for layout in corpus.LAYOUTS
    for method in ("dense", "lexical", "hybrid")
)
RECEIPTS = {
    "holdout": {
        "source": corpus.PARTITIONS["mapped"][1],
        "excluded_dev": corpus.PARTITIONS["dev"][1],
        "records": "27a9bc4e71c839d343a97306f4fee61d9fa2f139e705efd4cb65b222d4fe550a",
        "questions": "395d42c877e860813eff26396df253064a41011c40318f0a432ddc9fd184edc7",
        "labels": "39143765d304c37c3168d19bb0fb995d1aa86ffd5ed8be60864973dc37ef90d2",
    },
    "dev": {
        "source": corpus.PARTITIONS["dev"][1],
        "records": "3ff09229fc58013b2c61973d0bce9fd9f0a0d6569e7c1a35ee30b2c5f72029a7",
        "questions": "281186f8c01eb1bb75dfe50c06dd254091bb47f7f0bd51661ee16b63ebc73526",
        "labels": "451e09f77bdf0725db61ab987374f2a14ace14e389280942d239718f5339a0d8",
    },
    "mapped": {
        "source": corpus.PARTITIONS["mapped"][1],
        "records": "89190795acbe24be126818b25d2aab75a4962b70e428da788f667aa7be97ab1d",
        "questions": "00ae911ed730613e14adcf805a102b94d994f0a0ba07413a12c9d1d8b013965d",
        "labels": "e762a1e3ebb637b42959178870be76bd24a30cc9380e6bde4a13c1d321dec4b4",
    },
}


HELD_ARMS = (
    ("flat", "dense"),
    ("short", "dense"),
    ("sections", "dense"),
    ("sections", "dense_parents"),
)


async def retrieve(session, q, table, layout, method, by_id):
    strategy = "dense" if method == "dense_parents" else method
    search = {
        "query": q["query"],
        "strategy": strategy,
        "pool_size": POOL,
        "filters": {
            "document_id": q["context"],
            "revision": corpus.REVISION,
            "metadata": {"layout": layout},
        },
    }
    if method != "lexical":
        search["vector"] = q["query_vector"]
    req = {
        "query": q["query"],
        "language": "en",
        "provider_id": table,
        "policy": POLICY.model_dump(),
        "search": search,
        "selection": "distinct_parents" if method == "dense_parents" else "ranked",
        "limit": K,
    }
    begin = time.perf_counter()
    reply = await session.call_tool("knowledge_v1", {"request": req})
    elapsed = round((time.perf_counter() - begin) * 1000, 3)
    response = reply.structuredContent
    if (
        reply.isError
        or not response
        or response["status"] not in {"ok", "insufficient_evidence"}
    ):
        raise ValueError("Retrieval failed")
    ranked = []
    for hit in response["hits"]:
        candidate = hit["candidate"]
        key = candidate["id"]
        # A hybrid shortlist can contain a row found by FTS alone when
        # its document has more than POOL passages. Only a dense hit
        # actually used a vector and must carry the representation.
        channels = {s["channel"] for s in hit["source_ranks"]}
        permitted = {"dense", "lexical"} if method == "hybrid" else {strategy}
        if not channels or not channels <= permitted:
            raise ValueError("Unexpected search channel")
        hop.verify_projection(candidate, by_id[key], dense="dense" in channels)
        if (
            candidate["source"]["revision"] != corpus.REVISION
            or candidate["source"]["document_id"] != q["context"]
            or candidate["metadata"] != {"layout": layout}
            or key in ranked
        ):
            raise ValueError("Scope or identity mismatch")
        ranked.append(key)
    if len(ranked) > K or not ranked and method != "lexical":
        raise ValueError("Incomplete dense search")
    return {
        "id": q["id"],
        "layout": layout,
        "strategy": method,
        "elapsed_ms": elapsed,
        "ranked": ranked,
        "lexical_only_in_hybrid": sum(
            method == "hybrid"
            and {r["channel"] for r in hit["source_ranks"]} == {"lexical"}
            for hit in response["hits"]
        ),
    }


async def experiment(reader, table, bundle, by_id):
    arms = HELD_ARMS if bundle["partition"] == "holdout" else ARMS
    observations = []
    async with registered_mcp_session(
        reader, bundle["entries"], profiles={table: corpus.PROFILE}
    ) as session:
        for index, q in enumerate(bundle["queries"]):
            rot = index % len(arms)
            for layout, method in arms[rot:] + arms[:rot]:
                observations.append(
                    await retrieve(session, q, table, layout, method, by_id)
                )
            if (index + 1) % 100 == 0:
                print(table, "completed questions", index + 1, flush=True)
    return observations


def coverage(candidates, goal, budget=None):
    """Charge the literal payload, including any repeated region."""
    intervals = []
    used = 0
    for hit in candidates:
        cost = len(hit["text"])
        if budget is not None and used + cost > budget:
            break
        intervals.append((hit["start"], hit["end"]))
        used += cost

    def touches(span):
        return any(max(a, span[0]) < min(b, span[1]) for a, b in intervals)

    spans = sum(
        hop.covered(("view", a, b), {"view": intervals}) for a, b in goal["spans"]
    )
    contact = sum(touches(p) for p in goal["paragraphs"]) + int(
        any(touches(r) for r in goal["table"])
    )
    required = len(goal["spans"]) + len(goal["paragraphs"]) + int(bool(goal["table"]))
    if not required:
        raise ValueError("No evidence labels")
    return {
        "complete": int(spans + contact == required),
        "targets_met": spans + contact,
        "spans_met": spans,
        "coverage": (spans + contact) / required,
        "characters": used,
    }


def summarize(observations, labels, by_id, *, arms=ARMS):
    if Counter((s["id"], s["layout"], s["strategy"]) for s in observations) != Counter(
        (key, layout, method) for key in labels for layout, method in arms
    ):
        raise ValueError("Incomplete or repeated measurements")
    grouped = defaultdict(list)
    for key, c in by_id.items():
        grouped[c["source"]["document_id"], c["metadata"]["layout"]].append(key)
    rows = []
    cache = {}
    for s in observations:
        target = labels[s["id"]]
        scoped = grouped[target["context"], s["layout"]]
        if not set(s["ranked"]) <= set(scoped):
            raise ValueError("Ranked evidence outside annotated scope")
        group = (s["id"], s["layout"])
        if group not in cache:
            cache[group] = {
                k: 1 for k in scoped if coverage([by_id[k]], target)["targets_met"]
            }
        selected = [by_id[k] for k in s["ranked"]]
        raw = coverage(selected, target)
        limited = coverage(selected, target, BUDGET)
        score = rank_metrics(s["ranked"], cache[group], K)
        rows.append(
            {
                **s,
                **raw,
                **score,
                "limited": limited["complete"],
                "limited_chars": limited["characters"],
                "type": target["type"],
                "empty": int(not selected),
            }
        )
    base = {s["id"]: s for s in rows if (s["layout"], s["strategy"]) == arms[0]}
    control = {s["id"]: s for s in rows if s["layout"] == "short"}
    summary = []
    for category in ("all", "table", "text", "table-text"):
        for layout, method in arms:
            samples = [
                s
                for s in rows
                if (s["layout"], s["strategy"]) == (layout, method)
                and (s["type"] == category or category == "all")
            ]
            result = {
                "type": category,
                "layout": layout,
                "strategy": method,
                **timing([s["elapsed_ms"] for s in samples]),
                **{
                    k: sum(s[k] for s in samples)
                    for k in (
                        "empty",
                        "complete",
                        "limited",
                        "spans_met",
                        "targets_met",
                    )
                },
            }
            for k in ("complete", "limited"):
                result[k + "_gained"] = sum(s[k] > base[s["id"]][k] for s in samples)
                result[k + "_lost"] = sum(s[k] < base[s["id"]][k] for s in samples)
            for k in (
                "characters",
                "limited_chars",
                "coverage",
                "precision",
                "recall",
                "mrr",
                "ndcg",
            ):
                result[k] = round(sum(s[k] or 0 for s in samples) / len(samples), 6)
            if control:
                for k in ("complete", "limited"):
                    result[k + "_gained_vs_short"] = sum(
                        s[k] > control[s["id"]][k] for s in samples
                    )
                    result[k + "_lost_vs_short"] = sum(
                        s[k] < control[s["id"]][k] for s in samples
                    )
            summary.append(result)
    return summary


def run(folder, partition, output, insert, device):
    bundle = json.loads((folder / f"{partition}-index.json").read_text())
    table = corpus.relation(partition)
    if (
        bundle["sha256"] != RECEIPTS[partition]
        or set(bundle["entries"]) != {table}
        or bundle["partition"] != partition
        or len(bundle["queries"]) != corpus.PARTITIONS[partition][2]
    ):
        raise ValueError("Unrecognized projection")
    entries = bundle["entries"][table]
    by_id = {e["candidate"]["id"]: e["candidate"] for e in entries}
    reader = provision(DOCS, bundle["entries"], insert=insert)
    with measured(device=device) as resources:
        observations = asyncio.run(experiment(reader, table, bundle, by_id))
    (folder / f"{partition}-ranks.json").write_text(
        json.dumps(observations, allow_nan=False) + "\n"
    )
    refs = folder / f"{partition}-labels.json"
    if hop.digest(refs) != RECEIPTS[partition]["labels"]:
        raise ValueError("Altered labels")
    labels = json.loads(refs.read_text())
    report = {
        "schema_version": 1,
        "source": corpus.SOURCE,
        "partition": partition,
        "sha256": bundle["sha256"],
        "k": K,
        "pool": POOL,
        "character_budget": BUDGET,
        "contexts": len({q["context"] for q in bundle["queries"]}),
        "chunks": len(entries),
        "questions": len(labels),
        "calls": len(observations),
        "lexical_only_in_hybrid": sum(
            obs["lexical_only_in_hybrid"] for obs in observations
        ),
        "cell_spans": sum(x["cells"] for x in labels.values()),
        "paragraph_spans": sum(len(x["spans"]) - x["cells"] for x in labels.values()),
        "paragraph_contacts": sum(len(x["paragraphs"]) for x in labels.values()),
        "table_contacts": sum(bool(x["table"]) for x in labels.values()),
        "representation": bundle["representation"],
        "csv": bundle["csv"],
        "preparation": bundle["preparation"],
        "prepare_resources": bundle["resources"],
        "resources": resources,
        "summary": summarize(
            observations,
            labels,
            by_id,
            arms=HELD_ARMS if partition == "holdout" else ARMS,
        ),
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--partition", choices=corpus.PARTITIONS, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--create-new-fixture-table", action="store_true")
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    run(
        args.folder,
        args.partition,
        args.output,
        args.create_new_fixture_table,
        args.measure_device,
    )
