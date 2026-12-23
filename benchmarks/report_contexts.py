"""Label-free projections of TAT-QA tables and paragraphs via MCP stdio."""

import argparse
import asyncio
import csv
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

from benchmarks import parallel_qa as qa
from benchmarks.csv_records import project
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.multihop import digest
from benchmarks.multimodal_pilot import POLICY
from benchmarks.resource_probe import measured

REVISION = "870accc41953dcde885aabeb963d94aabdc0fbc3"
SOURCE = f"https://github.com/NExTplusplus/TAT-QA/tree/{REVISION}"
PARTITIONS = {
    "dev": (
        "dataset_raw/tatqa_dataset_dev.json",
        "8da095a819af6db3c14877c6df2d4d29960e41d1a63dd1fa853507bd2a616af5",
        1668,
    ),
    "mapped": (
        "dataset_tagop/tatqa_dataset_train.json",
        "cea22c36f4a3d4b5857bc8756312fa66ddb3b9abebcdd8e536f3fb113993c735",
        1669,
    ),
}
PARTITIONS["holdout"] = PARTITIONS["mapped"]
FIELDS = {
    "records": ["context", "record", "text"],
    "questions": ["context", "id", "query"],
}
LAYOUTS = ("flat", "units")
PROFILE = {
    "queries": qa.PROFILE["queries"],
    "indexed": [
        *qa.PROFILE["indexed"],
        {"modality": "structured", "processing": "e5_passage_prefix"},
    ],
}


def relation(partition):
    if partition not in PARTITIONS:
        raise ValueError("Unknown corpus")
    return "tatqa_" + partition + "_v1"


def context(doc, mapped):
    """Use positions in the projection, never string matching for answers."""
    key = doc["table"]["uid"]
    records, positions, refs = [], {}, {}
    cursor = 0

    def add(name, value):
        nonlocal cursor
        if name in positions:
            raise ValueError("Ambiguous record")
        positions[name] = (cursor, cursor + len(value))
        records.append([key, name, value])
        cursor += len(value) + 1

    cells = {}
    for i, row in enumerate(doc["table"]["table"]):
        offset = cursor
        for j, value in enumerate(row):
            if value.strip():
                cells[i, j] = [offset, offset + len(value)]
            offset += len(value) + 1
        add(f"t{i}", "\t".join(row))
    rows = [positions[r] for _, r, text in records if text.strip()]
    paragraphs = {}
    for p in doc["paragraphs"]:
        name = "p" + str(p["order"])
        add(name, p["text"])
        paragraphs[name] = p["text"]

    for q in doc["questions"]:
        if ("mapping" in q) != mapped or q["uid"] in refs:
            raise ValueError("Unexpected public labels")
        mapping = q.get("mapping", {})
        targets = {tuple(cells[tuple(rc)]) for rc in mapping.get("table", [])}
        count = len(targets)
        needed = {"p" + str(i) for i in q["rel_paragraphs"]}
        for order, spans in mapping.get("paragraph", {}).items():
            name = "p" + order
            for first, last in spans:
                body = paragraphs[name]
                if not 0 <= first < last <= len(body) or not body[first:last].strip():
                    raise ValueError("Invalid annotation")
                start = positions[name][0]
                targets.add((start + first, start + last))
                needed.discard(name)
        if mapped and not targets:
            raise ValueError("Empty mapping")
        refs[q["uid"]] = {
            "context": key,
            "type": q["answer_from"],
            "cells": count,
            "spans": sorted(targets),
            "paragraphs": [positions[n] for n in sorted(needed)],
            "table": rows if "table" in q["answer_from"] and not count else [],
        }
    return records, refs


def independent_contexts(docs, dev):
    if dev is None or digest(dev) != PARTITIONS["dev"][1]:
        raise ValueError("The fixed development file is required for decontamination")
    previous = docs[:278] + json.loads(dev.read_text())

    def key(kind, text):
        return kind, " ".join(text.casefold().split())

    def keys(doc):
        return {
            key("table", json.dumps(doc["table"]["table"])),
            *(key("p", p["text"]) for p in doc["paragraphs"] if len(p["text"]) >= 80),
            *(key("q", q["question"]) for q in doc["questions"]),
        }

    seen = set().union(*(keys(d) for d in previous))
    selected = []
    for doc in docs[278:]:
        content = keys(doc)
        if content.intersection(seen):
            continue
        selected.append(doc)
        seen.update(content)
        if len(selected) == 278:
            break
    return selected


def flatten(source, folder, partition, *, dev=None):
    _, sha, total = PARTITIONS[partition]
    if digest(source) != sha:
        raise ValueError("Unexpected release")
    docs = sorted(
        json.loads(source.read_text()),
        key=lambda d: hashlib.sha256(d["table"]["uid"].encode()).digest(),
    )
    docs = independent_contexts(docs, dev) if partition == "holdout" else docs[:278]
    if len({d["table"]["uid"] for d in docs}) != 278:
        raise ValueError("Missing or repeated table")
    values = {k: [] for k in FIELDS}
    gold = {}
    for doc in docs:
        records, targets = context(doc, partition != "dev")
        values["records"].extend(records)
        for q in doc["questions"]:
            values["questions"].append([doc["table"]["uid"], q["uid"], q["question"]])
        gold.update(targets)
    if len(gold) != total or len(values["questions"]) != total:
        raise ValueError("Missing or repeated question")
    receipt = {"source": sha}
    if partition == "holdout":
        receipt["excluded_dev"] = PARTITIONS["dev"][1]
    for kind, fields in FIELDS.items():
        path = folder / f"{partition}-{kind}.csv"
        with path.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(fields)
            writer.writerows(values[kind])
        receipt[kind] = digest(path)
    labels = folder / f"{partition}-labels.json"
    labels.write_text(json.dumps(gold, sort_keys=True) + "\n")
    receipt["labels"] = digest(labels)
    return receipt


def segments(rows, partition, sha):
    docs = defaultdict(list)
    for i, lines, row in rows:
        docs[row["context"]].append((i, lines, row))
    if len(docs) != 278:
        raise ValueError("Incomplete source projection")
    views = {}
    items = defaultdict(list)
    for key, records in docs.items():
        views[key] = "\n".join(row["text"] for _, _, row in records)
        source = {
            "source_id": key,
            "document_id": key,
            "revision": REVISION,
            "modality": "structured",
            "locator": f"{partition}-records.csv#records={records[0][0]}-{records[-1][0]}",
            "provenance": {
                "dataset": SOURCE,
                "sha256": sha,
                "lines": f"{records[0][1][0]}-{records[-1][1][1]}",
            },
        }
        items["flat"].append(
            {
                "id": f"{key}.flat",
                "text": views[key],
                "metadata": {"layout": "flat"},
                "source": source,
                "derivation": "structured_record",
            }
        )
        if partition == "holdout":
            items["short"].append(
                {
                    **items["flat"][-1],
                    "id": f"{key}.short",
                    "metadata": {"layout": "short"},
                }
            )
            boundary = next(
                i
                for i, (_, _, row) in enumerate(records)
                if row["record"].startswith("p")
            )
            start = 0
            for name, section in (
                ("table", records[:boundary]),
                ("narrative", records[boundary:]),
            ):
                body = "\n".join(row["text"] for _, _, row in section)
                items["sections"].append(
                    {
                        "id": f"{key}.{name}",
                        "text": body,
                        "offset": start,
                        "metadata": {"layout": "sections"},
                        "derivation": "structured_record"
                        if name == "table"
                        else "native_text",
                        "source": {
                            **source,
                            "parent_id": f"{key}.{name}",
                            "section": name,
                            "modality": "structured" if name == "table" else "text",
                            "locator": f"{partition}-records.csv#records={section[0][0]}-{section[-1][0]}",
                            "provenance": {
                                **source["provenance"],
                                "lines": f"{section[0][1][0]}-{section[-1][1][1]}",
                            },
                        },
                    }
                )
                start += len(body) + 1
            continue
        offset = 0
        for idx, lines, row in records:
            name, value = row["record"], row["text"]
            para = name.startswith("p")
            if value.strip():
                items["units"].append(
                    {
                        "id": f"{key}.{name}",
                        "text": value,
                        "offset": offset,
                        "metadata": {"layout": "units"},
                        "derivation": "native_text" if para else "structured_record",
                        "source": {
                            **source,
                            "parent_id": key,
                            "segment_id": name,
                            "modality": "text" if para else "structured",
                            "locator": f"{partition}-records.csv#record={idx}&column=text",
                            "provenance": {
                                **source["provenance"],
                                "lines": f"{lines[0]}-{lines[1]}",
                            },
                        },
                    }
                )
            offset += len(value) + 1
    return views, items


def charges(executions):
    return {
        "batches": len(executions),
        "loads": sum(c["models_loaded"] for c in executions),
        "ms": sum(c["elapsed_ms"] for c in executions),
        "peak_tree_kib": max(c["peak_tree_rss_kib"] for c in executions),
    }


async def prepare(folder, partition, receipt):
    records, counts, entries, cost = {}, {}, [], {}
    async with registered_mcp_session() as session:
        for kind, columns in FIELDS.items():
            path = folder / f"{partition}-{kind}.csv"
            records[kind], counts[kind] = await project(
                session, path, receipt[kind], columns
            )
        views, layouts = segments(records["records"], partition, receipt["records"])
        prompts = [{**row, "alternative": None} for _, _, row in records["questions"]]
        if (
            len({q["id"] for q in prompts if q["context"] in views})
            != PARTITIONS[partition][2]
        ):
            raise ValueError("Incomplete question projection")
        print(partition, counts, flush=True)
        cost["questions"] = charges(await qa.batch_queries(session, prompts))
        rep = prompts[0]["query_vector"]["representation"]
        for layout in layouts:
            chunks, executions = [], []
            for group in qa.groups(layouts[layout], 64 if layout == "units" else 32):
                out = await qa.checked_call(
                    session,
                    "chunk_v1",
                    {
                        "segments": group,
                        "size": 440 if layout in ("short", "sections") else 520,
                        "overlap": 64,
                        "strategy": "recursive",
                    },
                )
                if out["empty_segments"]:
                    raise ValueError("Lost record")
                for c in out["chunks"]:
                    body = views[c["source"]["source_id"]]
                    if c["text"] != body[c["start"] : c["end"]]:
                        raise ValueError("Changed source slice")
                    chunks.append(c)
            print(partition, layout, len(chunks), flush=True)
            for batch in qa.groups(chunks, 64):
                out = await qa.checked_call(
                    session,
                    "embed_chunks_v1",
                    {
                        "chunks": batch,
                        "policy": POLICY.model_dump(),
                        "expected_representation": rep,
                    },
                )
                executions.append(out["execution"])
                entries.extend(out["items"])
            cost[layout] = {**charges(executions), "chunks": len(chunks)}
            print(partition, layout, cost[layout], flush=True)
    if Counter(r["candidate"]["metadata"]["layout"] for r in entries) != {
        layout: cost[layout]["chunks"] for layout in layouts
    }:
        raise ValueError("Lost embedding")
    return {
        "partition": partition,
        "sha256": receipt,
        "representation": rep,
        "csv": counts,
        "preparation": cost,
        "entries": {relation(partition): entries},
        "queries": prompts,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--partition", choices=PARTITIONS, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--exclude-dev", type=Path)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    folder, partition = args.folder, args.partition
    receipt = flatten(args.source, folder, partition, dev=args.exclude_dev)
    with measured(device=args.measure_device) as resources:
        bundle = asyncio.run(prepare(folder, partition, receipt))
    bundle["resources"] = resources
    (folder / f"{partition}-index.json").write_text(
        json.dumps(bundle, allow_nan=False) + "\n"
    )


if __name__ == "__main__":
    main()
