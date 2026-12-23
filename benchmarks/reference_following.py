"""Independent, title-disjoint HotpotQA evaluation of bounded document references."""

import argparse
import asyncio
import json
import re
import time
from collections import Counter
from pathlib import Path

from benchmarks import multihop as hop
from benchmarks import parallel_qa as qa
from benchmarks.campaign_report import timing
from benchmarks.complex_databases import DOCS, provision
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multimodal_pilot import POLICY
from benchmarks.resource_probe import measured

TABLE = "hotpot_public_links_v1"
RECEIPT = {
    "parquet": hop.SHA256,
    "documents": "7bc74db4b841900e4cb04fd0e5fc79fa763e7821f539cb97e184ff2a3673e9d2",
    "questions": "0b1db98bf931a500bbd73e5f8c48933ad320409a7b21856c43100c417a97fe36",
    "references": "24ea85b76306cb2ca806285b08304f2b3a11af459bec109f7a1bc97312855030",
}


def project_links(rows):
    """External catalog. No QA membership or supervision. No free-form link targets."""
    titles = {}
    for row in rows:
        src = row["candidate"]["source"]
        title = src["section"].casefold()
        if len(title) >= 4 and not title.isnumeric():
            titles.setdefault(title, set()).add(src["source_id"])
    names = {k: next(iter(v)) for k, v in titles.items() if len(v) == 1}
    choices = sorted(names, key=lambda s: (-len(s), s))
    pattern = re.compile(
        r"(?<!\w)(?:" + "|".join(re.escape(s) for s in choices) + r")(?!\w)",
        re.IGNORECASE,
    )
    result = []
    for row in rows:
        c = row["candidate"]
        links = {}
        for match in pattern.finditer(c["text"]):
            target = names.get(match.group().casefold())
            if not target or target == c["source"]["source_id"] or target in links:
                continue
            links[target] = {
                "source_id": target,
                "document_id": target,
                "revision": hop.REVISION,
                "start": match.start(),
                "quote": match.group(),
            }
            if len(links) >= 5:
                break
        result.append(
            {**row, "candidate": {**c, "source_links": list(links.values())}}
            if links
            else row
        )
    return result


def prepare(folder, device):
    with measured(device=device) as resources:
        bundle = asyncio.run(
            hop.prepare(folder, expected=RECEIPT, counts=(3914, 400), table=TABLE)
        )
    bundle["resources"] = resources
    raw = folder / "hotpot-index.json"
    if raw.exists():
        raise ValueError("Reuse the existing index by omitting --prepare")
    raw.write_text(json.dumps(bundle, allow_nan=False) + "\n")
    print("Index", len(bundle["entries"][TABLE]), flush=True)


def project(folder):
    bundle = json.loads((folder / "hotpot-index.json").read_text())
    if bundle["sha256"] != RECEIPT:
        raise ValueError("Invalid source receipt")
    with measured() as resources:
        bundle["entries"][TABLE] = project_links(bundle["entries"][TABLE])
    bundle["annotation_cost"] = resources
    output = folder / "hotpot-linked.json"
    output.write_text(json.dumps(bundle, allow_nan=False) + "\n")
    print(
        "Linked excerpts",
        sum("source_links" in r["candidate"] for r in bundle["entries"][TABLE]),
        flush=True,
    )


ARMS = ("dense", "dense_parents", "linked", "linked_parents")


def paths(result, by_id):
    stage = result["stages"]["reference_expansion"]
    if (
        stage["status"] != "ok"
        or stage["primary_count"] > 8
        or stage["linked_count"] > 8
        or len(stage["paths"]) > 4
        or stage["max_candidates"] != 16
    ):
        raise ValueError("Exceeded the reference pool")
    counts = Counter()
    for path in stage["paths"]:
        origin = by_id[path["origin_id"]]
        link = path["link"]
        if (
            link not in origin["source_links"]
            or origin["source"] != path["origin_source"]
            or path["status"] != "ok"
            or not 1 <= len(path["candidate_ids"]) <= 2
        ):
            raise ValueError("Broken reference path")
        for key in path["candidate_ids"]:
            if any(
                by_id[key]["source"][field] != link[field]
                for field in ("source_id", "revision", "document_id")
            ):
                raise ValueError("Unrelated lookup result")
        counts["linked_items"] += len(path["candidate_ids"])
        counts["followed"] += 1
    return dict(counts)


async def evaluate(reader, bundle):
    entries = bundle["entries"]
    by_id = {row["candidate"]["id"]: row["candidate"] for row in entries[TABLE]}
    observations = []
    async with registered_mcp_session(
        reader, entries, profiles={TABLE: qa.PROFILE}
    ) as session:
        for index, q in enumerate(bundle["queries"]):
            # Rotate order across questions so one arm does not always pay
            # the first lookup for an article or a question vector.
            order = ARMS[index % 4 :] + ARMS[: index % 4]
            for arm in order:
                linked = arm.startswith("linked")
                req = {
                    "query": q["query"],
                    "language": "en",
                    "policy": POLICY.model_dump(),
                    "limit": 4,
                    "provider_id": TABLE,
                    "search": {
                        "query": q["query"],
                        "vector": q["query_vector"],
                        "strategy": "dense",
                        "pool_size": 16,
                    },
                    "selection": "distinct_parents"
                    if arm.endswith("_parents")
                    else "ranked",
                }
                if linked:
                    req["follow_references"] = {
                        "seeds": 2,
                        "targets": 4,
                        "per_target": 2,
                    }
                begin = time.perf_counter()
                response = await qa.checked_call(session, "knowledge_v1", req)
                elapsed = round((time.perf_counter() - begin) * 1000, 3)
                candidates = [h["candidate"] for h in response["hits"]]
                if response["abstained"] or len(candidates) != 4:
                    raise ValueError("Incomplete retrieval stage")
                counts = paths(response, by_id) if linked else {}
                for c in candidates:
                    hop.verify_projection(c, by_id[c["id"]], dense=True)
                observations.append(
                    {
                        "id": q["id"],
                        "arm": arm,
                        "elapsed_ms": elapsed,
                        **counts,
                        "ranked": [c["id"] for c in candidates],
                    }
                )
            if (index + 1) % 50 == 0:
                print("Independent question sets", index + 1, flush=True)
    return observations


def summary(observations, labels, entries):
    expected = Counter((k, a) for k in labels for a in ARMS)
    if Counter((s["id"], s["arm"]) for s in observations) != expected:
        raise ValueError("Incomplete paired evaluation")
    by_id = {row["candidate"]["id"]: row["candidate"] for row in entries}
    rows = []
    for s in observations:
        target = labels[s["id"]]
        scores = hop.assess([by_id[k] for k in s["ranked"]], target["spans"])
        rows.append({**s, **scores, "type": target["type"]})
    results = []
    for group in (*hop.TYPES, "all"):
        base = {s["id"]: s["complete"] for s in rows if s["arm"] == "dense"}
        parents = {s["id"]: s["complete"] for s in rows if s["arm"] == "dense_parents"}
        for arm in ARMS:
            samples = [
                s
                for s in rows
                if s["arm"] == arm and (group == "all" or s["type"] == group)
            ]
            results.append(
                {
                    "type": group,
                    "arm": arm,
                    **timing([s["elapsed_ms"] for s in samples]),
                    **{
                        k: sum(s.get(k, 0) for s in samples)
                        for k in (
                            "followed",
                            "linked_items",
                            "sentences",
                            "sentences_covered",
                            "documents_complete",
                            "complete",
                        )
                    },
                    **{
                        k: round(sum(s[k] for s in samples) / len(samples), 6)
                        for k in (
                            "recall",
                            "precision",
                            "ndcg",
                            "mrr",
                            "sentence_recall",
                        )
                    },
                    "complete_gained_vs_dense": sum(
                        s["complete"] > base[s["id"]] for s in samples
                    ),
                    "complete_lost_vs_dense": sum(
                        s["complete"] < base[s["id"]] for s in samples
                    ),
                    "complete_gained_vs_parents": sum(
                        s["complete"] > parents[s["id"]] for s in samples
                    ),
                    "complete_lost_vs_parents": sum(
                        s["complete"] < parents[s["id"]] for s in samples
                    ),
                }
            )
    return results


def run(folder, output, device, insert):
    bundle = json.loads((folder / "hotpot-linked.json").read_text())
    entries = bundle["entries"][TABLE]
    if bundle["sha256"] != RECEIPT or len(entries) != 4354:
        raise ValueError("Invalid reference projection")
    reader = provision(DOCS, bundle["entries"], insert=insert)
    with measured(device=device) as resources:
        observations = asyncio.run(evaluate(reader, bundle))
    (folder / "hotpot-ranks.json").write_text(
        json.dumps(observations, allow_nan=False) + "\n"
    )
    references = folder / "hotpot-references.json"
    if hop.digest(references) != RECEIPT["references"]:
        raise ValueError("Invalid held-out labels")
    report = {
        "schema_version": 1,
        "source": hop.SOURCE,
        "sha256": RECEIPT,
        "k": 4,
        "pool": 16,
        "chunks": len(entries),
        "linked_chunks": sum("source_links" in r["candidate"] for r in entries),
        "representation": bundle["representation"],
        "csv": bundle["csv"],
        "preparation": bundle["costs"],
        "prepare_resources": bundle["resources"],
        "annotation_cost": bundle["annotation_cost"],
        "resources": resources,
        "summary": summary(observations, json.loads(references.read_text()), entries),
    }
    output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--source", type=Path)
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--project-links", action="store_true")
    parser.add_argument("--create-new-fixture-table", action="store_true")
    parser.add_argument("--measure-device", action="store_true")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    folder = args.folder
    if not any((args.source, args.prepare, args.project_links, args.output)):
        parser.error("Choose --source, --prepare, --project-links or --output")
    if args.source and hop.flatten(args.source, folder, independent=True) != RECEIPT:
        raise ValueError("Independent split differs from pinned receipt")
    if args.prepare:
        prepare(folder, args.measure_device)
    if args.project_links:
        project(folder)
    if args.output:
        run(folder, args.output, args.measure_device, args.create_new_fixture_table)


if __name__ == "__main__":
    main()
