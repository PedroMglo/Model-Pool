"""Audit dry-run alignment costs against previously sealed real MCP executions."""

import json
import os
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import certainty_trial as study
from cascade_effect import predictions, read
from check import HERE, LOCK, digest, require
from disconnected_trial import network

from model_pool_mcp.contracts import Request
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import preview


def audit(refs, arm, row, pin):
    request = {
        "capabilities": ["align"],
        "file_refs": refs,
        "policy": pin["configurations"][arm],
    }
    mode = "reciprocal" if arm in pin["models"] else arm
    inputs = {"alignment_mode": mode, "alignment_overflow": "pool"}
    if arm in ("adaptive", "guarded", "margin"):
        inputs.update(alignment_mode="adaptive", alignment_error_cost=10)
        if arm != "adaptive":
            inputs["alignment_guard"] = pin[arm]["guard"]["name"]
    base = Request(**request, inputs=inputs)

    def inspect(req):
        pre = preview(req)
        require(
            pre["status"] == "preview"
            and not pre["execution"]["steps"]
            and not pre["execution"]["models_loaded"]
            and not pre.get("result")
            and not any(token in str(pre) for token in refs),
            "Dry run",
        )
        return pre["planning"]["cost_review"]

    cost = inspect(base)
    steps = cost["required_steps"]
    conditional = cost.get("alignment", {}).get("conditional_steps", 0)
    actual = row["steps"]
    tight = base.model_copy(
        update={"policy": base.policy.model_copy(update={"max_steps": actual - 1})}
    )
    limited = inspect(tight)
    return Counter(
        requests=1,
        actual=actual,
        mandatory=steps,
        conditional=conditional,
        matched=int(actual == steps + (conditional if row["loads"] == 4 else 0)),
        shortfall_detected=int(
            "step_budget" in limited["blockers"]
            or limited["remaining_steps"] < conditional
        ),
        observed_denial=int("step_budget" in limited["blockers"]),
        optional_review=int(bool(conditional)),
    )


def report(home):
    trial = study.trial
    path = HERE / "results/certainty.json"
    data = read(path)
    pin = read(study.PLAN)
    spec, items = trial.inventory()
    engine = fingerprint()
    require(
        pin == data["receipt"]
        and pin["protocol"] == LOCK
        and pin["sources"] == spec
        and data["seal"] == seal({k: digest(study.WORK / k / "seal") for k in items})
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items()),
        "Sealed execution",
    )
    totals = Counter()
    for name, rows in items.items():
        folder = study.WORK / name
        predictions(folder, study.PLAN)
        for tag, i, left, right in trial.groups(rows):
            refs = []
            try:
                for k, ids in enumerate((left, right)):
                    f = home / f"{k}.txt"
                    f.write_text("\n".join(rows[t][k] for t in ids))
                    refs.append(grant(f)["file_ref"])
                for arm in study.ARMS[1:]:
                    record = read(folder / f"{name}-{tag}-{i}-{arm}.json")
                    totals.update(audit(refs, arm, record, pin))
            finally:
                for token in refs:
                    revoke(token)
    require(fingerprint() == engine, "Engine drift")
    return {
        "protocol": LOCK,
        "source": digest(path),
        "adapter": digest(Path(__file__)),
        "engine": engine,
        "isolation": network(),
        "totals": totals,
        "scope": "Two in-process previews per sealed direct execution. Compare mandatory and exercised conditional batches to actual charges. Reduce budget to one below observed charges. Optional review may be skipped. No inference and no new quality measurement.",
    }


if __name__ == "__main__":
    with (
        study.setup(),
        study.trial.bitext.store(study.trial.bitext.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
    ):
        print(json.dumps(report(home), indent=2))
