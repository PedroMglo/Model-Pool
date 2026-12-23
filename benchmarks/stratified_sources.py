"""Independent ticket scopes for per-source versus global candidate limits."""

import argparse
import asyncio
import json
from collections import Counter
from pathlib import Path

from benchmarks import complex_sources
from benchmarks import source_questions as trial
from benchmarks.campaign_report import timing
from benchmarks.independent_multimodal import registered_mcp_session
from benchmarks.resource_probe import measured

METHODS = [(s, r) for s in ("lexical", "hybrid") for r in ("shared", "per_source")]
LABELS = (
    (6102, 1, 8, "Silk", 3, "West"),
    (6103, 2, 15, "Stone", 2, "South"),
    (6107, 3, 43, "Glass", 4, "West"),
    (6109, 2, 57, "Silk", 3, "North"),
    (6117, 3, 113, "Glass", 4, "North"),
    (6119, 2, 127, "Stone", 2, "South"),
)


def holdout(folder):
    files = [folder / k for k in complex_sources.FILES[:4]]
    for i, (ticket, month, record, kind, row, zone) in enumerate(LABELS):
        period = f"2026-{month:02}"
        question = (
            f"Em {period}, identifica a linha de {kind}, o custo de manuseamento e o suplemento {zone} juntamente com a expedição EX-{ticket}."
            if i % 2
            else f"Locate EX-{ticket} alongside the {kind} unit rate, the handling charge for {period} and the {zone} surcharge."
        )
        yield (
            "records",
            "pt" if i % 2 else "en",
            question,
            files,
            [
                (1, "structured_record", f"EX-{ticket}", f"record={record}&", None),
                (2, "structured_record", kind, f"sheet={month}&row={row}", None),
                (3, "native_text", period, f"page={month}", None),
                (4, "ocr", zone, "page=1", None),
            ],
        )
    for key in ("EX-6120", "EX-6200"):
        yield (
            "missing_id",
            "en",
            f"Find shipment {key} with the 2026-03 handling charge.",
            files,
            [],
        )
    for key, product, period in (
        ("EX-6114", "Wood", "2026-01"),
        ("EX-6116", "Copper", "2026-02"),
    ):
        yield (
            "missing_rate",
            "pt",
            f"Qual é a tarifa de {product} para {key} em {period}?",
            files,
            [],
        )


async def evaluate(folder):
    rows = []
    async with registered_mcp_session() as session:
        for i, case in enumerate(holdout(folder)):
            shift = i % 4
            for method, selection in METHODS[shift:] + METHODS[:shift]:
                row = await trial.ask(session, case, method, selection=selection)
                print(
                    i,
                    method,
                    selection,
                    row["per_position"],
                    row["abstained"],
                    flush=True,
                )
                rows.append({**row, "case": i})
    return rows


def summary(rows):
    if Counter((s["case"], s["strategy"], s["selection"]) for s in rows) != Counter(
        (i, arm, sel) for i in range(10) for arm, sel in METHODS
    ):
        raise ValueError("Incomplete source selection study")
    results = []
    for arm, sel in METHODS:
        selected = [s for s in rows if (s["strategy"], s["selection"]) == (arm, sel)]
        positive = [s for s in selected if s["targets"]]
        results.append(
            {
                "strategy": arm,
                "selection": sel,
                **timing([s["elapsed_ms"] for s in selected]),
                "positive": len(positive),
                "complete": sum(s["complete"] for s in selected),
                "source_hits": [
                    sum(s["per_position"][i] for s in positive) for i in range(4)
                ],
                "missing_id_abstained": sum(
                    s["abstained"] for s in selected if s["category"] == "missing_id"
                ),
                "missing_rate_abstained": sum(
                    s["abstained"] for s in selected if s["category"] == "missing_rate"
                ),
                "partial": sum(s["partial"] for s in selected),
                **{
                    k: round(sum(s[k] for s in positive) / len(positive), 6)
                    for k in ("recall", "precision", "ndcg", "mrr")
                },
            }
        )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--measure-device", action="store_true")
    args = parser.parse_args()
    inventory = json.loads((args.folder / "inventory.json").read_text())
    if inventory != {
        k: complex_sources.digest(args.folder / k) for k in complex_sources.FILES
    }:
        raise ValueError("Unexpected qualification files")
    with measured(device=args.measure_device) as resources:
        rows = asyncio.run(evaluate(args.folder))
    report = {
        "schema_version": 1,
        "k": trial.K,
        "calls": len(rows),
        "summary": summary(rows),
        "resources": resources,
        "cases": rows,
    }
    args.output.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")


if __name__ == "__main__":
    main()
