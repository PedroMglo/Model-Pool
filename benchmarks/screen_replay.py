"""Replay the frozen page scorer, separating missing and measured model counts."""

import json
from collections import Counter
from pathlib import Path

from check import digest, require
from screen_score import measure
from screen_trial import BINS, DATA, DEST, PDF, PLAN, plan, predictions, speech


def audit(items):
    return {
        "status": dict(Counter(r["status"] for r in items)),
        "errors": dict(
            Counter(r["code"] or "unknown" for r in items if r["status"] != "ok")
        ),
        "nonempty": sum(bool(r["text"]) for r in items),
        "traced_success": sum(r["status"] == "ok" and r["traced"] for r in items),
        "revoked": sum(r["revoked"] for r in items),
        "known_loads": sum(r["models"] for r in items if r["models"] is not None),
        "missing_loads": sum(r["models"] is None for r in items),
        "peak_kib": max(
            (r["peak_kib"] for r in items if r["peak_kib"] is not None), default=None
        ),
        "missing_peak": sum(r["peak_kib"] is None for r in items),
        "seconds": sum(r["seconds"] for r in items),
        "parity": [r["parity"] for r in items if r["parity"]],
    }


def score():
    require(
        (DATA / "review.stamp").read_text().strip() == digest(DEST / "seal"), "Seal"
    )
    pin = json.loads((DEST / "seal").read_text())
    require(
        pin["plan"] == digest(PLAN) and plan() == json.loads(PLAN.read_text()), "Plan"
    )
    for key in ("pages", "screens", "predictions"):
        require(pin[key] == digest(DEST / key), "Drift")
    pages, screens, rows = [
        json.loads((DEST / k).read_text()) for k in ("pages", "screens", "predictions")
    ]
    for prefix, items, start in (("page", pages, 1), ("frame", screens, 0)):
        for i, item in enumerate(items, start):
            require(
                json.loads((DEST / f"{prefix}-{i}").read_text()) == item,
                "Changed packet",
            )
    require(
        all(
            p["source"] == digest(PDF) and p["page"] == i
            for i, p in enumerate(pages, 1)
        ),
        "PDF order",
    )
    require(
        all(
            s["source"] == digest(DATA / f"frames/{i:03}.png") and s["page"] is None
            for i, s in enumerate(screens)
        ),
        "Frame order",
    )
    require(
        rows
        == predictions(
            [p["text"] for p in pages], [s["text"] for s in screens], speech()
        ),
        "Replay",
    )
    labels = json.loads((DATA / "labels.json").read_text())
    require(len(labels) == BINS, "Missing annotations")
    return {
        "plan": pin["plan"],
        "audit_correction": digest(Path(__file__)),
        "seal": digest(DEST / "seal"),
        "mcp": pin["version"],
        "wall": pin["wall"],
        "pages": audit(pages),
        "screens": audit(screens),
        **measure(labels, rows),
        "scope": "Single lecture, one annotator. Wall excludes frame preparation and previously measured speech. Paired changes count correct absences. No promotion.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
