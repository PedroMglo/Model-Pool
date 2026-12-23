"""Cross two isolated PostgreSQL databases with one read-only stdio session."""

import argparse
import asyncio
import json
import time
from collections import Counter
from pathlib import Path

from benchmarks import complex_databases as db
from benchmarks import complex_inputs as ci
from benchmarks import complex_sources as inputs
from benchmarks import transfer_rules as rules
from benchmarks.campaign_report import timing
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multihop import verify_projection
from benchmarks.multimodal_derivatives import word_error
from benchmarks.multimodal_pilot import POLICY
from benchmarks.resource_probe import measured

K = 16
FLAT = ("lexical", "dense", "hybrid", "hybrid_reranked", "hybrid_visual")
ARMS = (*FLAT, "guided", "guided_nli")
PROFILES = {
    table: {
        "queries": [{"modality": "text", "processing": "e5_query_prefix"}],
        "indexed": [{"modality": m, "processing": "e5_passage_prefix"} for m in modes],
    }
    for table, modes in (
        (ci.DOCUMENTS, ["text", "image"]),
        (ci.RECORDS, ["structured"]),
        (ci.TIMELINE, ["audio", "video"]),
    )
}
PROFILES[ci.FRAMES] = {
    "queries": [{"modality": "text", "processing": "clip_text_tokenized"}],
    "indexed": [
        {
            "modality": "video",
            "processing": "video_probe_thumbnail_clip_center_crop_224",
        }
    ],
}


def reader_scope(tables, install):
    if set(tables) != set(PROFILES):
        raise ValueError("Incomplete fixture")
    readers = {}
    for name in (db.DOCS, db.MEDIA):
        subset = {k: rows for k, rows in tables.items() if k in db.TARGETS[name]}
        dsn = db.provision(name, subset, insert=install)
        readers.update(dict.fromkeys(subset, dsn))
    return readers


def route(q, table, method="dense", *, tag=None, filters=None, pool=16):
    query = q["visual_prompt"] if table == ci.FRAMES else q["query"]
    search = {
        "query": query,
        "strategy": method,
        "pool_size": pool,
        "filters": filters or {},
    }
    if method != "lexical":
        search["vector"] = q["visual" if table == ci.FRAMES else "query_vector"]
    return {"id": tag or table, "provider_id": table, "search": search}


def supplied(candidates):
    return [
        {
            "id": "client",
            "channel": "provided",
            "hits": [{"candidate": c} for c in candidates],
        }
    ]


class Trial:
    def __init__(self, session, tables):
        self.session = session
        self.originals = {
            item["candidate"]["id"]: item["candidate"]
            for rows in tables.values()
            for item in rows
        }
        self.calls = 0

    async def call(self, request):
        self.calls += 1
        response = await self.session.call_tool("knowledge_v1", {"request": request})
        out = response.structuredContent
        if (
            response.isError
            or not out
            or out["status"] not in ("ok", "insufficient_evidence")
        ):
            raise ValueError("Expected complete processing for each trial arm")
        for hit in out["hits"]:
            candidate = hit["candidate"]
            evidence = self.originals[candidate["id"]]
            channels = {r["channel"] for r in hit["source_ranks"]}
            dense = (
                "dense" in channels
                or "provided" in channels
                and "representation" in candidate
            )
            verify_projection(candidate, evidence, dense=dense)
        return out

    async def search(self, q, requests, *, rerank=False):
        request = {
            "query": q["query"],
            "language": q["language"],
            "policy": POLICY.model_dump(),
            "limit": K,
            "rerank": rerank,
            "fusion": "independent_rankings",
        }
        if len(requests) == 1:
            one = requests[0]
            request.update(
                provider_id=one["provider_id"],
                search=one["search"],
                query=one["search"]["query"],
                limit=min(K, one["search"]["pool_size"]),
            )
        else:
            request["searches"] = requests
        result = await self.call(request)
        if rerank and result["hits"] and result["stages"]["rerank"]["status"] != "ok":
            raise ValueError("Missing requested cross-encoder")
        return [r["candidate"] for r in result["hits"]]

    async def flat(self, q, arm):
        method = arm.split("_")[0]
        requests = [route(q, table, method) for table in ci.TABLES]
        if arm == "hybrid_visual":
            requests.append(route(q, ci.FRAMES))
        return await self.search(q, requests, rerank=arm == "hybrid_reranked")

    async def follow(self, q, ticket):
        entries = await self.search(
            q,
            [
                route(
                    q,
                    ci.RECORDS,
                    pool=4,
                    filters={"metadata": {"kind": "manifest", "ticket": ticket}},
                )
            ],
        )
        row = rules.manifest(entries, ticket)
        if not row:
            return entries, [
                {
                    "id": "manifest",
                    "filters": {"metadata": {"kind": "manifest", "ticket": ticket}},
                }
            ]
        scopes = rules.scopes(row)
        requirements = [
            {"id": kind, "filters": {"metadata": {"kind": kind, **fields}}}
            for kind, fields in scopes.items()
        ]
        for group in (requirements[1:5], requirements[5:]):
            requests = [
                route(
                    q,
                    next(k for k, v in ci.TABLES.items() if r["id"] in v),
                    tag=r["id"],
                    filters=r["filters"],
                    pool=4,
                )
                for r in group
            ]
            entries.extend(await self.search(q, requests))
        return entries, requirements

    async def guided(self, q):
        rows = {}
        checks = []
        for ticket in rules.identifiers(q["query"]):
            entries, requirements = await self.follow(q, ticket)
            out = await self.call(
                {
                    "rankings": supplied(entries),
                    "limit": K,
                    "requirements": requirements,
                }
            )
            returned = [h["candidate"] for h in out["hits"]]
            if returned != entries:
                raise ValueError("Consumer/provider mismatch")
            coverage = out["coverage"]["requirements"]
            if out["abstained"] != any(not r["met"] for r in coverage):
                raise ValueError("A required source was ignored")
            checks.append({"met": not out["abstained"], "requirements": len(coverage)})
            rows.update({c["id"]: c for c in returned})
        if len(rows) > K:
            raise ValueError("Evidence budget exceeded")
        return list(rows.values()), checks

    async def review(self, q, items):
        claims = []
        for ticket in rules.identifiers(q["query"]):
            row = rules.manifest(items, ticket)
            if not row:
                continue
            groups = rules.relevant(items, row)
            if len(groups["sign"]) != 1 or len(groups["radio"]) != 1:
                continue
            sign = groups["sign"][0]
            radio = groups["radio"][0]
            city, gate = ci.route(sign["text"], "sign")
            # No gold labels. Verify the sign-derived claim against the audio *text*.
            if city and gate:
                claim = f"For {city.title()}, use the {gate} gate."
                claims.append(
                    {"id": ticket, "text": claim, "citations": [citation(radio)]}
                )
        if not claims:
            return []
        out = await self.call(
            {
                "rankings": supplied(items),
                "limit": K,
                "claims": claims,
                "language": "en",
                "policy": POLICY.model_dump(),
            }
        )
        if any(
            len(j["checks"]) != 1
            or j["checks"][0]["basis"] != "transcript"
            or j["citations"][0]["status"] != "matched"
            for j in out["claims"]
        ):
            raise ValueError("NLI scope violation")
        return [
            {"ticket": j["claim"]["id"], "status": j["status"]} for j in out["claims"]
        ]

    async def controls(self, q, items):
        radio = next(c for c in items if c["metadata"]["kind"] == "radio")
        for field, value in (
            ("revision", "other-revision"),
            ("quote", "Not an exact quote"),
        ):
            out = await self.call(
                {
                    "rankings": supplied(items),
                    "limit": K,
                    "claims": [
                        {
                            "id": "test",
                            "text": "A gate is assigned.",
                            "citations": [{**citation(radio), field: value}],
                        }
                    ],
                }
            )
            if (
                not out["abstained"]
                or out["claims"][0]["checks"]
                or out["claims"][0]["citations"][0]["status"] != field + "_mismatch"
            ):
                raise ValueError("Bad citation passed")
        reduced = [c for c in items if c["metadata"]["kind"] != "rate"]
        out = await self.call(
            {
                "rankings": supplied(reduced),
                "limit": K,
                "requirements": [
                    {"id": "price", "filters": {"metadata": {"kind": "rate"}}}
                ],
            }
        )
        if not out["abstained"] or out["coverage"]["requirements"][0]["met"]:
            raise ValueError("Missing sheet passed")
        vector = q["query_vector"]
        rep = vector["representation"]
        for patch in (
            {"processing": "clip_text_tokenized"},
            {"modality": "video"},
            {"representation": {**rep, "revision": "other-revision"}},
            {
                "representation": {**rep, "dimension": rep["dimension"] - 1},
                "values": vector["values"][:-1],
            },
            {"representation": {**rep, "representation_id": "unknown-space"}},
        ):
            req = {
                "query": q["query"],
                "provider_id": ci.RECORDS,
                "search": {
                    "query": q["query"],
                    "vector": {**vector, **patch},
                    "strategy": "dense",
                },
            }
            reply = await self.session.call_tool("knowledge_v1", {"request": req})
            result = reply.structuredContent
            if (
                reply.isError
                or not result
                or result["status"] != "error"
                or result["errors"][0]["code"] != "representation_mismatch"
                or result.get("hits")
            ):
                raise ValueError("Unexpected handling of incompatible space")
        return {
            "rejected_citations": 2,
            "withheld_without_rate": 1,
            "incompatible_spaces": 5,
        }


def citation(c):
    return {
        "candidate_id": c["id"],
        "revision": c["source"]["revision"],
        "quote": c["text"],
        "start": 0,
    }


def elapsed(start):
    return round((time.perf_counter() - start) * 1000, 3)


async def evaluate(bundle, readers):
    data = bundle["entries"]
    async with registered_mcp_session(readers, data, profiles=PROFILES) as session:
        trial = Trial(session, data)
        checks = await trial.controls(
            bundle["questions"][0], (await trial.guided(bundle["questions"][0]))[0]
        )
        events = []
        for q in bundle["questions"]:
            for arm in (*FLAT, "guided"):
                calls = trial.calls
                start = time.perf_counter()
                coverage = []
                if arm in FLAT:
                    items = await trial.flat(q, arm)
                else:
                    items, coverage = await trial.guided(q)
                row = {
                    "id": q["id"],
                    "arm": arm,
                    "elapsed_ms": elapsed(start),
                    "calls": trial.calls - calls,
                    "coverage": coverage,
                    "ranked": [c["id"] for c in items],
                }
                events.append(row)
                if arm == "guided":
                    decisions = await trial.review(q, items)
                    events.append(
                        {
                            **row,
                            "arm": "guided_nli",
                            "elapsed_ms": elapsed(start),
                            "calls": trial.calls - calls,
                            "reviews": decisions,
                        }
                    )
            if q["id"] % 10 == 0:
                print("Complete question sets", q["id"], flush=True)
        return events, checks


def extraction_metrics(entries):
    observed = Counter()
    for c in entries:
        src = c["source"]
        text = c.get("text") or ""
        name = src["source_id"]
        kind = c["metadata"].get("kind")
        if kind == "radio":
            index = int(name.split("-")[1].split(".")[0]) - 1
            gold = inputs.ANNOUNCEMENTS[index]
        elif kind == "sign":
            index = int(src["timestamp_start"] // inputs.SIGN_SECONDS)
            city, gate = inputs.SIGNS[index]
            gold = f"{city} Gate {gate}"
        elif kind == "surcharge":
            gold = " ".join(inputs.SURCHARGE)
        elif kind == "credit":
            gold = " ".join(inputs.CREDITS)
        else:
            continue
        result = word_error(gold, text)
        observed[kind + "_reference_words"] += result["reference_words"]
        observed[kind + "_word_edits"] += result["word_edits"]
        observed[kind + "_exact"] += int(result["word_edits"] == 0)
        observed[kind + "_units"] += 1
    return dict(observed)


def summarize(bundle, events):
    originals = {
        item["candidate"]["id"]: item["candidate"]
        for rows in bundle["entries"].values()
        for item in rows
    }
    by_id = {q["id"]: q for q in bundle["questions"]}
    if len(by_id) != 52 or Counter((ev["id"], ev["arm"]) for ev in events) != Counter(
        (id_, arm) for id_ in by_id for arm in ARMS
    ):
        raise ValueError("Incomplete paired evaluation")
    labels = rules.gold()
    scores = []
    outcomes = Counter()
    for ev in events:
        q = by_id[ev["id"]]
        entries = [originals[key] for key in ev["ranked"]]
        metrics = rules.score(labels, q, entries, K)
        tickets = rules.identifiers(q["query"])
        if ev["arm"] == "guided_nli":
            by_ticket = {r["ticket"]: r["status"] for r in ev["reviews"]}
            for ticket in tickets:
                item = labels[ticket]
                if not item["radio"]:
                    continue
                truth = "matched" if item["gate"] else "conflict"
                outcomes[truth + "_" + by_ticket.get(ticket, "not_reviewed")] += 1
            # The diagnostic gate can veto a release. It cannot provide missing facts.
            if metrics["answered"] and any(
                by_ticket.get(t) != "documentary_support" for t in tickets
            ):
                metrics.update(
                    answered=0,
                    correct_release=0,
                    unsafe_release=0,
                    exact=0,
                    predicted="withheld_by_nli",
                )
        scores.append(
            {**ev, **metrics, "language": q["language"], "pair": len(tickets) == 2}
        )
    result = []
    for group in ("all", "pt", "en", "pair"):
        for arm in ARMS:
            samples = [
                r
                for r in scores
                if r["arm"] == arm
                and (
                    group == "all"
                    or r["language"] == group
                    or group == "pair"
                    and r["pair"]
                )
            ]
            ranked = [r for r in samples if r["evaluated"]]
            result.append(
                {
                    "arm": arm,
                    "group": group,
                    **timing([s["elapsed_ms"] for s in samples]),
                    "ranked_questions": len(ranked),
                    **{
                        k: round(sum(s[k] for s in ranked) / len(ranked), 6)
                        for k in ("recall", "precision", "ndcg", "mrr")
                    },
                    **{
                        k: sum(s[k] for s in samples)
                        for k in (
                            "calls",
                            "answerable",
                            "answered",
                            "correct_release",
                            "unsafe_release",
                            "complete",
                            "exact",
                            "prices_known",
                            "prices_exact",
                            "gates_known",
                            "gates_exact",
                        )
                    },
                    "source_checks": sum(len(r["coverage"]) for r in samples),
                    "missing_coverage": sum(
                        not c["met"] for r in samples for c in r["coverage"]
                    ),
                    "decisions": dict(
                        Counter(s["target"] + "_to_" + s["predicted"] for s in samples)
                    ),
                }
            )
    return {
        "summary": result,
        "nli_by_mention": dict(outcomes),
        "extraction_quality": extraction_metrics(originals.values()),
    }


def run(folder, output, device=False, insert=False):
    bundle = json.loads((folder / "transfer-index.json").read_text())
    for item, q in zip(bundle["questions"], ci.questions(), strict=True):
        if not isinstance(item.get("query_vector"), dict) or any(
            item.get(k) != v for k, v in q.items()
        ):
            raise ValueError("Unexpected question")
    readers = reader_scope(bundle["entries"], insert)
    with measured(device=device) as resources:
        events, controls = asyncio.run(evaluate(bundle, readers))
    (folder / "transfer-ranks.json").write_text(
        json.dumps(events, allow_nan=False) + "\n"
    )
    report = {
        "schema_version": 1,
        "k": K,
        "questions": len(bundle["questions"]),
        "fixture": "transfer-v1",
        "gold_sha256": inputs.digest(rules.GOLD),
        "extraction": bundle["extraction"],
        "profiles": PROFILES,
        "representations": {
            key: rows[0]["candidate"]["representation"]
            for key, rows in bundle["entries"].items()
        },
        "prepare_resources": bundle["resources"],
        "resources": resources,
        "negative_controls": controls,
        **summarize(bundle, events),
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    parser.add_argument("--create-new-fixture-tables", action="store_true")
    args = parser.parse_args()
    run(args.folder, args.output, args.measure_device, args.create_new_fixture_tables)
