"""Public SciFact evidence retrieval, with independent scoring of citation controls."""

import argparse
import asyncio
import hashlib
import json
import statistics
import tarfile
import time
from collections import Counter
from pathlib import Path

from benchmarks.crossmodal_images import record, summarize
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_pilot import POLICY
from benchmarks.parallel_qa import batch_queries, checked_call, groups
from benchmarks.resource_probe import measured

TABLE = "scifact_public_sentences_v1"
SPEC = json.loads(Path(__file__).with_name("scifact-files.json").read_text())
ARCHIVE = SPEC["archives"]["data.tar.gz"]
K = 4
POOL = 16
VERDICTS = {
    "SUPPORT": "documentary_support",
    "CONTRADICT": "contradictory_evidence",
    "NOINFO": "insufficient_evidence",
}


def select(path):
    if (
        path.stat().st_size != ARCHIVE["bytes"]
        or hashlib.sha256(path.read_bytes()).hexdigest() != ARCHIVE["sha256"]
    ):
        raise ValueError("Unrecognised SciFact release")
    with tarfile.open(path) as archive:

        def records(name):
            body = archive.extractfile(name).read()
            if hashlib.sha256(body).hexdigest() != ARCHIVE["members"][name]:
                raise ValueError("Unexpected SciFact member")
            return list(map(json.loads, body.splitlines()))

        corpus = {str(r["doc_id"]): r["abstract"] for r in records("data/corpus.jsonl")}
        claims = records("data/claims_dev.jsonl")
    cases = []
    sources = set()
    for claim in claims:
        evidence = claim["evidence"]
        if len(evidence) != 1:
            continue
        key, items = next(iter(evidence.items()))
        if len(items) != 1 or len(items[0]["sentences"]) != 1:
            continue
        pos = items[0]["sentences"][0]
        sources.add(key)
        cases.append(
            {
                "id": str(claim["id"]),
                "query": claim["claim"],
                "alternative": "",
                "reference": f"scifact-{key}-{pos}",
                "label": items[0]["label"],
            }
        )
    # These are controls without a labelled rationale, not known false statements.
    controls = sorted(
        (c for c in claims if not c["evidence"]),
        key=lambda c: hashlib.sha256(str(c["id"]).encode()).hexdigest(),
    )[:32]
    for row in controls:
        sources.update(map(str, row["cited_doc_ids"]))
        cases.append(
            {
                "id": str(row["id"]),
                "query": row["claim"],
                "alternative": "",
                "reference": None,
                "label": "NOINFO",
            }
        )
    if Counter(q["label"] for q in cases) != {
        "SUPPORT": 67,
        "CONTRADICT": 29,
        "NOINFO": 32,
    }:
        raise ValueError("Unexpected set of claims")
    sentences = []
    for key in sorted(sources):
        for index, text in enumerate(corpus[key]):
            if not text.strip() or len(text) > 1200:
                raise ValueError("Sentence exceeds the single-evidence budget")
            sentences.append(
                {
                    "id": f"scifact-{key}-{index}",
                    "source": {
                        "source_id": f"scifact:{key}",
                        "document_id": key,
                        "modality": "text",
                        "revision": ARCHIVE["sha256"],
                        "segment_id": f"sentence-{index}",
                        "locator": f"abstract[{index}]",
                        "provenance": {"dataset": "SciFact, Wadden et al. (2020)"},
                    },
                    "derivation": "native_text",
                    "text": text,
                }
            )
    return sentences, cases


async def prepare(path):
    sentences, cases = select(path)
    entries = []
    costs = []
    async with registered_mcp_session() as session:
        for batch in groups(sentences, 64):
            out = await checked_call(
                session,
                "embed_chunks_v1",
                {"chunks": batch, "language": "en", "policy": POLICY.model_dump()},
            )
            entries.extend(out["items"])
            costs.append(out["execution"])
        costs.extend(await batch_queries(session, cases))
    return {
        "entries": {TABLE: entries},
        "questions": cases,
        "costs": costs,
        "sha256": ARCHIVE["sha256"],
    }


def review_claims(case, texts):
    claim = {"id": "unrestricted", "text": case["query"]}
    if case["reference"] is None:
        return [claim]
    # The oracle is evaluated in parallel for diagnosis, never given to retrieval.
    reference = case["reference"]
    citation = {
        "candidate_id": reference,
        "quote": texts[reference],
        "start": 0,
        "revision": ARCHIVE["sha256"],
    }
    return [
        claim,
        {**claim, "id": "gold_citation", "citations": [citation]},
        {
            **claim,
            "id": "wrong_quote",
            "citations": [{**citation, "quote": "[incorrect quotation]"}],
        },
        {
            **claim,
            "id": "wrong_revision",
            "citations": [{**citation, "revision": "unrelated"}],
        },
    ]


def score_checks(case, out):
    base, *controls = out["claims"]
    key = case["reference"]
    judgment = {
        "case": case["id"],
        "expected": case["label"],
        "predicted": base["status"],
        "support": len(base["support"]),
        "contradiction": len(base["contradiction"]),
        "has_gold_support": case["label"] == "SUPPORT" and key in base["support"],
        "has_gold_contradiction": case["label"] == "CONTRADICT"
        and key in base["contradiction"],
        "candidates": len(base["checks"]),
    }
    if key is not None:
        oracle, wrong, stale = controls
        present = any(hit["candidate"]["id"] == key for hit in out["hits"])
        if any(
            c["checks"] or c["status"] != "insufficient_evidence"
            for c in (wrong, stale)
        ):
            raise ValueError("Mismatched citation used as an NLI premise")
        observed = tuple(c["citations"][0]["status"] for c in controls)
        expected = (
            ("matched", "quote_mismatch", "revision_mismatch")
            if present
            else ("outside_shortlist",) * 3
        )
        if observed != expected or len(oracle["checks"]) != int(present):
            raise ValueError("Unexpected citation scope")
        judgment.update(
            gold_in_shortlist=present, oracle=oracle["status"], rejected_controls=2
        )
    return judgment


async def evaluate(session, bundle, *, sample=None, review_log=None):
    rows, claims = [], []
    texts = {
        r["candidate"]["id"]: r["candidate"]["text"] for r in bundle["entries"][TABLE]
    }
    cases = bundle["questions"]
    if sample:
        cases = [next(q for q in cases if q["label"] == label) for label in VERDICTS]
    for case in cases:
        for arm in ("lexical", "dense", "hybrid", "hybrid_rerank_nli"):
            review = arm == "hybrid_rerank_nli"
            search = {
                "strategy": "hybrid" if review else arm,
                "pool_size": POOL,
                "query": case["query"],
            }
            if arm != "lexical":
                search["vector"] = case["query_vector"]
            request = {
                "query": case["query"],
                "provider_id": TABLE,
                "search": search,
                "limit": K,
                "language": "en",
                "policy": POLICY.model_dump(),
                "rerank": review,
                "claims": review_claims(case, texts) if review else [],
            }
            start = time.perf_counter()
            reply = await session.call_tool("knowledge_v1", {"request": request})
            elapsed = (time.perf_counter() - start) * 1000
            out = reply.structuredContent
            if (
                reply.isError
                or not out
                or out.get("status") not in {"ok", "insufficient_evidence"}
            ):
                codes = {
                    stage: r.get("code")
                    for stage, r in (out or {}).get("stages", {}).items()
                }
                raise RuntimeError(
                    f"SciFact stage unavailable for {case['id']}, {arm}, {codes}"
                )
            if case["reference"]:
                row = record(
                    arm, "en", case["id"], [case["reference"]], K, out["hits"], elapsed
                )
                rows.append(row)
            if review:
                if any(
                    out["stages"][stage]["status"] != "ok"
                    for stage in ("rerank", "nli")
                ):
                    raise RuntimeError("Missing review")
                if review_log is not None:
                    hits = [h["candidate"]["id"] for h in out["hits"]]
                    checks = out["claims"][0]["checks"]
                    if hits != [row["candidate_id"] for row in checks]:
                        raise ValueError("Missing check or rank in diagnostic scope")
                    review_log.append(
                        {
                            "case": case["id"],
                            "checks": checks,
                            "prediction": out["claims"][0]["status"],
                            "ranks": [h["source_ranks"] for h in out["hits"]],
                        }
                    )
                claims.append(
                    {
                        **score_checks(case, out),
                        "elapsed_ms": round(elapsed, 2),
                        **{
                            stage + "_ms": out["stages"][stage]["elapsed_ms"]
                            for stage in ("rerank", "nli")
                        },
                    }
                )
    return rows, claims


def decisions(rows, field):
    result = {}
    for label, verdict in VERDICTS.items():
        guesses = sum(row[field] == verdict for row in rows)
        expected = sum(row["expected"] == label for row in rows)
        correct = sum(
            row[field] == verdict and row["expected"] == label for row in rows
        )
        result[label] = {
            "matched": correct,
            "called": guesses,
            "expected": expected,
            "precision": correct / guesses if guesses else None,
            "recall": correct / expected if expected else None,
        }
    return result


def report(bundle, rows, claims):
    annotated = [row for row in claims if row["expected"] != "NOINFO"]
    seen = [row for row in annotated if row["gold_in_shortlist"]]
    return {
        "source": SPEC["attribution"],
        "terms": SPEC["terms"],
        "sha256": ARCHIVE["sha256"],
        "entries": len(bundle["entries"][TABLE]),
        "k": K,
        "pool": POOL,
        "questions": len(claims),
        "summary": summarize(rows),
        "decisions": decisions(claims, "predicted"),
        "conflicting": sum(
            row["predicted"] == "conflicting_evidence" for row in claims
        ),
        "oracle_given_gold_retrieved": decisions(seen, "oracle"),
        "gold_in_shortlist": len(seen),
        "eligible": len(annotated),
        "rejected_negative_controls": sum(r["rejected_controls"] for r in annotated),
        "citations": {
            label: {
                "matching_labelled_reference": sum(
                    r[f"has_gold_{label}"] for r in claims
                ),
                "total": sum(r[label] for r in claims),
            }
            for label in ("support", "contradiction")
        },
        "p50_ms": {
            key: statistics.median(c[key] for c in claims)
            for key in ("rerank_ms", "nli_ms", "elapsed_ms")
        },
        "prepare": bundle.get("resources"),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--bundle", required=True, type=Path)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        bundle = asyncio.run(prepare(args.archive))
    args.bundle.write_text(
        json.dumps({**bundle, "resources": resources}, allow_nan=False)
    )


if __name__ == "__main__":
    main()
