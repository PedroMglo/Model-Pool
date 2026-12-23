"""Paired source-question study with and without caller-provided text requirements."""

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

METHODS = [(m, explicit) for m in trial.ARMS for explicit in (False, True)]
REFERENCES = (
    (6104, 2, "Glass", "North", 22, 4),
    (6108, 1, "Stone", "South", 50, 2),
    (6110, 3, "Stone", "South", 64, 2),
    (6111, 3, "Silk", "North", 71, 3),
    (6112, 1, "Glass", "West", 78, 4),
    (6118, 1, "Silk", "West", 120, 3),
)
NEGATIVES = (
    (6114, 1, "Wood", "South", 2, "not_observed"),
    (6116, 2, "Copper", "West", 2, "not_observed"),
    (6113, 2, "Iron", "South", 2, "ambiguous"),
    (6115, 4, "Stone", "West", 3, "not_observed"),
    (6116, 2, "Glass", "East", 4, "not_observed"),
    (6120, 3, "Silk", "North", 1, "not_observed"),
)


def cases(folder):
    files = [folder / k for k in complex_sources.FILES[:4]]
    for language in ("pt", "en"):
        for i, (ticket, month, kind, zone, a, b) in enumerate(REFERENCES + NEGATIVES):
            period = f"2026-{month:02}"
            code = f"EX-{ticket}"
            question = (
                f"Em que registos constam {code}, a tarifa de {kind} e o custo de manuseamento em {period}, e o suplemento da zona {zone}?"
                if language == "pt"
                else f"Locate {code}, the {kind} rate and the handling charge for {period}, and the {zone} surcharge."
            )
            terms = [[code], [kind, period], [period], [zone]]
            valid = i < len(REFERENCES)
            goals = (
                [
                    (1, "structured_record", code, f"record={a}&", None),
                    (2, "structured_record", kind, f"sheet={month}&row={b}", None),
                    (3, "native_text", period, f"page={month}", None),
                    (4, "ocr", zone, "page=1", None),
                ]
                if valid
                else []
            )
            yield (
                f"{language}-{i}",
                ("records" if valid else "negative", language, question, files, goals),
                terms,
                None if valid else (a, b),
            )


async def evaluate(folder):
    rows = []
    async with registered_mcp_session() as session:
        for i, (key, case, terms, negative) in enumerate(cases(folder)):
            shift = i % 4
            for method, explicit in METHODS[shift:] + METHODS[:shift]:
                row = await trial.ask(
                    session,
                    case,
                    method,
                    selection="per_source",
                    requirements=terms if explicit else None,
                )
                if explicit:
                    statuses = row["requirements"]
                    row["diagnosis"] = int(
                        statuses[negative[0] - 1] == negative[1]
                        if negative
                        else statuses == ["matched"] * 4
                    )
                    if any(s != "matched" for s in statuses) and not row["abstained"]:
                        raise ValueError(
                            "An unmet requirement did not prevent acceptance"
                        )
                rows.append({**row, "case": key, "explicit": explicit})
            print(
                "Required terms",
                key,
                [[s["covered"], s["abstained"]] for s in rows[-4:]],
                flush=True,
            )
    return rows


def summary(rows):
    if Counter((s["case"], s["strategy"], s["explicit"]) for s in rows) != Counter(
        (k, m, t) for k, *_ in cases(Path()) for m, t in METHODS
    ):
        raise ValueError("Incomplete paired cases")
    results = []
    for method, explicit in METHODS:
        selected = [
            s for s in rows if (s["strategy"], s["explicit"]) == (method, explicit)
        ]
        positive = [s for s in selected if s["targets"]]
        negative = [s for s in selected if not s["targets"]]
        results.append(
            {
                "strategy": method,
                "explicit": explicit,
                **timing([s["elapsed_ms"] for s in selected]),
                "positive": len(positive),
                "negative": len(negative),
                "complete": sum(s["complete"] for s in positive),
                "complete_kept": sum(
                    s["complete"] and not s["abstained"] for s in positive
                ),
                "missing_or_ambiguous_abstained": sum(s["abstained"] for s in negative),
                "negative_diagnosis": sum(s.get("diagnosis", 0) for s in negative)
                if explicit
                else None,
                "peak_tree_kib": max(s["peak_tree_kib"] for s in selected),
                **{
                    metric: round(sum(s[metric] for s in positive) / len(positive), 6)
                    for metric in ("recall", "precision", "ndcg", "mrr")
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
        raise ValueError("Changed source files")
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
