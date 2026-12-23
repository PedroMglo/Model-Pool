"""Independent, explicit field checks on real MCP OCR and CSV projections."""

import argparse
import asyncio
import csv
import json
import re
import time
from collections import Counter
from pathlib import Path

from benchmarks import complex_sources as inputs
from benchmarks import parallel_qa as qa
from benchmarks.campaign_report import timing
from benchmarks.complex_inputs import granted
from benchmarks.cross_source import citation, supplied
from benchmarks.csv_records import project
from benchmarks.multimodal_pilot import POLICY
from benchmarks.resource_probe import measured


def cases():
    for index in range(64):
        group, kind = divmod(index, 4)
        lang = "pt" if group < 8 else "en"
        separator = "," if lang == "pt" else "."
        product = str(index + 121)
        label = "Lote" if lang == "pt" else "Lot"
        whole = 14 + index
        expected = f"{whole}{separator}50 kg"
        shown = (
            expected,
            f"{whole}{separator}5 kg",
            f"{whole + 1}{separator}50 kg",
            f"{whole}{separator}50 lb" if group % 2 else None,
        )[kind]
        yield {
            "id": product,
            "group": group,
            "language": lang,
            "separator": separator,
            "expected": expected,
            "label": label,
            "shown": shown,
            "target": ("equal", "equal", "different", "unresolved")[kind],
        }


def generate(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    rows = list(cases())
    with (folder / "weights.csv").open("x", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["lot", "mass"])
        writer.writerows((x["id"], x["expected"]) for x in rows)
    for group in qa.groups(rows, 4):
        lines = [f"{x['label']} {x['id']}: {x['shown']}" for x in group if x["shown"]]
        inputs.panel(lines).save(folder / f"sheet-{group[0]['group']}.png")


async def collect(session, folder):
    csv_file = folder / "weights.csv"
    revision = inputs.digest(csv_file)
    rows, details = await project(
        session, csv_file, revision, ["lot", "mass"], count=15
    )
    records = {
        r["lot"]: {
            "id": "record-" + r["lot"],
            "text": r["mass"],
            "start": 0,
            "end": len(r["mass"]),
            "source": {
                "source_id": "weights",
                "locator": f"record={n}&column=mass",
                "modality": "structured",
                "revision": revision,
            },
            "derivation": "structured_record",
        }
        for n, _, r in rows
    }
    if len(records) != 64:
        raise ValueError("Missing or repeated CSV key")
    pages = {}
    for index in range(16):
        path = folder / f"sheet-{index}.png"
        with granted(path) as token:
            out = await qa.checked_call(
                session,
                "observe_media_v1",
                {
                    "analysis": {
                        "capabilities": ["ocr"],
                        "inputs": {},
                        "file_ref": token,
                        "policy": POLICY.model_dump(),
                        "language": "pt" if index < 8 else "en",
                    },
                    "source": {
                        "source_id": f"sheet-{index}",
                        "modality": "image",
                        "revision": inputs.digest(path),
                    },
                },
            )
        (item,) = out["items"]
        c = item["candidate"]
        if c.get("quality", {}).get("truncated") == "true":
            raise ValueError("Incomplete label")
        pages[index] = c
    return records, pages, details


def locate(c, key):
    matches = list(
        re.finditer(
            r"(?m)^(?:Lot|Lote)\s+" + re.escape(key) + r":[ \t]*([^\r\n]+)$", c["text"]
        )
    )
    if len(matches) != 1:
        return None
    match = matches[0]
    start, end = match.span()
    # Full line as NLI premise; offsets still point into the actual OCR result.
    return {
        **c,
        "id": "label-" + key,
        "text": match.group(),
        "start": start,
        "end": end,
    }


def block(records, page, language):
    # Join only on a literally recognized product ID. Control labels never
    # reach this function. The caller selected four IDs and one physical sheet.
    items = []
    quantities = []
    claims = []
    for key, record in records.items():
        items.append(record)
        evidence = locate(page, key)
        citations = [citation(record)]
        if evidence:
            items.append(evidence)
            value = evidence["text"].partition(":")[2].strip()
            cite = {
                **citation(evidence),
                "start": evidence["text"].index(value),
                "quote": value,
            }
            citations.append(cite)
            v = record["text"]
            claim = (
                f"O lote {key} pesa {v}."
                if language == "pt"
                else f"Lot {key} weighs {v}."
            )
            claims.append({"id": key, "text": claim, "citations": [citation(evidence)]})
        quantities.append(
            {
                "id": key,
                "unit": "kg",
                "decimal_separator": "," if language == "pt" else ".",
                "citations": citations,
            }
        )
    return (
        {
            "limit": 16,
            "language": language,
            "policy": POLICY.model_dump(),
            "rankings": supplied(items),
        },
        quantities,
        claims,
    )


async def evaluate(folder):
    rows = []
    async with qa.registered_mcp_session() as session:
        records, pages, details = await collect(session, folder)
        for group, keys in enumerate(qa.groups(list(records), 4)):
            language = "pt" if group < 8 else "en"
            req, specs, claims = block(
                {k: records[k] for k in keys}, pages[group], language
            )
            first = time.perf_counter()
            result = await qa.checked_call(
                session, "knowledge_v1", {**req, "quantities": specs}
            )
            quantity_ms = round((time.perf_counter() - first) * 1000, 3)
            comparisons = {
                s["id"]: s["status"]
                for s in result["stages"]["quantities"]["comparisons"]
            }
            if result["abstained"] != any(v != "equal" for v in comparisons.values()):
                raise ValueError("Comparison abstention mismatch")
            nli = {}
            first = time.perf_counter()
            if claims:
                review = await qa.checked_call(
                    session, "knowledge_v1", {**req, "claims": claims}
                )
                for item in review["claims"]:
                    if len(item["checks"]) != 1 or item["checks"][0]["basis"] != "ocr":
                        raise ValueError("Incorrect NLI evidence")
                    nli[item["claim"]["id"]] = {
                        "documentary_support": "equal",
                        "contradictory_evidence": "different",
                    }.get(item["status"], "unresolved")
            nli_ms = round((time.perf_counter() - first) * 1000, 3)
            rows.append(
                {
                    "language": language,
                    "decisions": comparisons,
                    "nli": nli,
                    "quantity_ms": quantity_ms,
                    "nli_ms": nli_ms,
                    "recognized": {
                        s["id"]: s["citations"][1]["quote"]
                        for s in specs
                        if len(s["citations"]) == 2
                    },
                }
            )
    return rows, details


def summarize(rows):
    gold = {r["id"]: r for r in cases()}
    if Counter(k for r in rows for k in r["decisions"]) != Counter(gold.keys()):
        raise ValueError("Incomplete field evaluation")
    results = {}
    for lang in ("pt", "en", "all"):
        batch = [r for r in rows if lang == "all" or r["language"] == lang]
        sample = {k: gold[k] for r in batch for k in r["decisions"]}
        results[lang] = {
            "fields": len(sample),
            "image_fields_present": sum(
                r["shown"] is not None for r in sample.values()
            ),
            "image_fields_recognized": sum(len(r["recognized"]) for r in batch),
            "exact_image_fields": sum(
                v == sample[k]["shown"]
                for r in batch
                for k, v in r["recognized"].items()
            ),
            "quantities_ms": timing([r["quantity_ms"] for r in batch]),
            "nli_ms": timing([r["nli_ms"] for r in batch]),
        }
        for arm in ("decisions", "nli"):
            decisions = {
                k: r[arm].get(k, "unresolved") for r in batch for k in r["decisions"]
            }
            counts = Counter(
                sample[k]["target"] + "_to_" + v for k, v in decisions.items()
            )
            results[lang][arm] = {
                "exact": sum(sample[k]["target"] == v for k, v in decisions.items()),
                "false_confirmations": sum(
                    v == "equal" and sample[k]["target"] != "equal"
                    for k, v in decisions.items()
                ),
                "unresolved": sum(v == "unresolved" for v in decisions.values()),
                "matrix": dict(counts),
            }
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--generate", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    if args.generate:
        generate(args.folder)
    with measured(device=args.measure_device) as resources:
        rows, details = asyncio.run(evaluate(args.folder))
    (args.folder / "predictions.json").write_text(
        json.dumps(rows, allow_nan=False) + "\n"
    )
    report = {
        "schema_version": 1,
        "csv": details,
        "resources": resources,
        "groups": summarize(rows),
    }
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
