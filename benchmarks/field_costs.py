"""Recheck aggregate ablations and price sensitivity without text or model weights."""

import json
from pathlib import Path

from check import HERE, LOCK, digest, require

FILES = ("single-fields", "single-fields-audit", "quota")
PRICES = (1, 2.5, 5, 6, 10, 20, 50, 100, 133, 150)


def read(path):
    return json.loads(path.read_text())


def verified(name):
    plan = HERE / (name + "-plan.json")
    pin = read(plan)
    report = read(HERE / "results" / (name + ".json"))
    require(pin["protocol"] == LOCK and report["plan"] == digest(plan), "Plan")
    for k, v in pin.get("helpers", {}).items():
        require(digest(HERE / k) == v, "Helper")
    if name == "quota":
        require(
            pin["adapter"] == digest(HERE / "quota_trial.py")
            and report["scorer"] == digest(HERE / "quota_score.py")
            and pin["reference"] == digest(HERE / "results/single-fields-audit.json"),
            "Control",
        )
    return report["results"]


def check_rows(info, rows):
    require(len(rows) == 8, "Blocks")
    for row in rows:
        require(
            row["accepted"] == row["correct"] + row["wrong"]
            and row["accepted"] + row["missed"] - row["on_missing"] == row["available"]
            and row["loss"] == row["wrong"] * 10 + row["missed"]
            and 0 < row["steps"] <= 64
            and row["loads"] > 0,
            "Block",
        )
    for key in (
        "accepted",
        "correct",
        "missed",
        "wrong",
        "sources",
        "loss",
        "steps",
        "loads",
        "available",
        "batches",
    ):
        require(sum(x[key] for x in rows) == info[key], "Count")
    require(
        info["sources"] == 412
        and info["coverage"] == info["accepted"] / 412
        and info["precision"]
        == (info["correct"] / info["accepted"] if info["accepted"] else None),
        "Rate",
    )


def grid(rows):
    results = []
    for price in PRICES:
        losses = {
            k: round(row["missed"] + price * row["wrong"], 4) for k, row in rows.items()
        }
        losses["defer"] = next(iter(rows.values()))["available"]
        results.append(
            {
                "price": price,
                "loss": losses,
                "best": sorted(
                    k for k, v in losses.items() if v == min(losses.values())
                ),
            }
        )
    return results


def score():
    data = verified("single-fields")
    controls = verified("quota")
    audit = read(HERE / "results/single-fields-audit.json")
    require(
        audit["source"] == digest(HERE / "results/single-fields.json")
        and audit["adapter"] == digest(HERE / "single_fields_audit.py"),
        "Audit",
    )
    views = {}
    for view in ("partial", "disjoint"):
        arms = data[view]
        rows = {}
        for arm in ("e5-small", "paraphrase-minilm"):
            group = arms[arm]
            changes = group["changes"]
            observed = audit["results"][view][arm]
            for k in ("solo", "team"):
                row = group[k]
                check_rows(row, [x[k] for x in group["blocks"]])
                require(observed["counts"][k].items() <= row.items(), "Audit count")
                rows[k + "/" + arm] = row
            for key, add, sub in (
                ("correct", "recovered", "lost"),
                ("wrong", "errors_introduced", "errors_prevented"),
            ):
                effect = observed["effects"]
                delta = group["team"][key] - group["solo"][key]
                require(
                    delta
                    == changes[add] - changes[sub]
                    == effect["gained_" + key]
                    - effect["lost_" + key]
                    - effect["veto_" + key],
                    "Changes",
                )
        for mode, base in (("shuffle", "solo"), ("quota", "team")):
            row = controls[view][mode]
            check_rows(row, row["blocks"])
            require(
                controls[view][base] == arms["e5-small"][base]
                and row["proposals"] == arms["e5-small"][base]["proposals"]
                and row["controls"] == 2 * row["batches"],
                "Size control",
            )
        views[view] = grid(rows)
    return {
        "adapter": digest(Path(__file__)),
        "sources": {k: digest(HERE / "results" / (k + ".json")) for k in FILES},
        "results": views,
        "scope": "Retrospective loss sensitivity across four observed proposal and verification methods plus deferral. No inference pricing or deployment decision. Controls excluded from ranking. Dependent views.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
