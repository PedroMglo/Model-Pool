"""Independent, parallel PT/EN passage search with separate 384-dimensional spaces."""

import argparse
import asyncio
import json
import time
from collections import Counter
from pathlib import Path

from benchmarks import complex_databases as db
from benchmarks import parallel_entities as entities
from benchmarks import parallel_routes as routes
from benchmarks.campaign_report import timing
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.parallel_qa import checked_call
from benchmarks.ranking_metrics import rank_metrics
from benchmarks.resource_probe import measured
from model_pool_mcp.search import fuse_rankings
from model_pool_mcp.source_ranking import normalized

ARMS = ("lexical", "prefix", "symmetric", "dual")
K = 4
POOL = 16


def named_vote(order, query, index):
    """The names, unlike passage IDs, must match by surface form and type."""
    votes = {k: len(query & index[k]) for k in order}
    voted = sorted((k for k in order if votes[k]), key=lambda k: -votes[k])
    if not voted:
        return order, False
    return fuse({"dense": order, "mentions": voted}), True


def fuse(rankings):
    return [h["id"] for h in fuse_rankings(rankings, limit=POOL)]


def mentions(text, spans):
    values = set()
    for a, b, tag in spans:
        if not 0 <= a < b <= len(text) or tag not in entities.LABELS["en"].values():
            raise ValueError("Malformed prediction")
        values.add((tag, " ".join(normalized(text[a:b]).split())))
    return values


def load(folder):
    corpora = entities.documents(folder)
    cache = json.loads((folder / "mentions.json").read_text())
    if cache["sources"] != {lang: entities.release(lang) for lang in corpora}:
        raise ValueError("Wrong detector source")
    inventory = {c["id"]: c for c in routes.source_items(corpora)}
    names = {}
    expected = {}
    for lang, other in (("pt", "en"), ("en", "pt")):
        for i, data in corpora[lang].items():
            key = routes.identity(lang, data["text"])
            names[key] = mentions(data["text"], cache["predictions"][lang][i])
            expected[key] = routes.identity(other, corpora[other][i]["text"])
    tables, queries, preparation = {}, {}, {}
    for route, table in routes.TABLES.items():
        bundle = json.loads((folder / f"{route}.json").read_text())
        preparation[route] = {
            "resources": bundle["resources"],
            "costs": bundle["preparation"],
            "space": bundle["representation"],
        }
        rep = bundle["representation"]
        if (
            bundle["route"] != route
            or bundle["queries"].keys() != inventory.keys()
            or rep["dimension"] != 384
            or rep["revision"] != routes.MODELS[route][1]
            or len(bundle["entries"]) != len(inventory)
        ):
            raise ValueError("Unexpected projection")
        for item in bundle["entries"]:
            c = item["candidate"]
            ref = inventory[c["id"]]
            if any(c[k] != v for k, v in ref.items()) or c["representation"] != rep:
                raise ValueError("Stored text or representation drift")
        tables[table] = bundle["entries"]
        queries[route] = bundle["queries"]
    return tables, queries, names, expected, inventory, preparation


def request(kind, key, inventory, queries):
    c = inventory[key]
    other = "pt" if c["metadata"]["language"] == "en" else "en"
    base = {"pool_size": POOL, "filters": {"metadata": {"language": other}}}
    if kind == "lexical":
        return {
            "query": c["text"],
            "limit": POOL,
            "provider_id": routes.TABLES["prefix"],
            "search": {**base, "query": c["text"], "strategy": "lexical"},
        }

    def route(name):
        return {
            "provider_id": routes.TABLES[name],
            "search": {**base, "strategy": "dense", "vector": queries[name][key]},
        }

    if kind == "dual":
        return {
            "limit": POOL,
            "fusion": "independent_rankings",
            "searches": [{"id": n, **route(n)} for n in routes.TABLES],
        }
    return {"limit": POOL, **route(kind)}


async def control(session, key, inventory, queries):
    invalid = []
    for arm, other in (("prefix", "symmetric"), ("symmetric", "prefix")):
        req = request(arm, key, inventory, queries)
        req["search"]["vector"] = queries[other][key]
        invalid.append(req)
    invalid.append({**request("dual", key, inventory, queries), "fusion": "same_space"})
    for wrong in invalid:
        reply = await session.call_tool("knowledge_v1", {"request": wrong})
        data = reply.structuredContent
        if (
            reply.isError
            or not data
            or data["status"] != "error"
            or data["errors"][0]["code"] != "representation_mismatch"
            or data.get("hits")
        ):
            raise ValueError("Implicit mixing between equal-dimensional text spaces")
    return len(invalid)


async def retrieve(session, arm, key, inventory, queries):
    req = request(arm, key, inventory, queries)
    started = time.perf_counter()
    if arm == "lexical":
        reply = await session.call_tool("knowledge_v1", {"request": req})
        out = reply.structuredContent
        if (
            reply.isError
            or not out
            or out["status"] not in ("ok", "insufficient_evidence")
        ):
            raise ValueError("Unexpected lexical failure")
    else:
        out = await checked_call(session, "knowledge_v1", req)
    cost = (time.perf_counter() - started) * 1000
    if (arm == "dual" and out["method"] != "rrf") or (
        arm != "lexical" and len(out["hits"]) != POOL
    ):
        raise ValueError("Wrong pool or fusion")
    order = []
    for hit in out["hits"]:
        c = hit["candidate"]
        other = inventory[c["id"]]
        if (
            any(c[k] != v for k, v in other.items())
            or c["metadata"]["language"] == inventory[key]["metadata"]["language"]
        ):
            raise ValueError("Source or language filter violated")
        if (
            arm in routes.TABLES
            and c["representation"] != queries[arm][key]["representation"]
        ):
            raise ValueError("Different query and passage identities")
        if arm == "dual":
            for r in hit["source_ranks"]:
                name = r["ranking"].split(":")[0]
                if r["representation"] != queries[name][key]["representation"]:
                    raise ValueError("Lost space provenance after RRF")
        order.append(c["id"])
    if len(set(order)) != len(order):
        raise ValueError("Duplicate retrieval")
    return order, cost


async def evaluate(reader, tables, queries, names, expected, inventory):
    rows = []
    async with registered_mcp_session(
        reader, tables, profiles=routes.PROFILES
    ) as session:
        rejected = await control(session, next(iter(inventory)), inventory, queries)
        for i, key in enumerate(inventory):
            ranks, costs = {}, {}
            language = inventory[key]["metadata"]["language"]
            start = i % len(ARMS)
            for method in ARMS[start:] + ARMS[:start]:
                ranks[method], costs[method] = await retrieve(
                    session, method, key, inventory, queries
                )
            if ranks["dual"] != fuse(
                {f"{name}:dense": ranks[name] for name in routes.TABLES}
            ):
                raise ValueError(
                    "Dual ranking did not match the independently returned spaces"
                )
            started = time.perf_counter()
            ranks["entity_vote"], voted = named_vote(ranks["prefix"], names[key], names)
            costs["entity_vote"] = (
                costs["prefix"] + (time.perf_counter() - started) * 1000
            )
            first = bool(expected[key] == ranks["prefix"][0])
            for method, order in ranks.items():
                hit = bool(order and order[0] == expected[key])
                rows.append(
                    {
                        "direction": language,
                        "method": method,
                        "elapsed_ms": costs[method],
                        "hit_one": hit,
                        "gained": int(hit and not first),
                        "lost": int(first and not hit),
                        "votes": int(method == "entity_vote" and voted),
                        "empty": int(not order),
                        **rank_metrics(order, {expected[key]: 1}, K),
                    }
                )
            if (i + 1) % 100 == 0:
                print("Parallel searches", i + 1, flush=True)
    return rows, rejected


def summary(rows):
    if Counter((s["direction"], s["method"]) for s in rows) != {
        (lang, method): 1000
        for lang in entities.RELEASES
        for method in (*ARMS, "entity_vote")
    }:
        raise ValueError("Incomplete paired evaluation")
    results = []
    for lang in entities.RELEASES:
        for method in (*ARMS, "entity_vote"):
            selected = [
                r for r in rows if r["direction"] == lang and r["method"] == method
            ]
            results.append(
                {
                    "from_language": lang,
                    "method": method,
                    **timing([s["elapsed_ms"] for s in selected]),
                    **{
                        k: sum(s[k] for s in selected)
                        for k in ("hit_one", "gained", "lost", "votes", "empty")
                    },
                    **{
                        k: round(sum(s[k] for s in selected) / len(selected), 6)
                        for k in ("precision", "recall", "mrr", "ndcg")
                    },
                }
            )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--create-new-fixture-tables", action="store_true")
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    tables, queries, names, expected, inventory, preparation = load(args.folder)
    reader = db.provision(db.DOCS, tables, insert=args.create_new_fixture_tables)
    with measured(device=args.measure_device) as resources:
        rows, controls = asyncio.run(
            evaluate(reader, tables, queries, names, expected, inventory)
        )
    report = {
        "schema_version": 1,
        "k": K,
        "pool": POOL,
        "calls": len(inventory) * len(ARMS),
        "projected_rows": sum(len(r) for r in tables.values()),
        "rejected_mismatches": controls,
        "projection": preparation,
        "resources": resources,
        "summary": summary(rows),
        "cost_scope": "Search only. The entity arm adds an in-process vote over cached mentions. Charge the entity extraction study separately.",
    }
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
