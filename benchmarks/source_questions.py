"""One-call PT/EN source questions. Controlled references, no returned text in reports."""

import argparse
import asyncio
import json
import time
from collections import Counter
from contextlib import ExitStack
from pathlib import Path

from benchmarks import complex_sources as inputs
from benchmarks import timeline_qualification as timeline
from benchmarks.campaign_report import timing
from benchmarks.complex_inputs import granted
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_pilot import POLICY
from benchmarks.resource_probe import measured
from model_pool_mcp.source_ranking import normalized

K = 5
ARMS = ("lexical", "hybrid")


def cases(folder, assets):
    inventory = json.loads((folder / "inventory.json").read_text())
    if inventory != {k: inputs.digest(folder / k) for k in inputs.FILES}:
        raise ValueError("Invalid generated source revision")
    for language in ("pt", "en"):
        for month, ticket, record, kind, row, zone in (
            (1, 6101, 1, "Stone", 2, "North"),
            (2, 6105, 29, "Silk", 3, "West"),
            (3, 6106, 36, "Glass", 4, "South"),
        ):
            period = f"2026-{month:02}"
            question = (
                f"Para EX-{ticket}, onde constam o envio, a tarifa de {kind} e o manuseamento em {period}, e o suplemento da zona {zone}?"
                if language == "pt"
                else f"For EX-{ticket}, find the shipment, {kind} rate and handling in {period}, and the {zone} surcharge."
            )
            yield (
                "records",
                language,
                question,
                [folder / k for k in inputs.FILES[:4]],
                [
                    (1, "structured_record", f"EX-{ticket}", f"record={record}&", None),
                    (2, "structured_record", kind, f"sheet={month}&row={row}", None),
                    (3, "native_text", period, f"page={month}", None),
                    (4, "ocr", zone, "page=1", None),
                ],
            )
        yield (
            "absent",
            language,
            (
                "Qual é a zona do envio EX-6120?"
                if language == "pt"
                else "Which zone is assigned to shipment EX-6120?"
            ),
            [folder / "manifest.csv"],
            [],
        )
    for i, city in enumerate(
        ("London", "Paris", "Tokyo", "Boston", "Madrid", "Lisbon")
    ):
        language = "pt" if i % 2 else "en"
        yield (
            "announce" if i < 5 else "absent",
            language,
            (
                f"Em que instante aparece a porta de {city} e o que indica a voz sobre essa porta?"
                if language == "pt"
                else f"When does the gate for {city} appear and what does the voice say about the gate?"
            ),
            [folder / "arrivals.mp4", folder / f"radio-{i % 5 + 1}.wav"],
            [
                (1, "ocr", city, None, [i * 4, i * 4 + 4]),
                (2, "transcript", city, None, [0, 5]),
            ]
            if i < 5
            else [],
        )
    for key, index in (("brazil-campaign", 2), ("brazil-news", 1), ("award-pt", 2)):
        path, _ = timeline.source(assets, key)
        first, last, phrase = timeline.references(key)[0][index]
        pt, en = timeline.PROMPTS[key][index]
        for language, prompt in (
            ("pt", f"Quando se vê {pt} no ecrã?"),
            ("en", f"When is {en} shown on screen?"),
        ):
            yield (
                "public",
                language,
                prompt,
                [path],
                [(1, "ocr", phrase, None, [first, last])],
            )


def satisfies(candidate, goal):
    number, derivation, phrase, locator, interval = goal
    s = candidate["source"]
    if s["source_id"] != f"source-{number}" or candidate["derivation"] != derivation:
        return False
    if locator and (
        not s.get("locator", "").startswith(locator)
        or (not locator.endswith("&") and s["locator"] != locator)
    ):
        return False
    if interval and not interval[0] <= s["timestamp_start"] < interval[1]:
        return False
    return normalized(phrase) in normalized(candidate["text"])


def score(out, goals):
    # Credit each named source target at most once.
    matched = set()
    first = 0
    ndcg = 0.0
    import math

    for rank, hit in enumerate(out["hits"][:K], 1):
        for i, goal in enumerate(goals):
            if i not in matched and satisfies(hit["candidate"], goal):
                matched.add(i)
                first = first or rank
                ndcg += 1 / math.log2(1 + rank)
                break
    expected = sum(1 / math.log2(2 + i) for i in range(len(goals)))
    return {
        "targets": len(goals),
        "covered": len(matched),
        "complete": int(bool(goals) and len(matched) == len(goals)),
        "precision": len(matched) / K if goals else None,
        "recall": len(matched) / len(goals) if goals else None,
        "mrr": 1 / first if first else 0,
        "ndcg": ndcg / expected if expected else None,
        "per_position": [int(i in matched) for i in range(len(goals))],
        "abstained": int(out["abstained"]),
        "partial": int(out["status"] == "partial"),
        "visual_leads": len(out["visual_hits"]),
    }


async def ask(session, case, method, *, selection="shared", requirements=None):
    name, lang, question, files, goals = case
    revisions = {f"source-{i}": inputs.digest(path) for i, path in enumerate(files, 1)}
    with ExitStack() as stack:
        sources = [{"file_ref": stack.enter_context(granted(path))} for path in files]
        if requirements:
            for entry, terms in zip(sources, requirements, strict=True):
                if not terms or not all(term in question for term in terms):
                    raise ValueError("Requirements must be supplied in the question")
                entry.update(required_terms=terms, require_unique=True)
        request = {
            "sources": sources,
            "question": question,
            "strategy": method,
            "selection": selection,
            "limit": K,
            "policy": {**POLICY.model_dump(), "max_seconds": 240},
        }
        started = time.perf_counter()
        reply = await session.call_tool("ask_sources_v1", {"request": request})
        elapsed = round((time.perf_counter() - started) * 1000, 3)
        out = reply.structuredContent
        if (
            reply.isError
            or not out
            or out["status"] not in ("ok", "partial", "insufficient_evidence")
        ):
            raise ValueError(
                f"{name} source call failed: {[(e.get('code')) for e in (out or {}).get('errors', [])]}"
            )
        raw = json.dumps(out)
        if (
            '"vector":' in raw
            or any(
                x["file_ref"] in raw or str(p) in raw
                for x, p in zip(sources, files, strict=True)
            )
            or out["execution"]["generative_calls"]
            or not out["evidence_only"]
        ):
            raise ValueError("Unexpected disclosure or generation")
        if {s["source_id"]: s["revision"] for s in out["sources"]} != revisions:
            raise ValueError("Source revision lost")
        for hit in out["hits"] + out["visual_hits"]:
            src = hit["candidate"]["source"]
            if revisions[src["source_id"]] != src["revision"]:
                raise ValueError("Unexpected candidate")
        return {
            "category": name,
            "language": lang,
            "strategy": method,
            "selection": selection,
            **(
                {
                    "requirements": [
                        s["text_requirement"]["status"] for s in out["sources"]
                    ]
                }
                if requirements
                else {}
            ),
            "elapsed_ms": elapsed,
            "peak_tree_kib": out["execution"]["peak_tree_rss_kib"],
            "loads": sum(
                x["models_loaded"] or 0 for x in out["execution"]["operations"]
            ),
            **score(out, goals),
        }


async def evaluate(folder, assets):
    rows = []
    async with registered_mcp_session() as session:
        for i, case in enumerate(cases(folder, assets)):
            for method in ARMS if i % 2 == 0 else ARMS[::-1]:
                row = await ask(session, case, method)
                print(
                    i,
                    case[0],
                    method,
                    row["elapsed_ms"],
                    row["per_position"],
                    row["abstained"],
                    flush=True,
                )
                rows.append({**row, "case": i})
    return rows


def summary(rows):
    if Counter((s["case"], s["strategy"]) for s in rows) != Counter(
        (i, method) for i in range(20) for method in ARMS
    ):
        raise ValueError("Wrong set of question pairs")
    results = []
    for category in ("records", "announce", "public", "absent", "all"):
        for arm in ARMS:
            samples = [
                r
                for r in rows
                if r["strategy"] == arm
                and (category == "all" or r["category"] == category)
            ]
            expected = [r for r in samples if r["targets"]]
            results.append(
                {
                    "category": category,
                    "strategy": arm,
                    "scored": len(expected),
                    **timing([s["elapsed_ms"] for s in samples]),
                    "peak_tree_kib": max(s["peak_tree_kib"] for s in samples),
                    **{
                        k: sum(r[k] for r in samples)
                        for k in (
                            "targets",
                            "covered",
                            "complete",
                            "abstained",
                            "partial",
                            "loads",
                            "visual_leads",
                        )
                    },
                    **{
                        k: round(sum(s[k] for s in expected) / len(expected), 5)
                        if expected
                        else None
                        for k in ("recall", "precision", "mrr", "ndcg")
                    },
                    "source_hits": [
                        sum(r["per_position"][i] for r in samples)
                        for i in range(len(samples[0]["per_position"]))
                    ]
                    if category != "all"
                    else None,
                }
            )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    with measured(device=args.measure_device) as resources:
        rows = asyncio.run(evaluate(args.folder, args.assets))
    report = {
        "schema_version": 1,
        "k": K,
        "calls": len(rows),
        "resources": resources,
        "summary": summary(rows),
        "cases": rows,
    }
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
