"""Descriptive audit. Separate conflict rejection from relation accuracy and coverage."""

import json
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, digest, require

RESULTS = HERE / "results"
RELATIONS = ("entailment", "contradiction")


def rate(rows, mode):
    counts = Counter()
    for r in rows:
        a, b = r["speech_negative"], r["notice_negative"]
        joint = mode in ("both", "reverse")
        conflict = joint and a != b
        target = RELATIONS[b if mode == "notice" else a]
        result = r["methods"][mode]
        status = result["status"]
        decision = result["decision"]
        accepted = status == "ok" and decision in RELATIONS
        counts["cases"] += 1
        counts["accepted"] += accepted
        counts["correct"] += accepted and not conflict and decision == target
        counts["conflicts"] += conflict
        counts["conflicts_refused"] += conflict and status == "abstain"
        counts["conflicts_detected"] += conflict and decision == "conflict"
        counts["conflicts_accepted"] += conflict and accepted
        counts["joint_traces"] += result["linked"]
        counts["errors"] += status == "error"
    return {
        **counts,
        "precision": counts["correct"] / counts["accepted"]
        if counts["accepted"]
        else None,
        "coverage": counts["accepted"] / counts["cases"],
    }


def summarize(path):
    d = json.loads(path.read_text())
    pin = d["receipt"]
    require(
        pin["protocol"] == LOCK
        and pin["adapter"] == digest(HERE / "modality_controls.py")
        and all(v == digest(HERE / k) for k, v in pin["helpers"].items()),
        "Control seal",
    )
    if "initial" in d:
        require(
            d["initial"] == digest(RESULTS / "modality-controls.json")
            and d["adapter"] == digest(HERE / "modality_transfer.py"),
            "Transfer seal",
        )
    cases = d["cases"]
    require(
        len(cases) == 16
        and all(
            r["critical_abstained"] and r["elapsed"] < pin["case_seconds"]
            for r in cases
        ),
        "Accounting",
    )
    data = {}
    for lang in ("pt", "en"):
        rows = [r for r in cases if r["language"] == lang]
        require(
            Counter((r["speech_negative"], r["notice_negative"]) for r in rows)
            == Counter({(a, b): 2 for a in range(2) for b in range(2)}),
            "Design",
        )
        audits = [r for r in rows if r["audits"]]
        data[lang] = {
            "scores": {
                mode: rate(rows, mode)
                for mode in ("speech", "notice", "both", "reverse")
            },
            "consistent_order": sum(
                r["methods"]["both"]["decision"] == r["methods"]["reverse"]["decision"]
                for r in rows
            ),
            "audits": len(audits),
            "status_parity": {
                k: sum(
                    r["methods"]["both"]["status"] == r["audits"][k]["status"]
                    for r in audits
                )
                for k in ("cli", "pt", "en")
            },
            "decision_parity": {
                k: sum(
                    r["methods"]["both"]["decision"] == r["audits"][k]["decision"]
                    for r in audits
                )
                for k in ("cli", "pt", "en")
            },
        }
    return {"source": digest(path), "languages": data}


if __name__ == "__main__":
    print(
        json.dumps(
            {
                "adapter": digest(Path(__file__)),
                "scope": "Generated cases. Single-source truth is local to that source. Joint conflicts have no valid automatic relation. A refusal of a conflict is safe but not a correct automatic verdict. Status and diagnostic code agreement are separate.",
                "runs": {
                    k: summarize(RESULTS / f"modality-{k}.json")
                    for k in ("controls", "new", "replay")
                },
            },
            indent=2,
            allow_nan=False,
        )
    )
