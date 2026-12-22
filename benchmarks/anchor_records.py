"""Import paired consumer diagnostics without claiming standalone MCP decisions."""

from additional_records import RESULTS, read, trial
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Scope, seal

PLAN = HERE / "anchor-plan.json"
INDEX = HERE / "anchor-vectors-plan.json"
REPORT = RESULTS / "anchor-pairs.json"
AUDIT = RESULTS / "anchor-audit.json"


def audit_cell(cell, available, methods):
    require(set(cell["methods"]) == methods, "Incomplete methods")
    for row in cell["methods"].values():
        n, c, w, u = [row[k] for k in ("accepted", "correct", "wrong", "on_missing")]
        require(
            all(type(i) is int for i in (n, c, w, u))
            and row["sources"] == 160
            and row["available"] == available
            and 0 <= u <= 160 - available
            and 0 <= c <= available
            and 0 <= w - u <= available - c
            and n == c + w
            and row["skipped"] == available - n + u
            and row["loss"] == 10 * w + row["skipped"]
            and row["coverage"] == n / 160
            and row["precision"] == (c / n if n else None),
            "Wrong link accounting",
        )


def records():
    data, plan, index, checks = map(read, (REPORT, PLAN, INDEX, AUDIT))
    require(
        digest(REPORT)
        == checks["report"]
        == "fa779afd6ccbdc01de1a25de2892d2f95c39bba9b57a030b1046e07b61a8bfd1"
        and digest(AUDIT)
        == "5e9ce4a7ea70c44a7510e831d8019050343f305bbeb2c882057319941289bb8c"
        and digest(PLAN) == data["plan"]
        and digest(INDEX) == plan["index"]
        and digest(RESULTS / "anchor-coverage.json") == plan["development"]
        and index["protocol"] == LOCK
        and data["promotion"] is False
        and data["passed"] == (not any(data["issues"].values()))
        and checks["permutations"] == 144,
        "Consumer evidence",
    )
    methods = set(plan["arms"]) | set(plan["controls"])
    require(
        len(methods) == 20 and len(index["sources"]) == 3, "Methods or applications"
    )
    context = {
        "lock": LOCK,
        "engine": index["engine"],
        "plan": data["plan"],
        "receipt": data["receipt"],
    }
    for app, source in index["sources"].items():
        for view, overlap in plan["views"].items():
            key = f"{app}/{view}"
            cell = data["cells"][key]
            audit_cell(cell, 2 * overlap, methods)
            for name, stats in cell["methods"].items():
                scope = Scope(
                    protocol=LOCK,
                    dataset=source["dataset"],
                    origin=app,
                    partition=seal([plan["partition"], key]),
                    split="diagnostic",
                    capability="align",
                    language="en-pt",
                    domain="ui-anchors-" + view,
                    difficulty="2-3",
                    risk="standard",
                    hardware=None,
                    budget=None,
                    channel="reference" if name in {"lexical", "defer"} else "joint",
                    universe=source["universe"],
                    eligible=160,
                )
                # The shared embedding cost is recorded per model, not an
                # independently measured end-to-end latency for every arm.
                yield trial(
                    REPORT,
                    context,
                    scope,
                    "anchors." + name,
                    "loss_per_source_10",
                    stats["loss"] / 160,
                    direction="min",
                    decisions=Decisions(
                        accepted=stats["accepted"], correct=stats["correct"], failures=0
                    ),
                )
