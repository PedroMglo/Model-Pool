"""Direct MCP evaluation of the experimental bidirectional margin guard."""

import json
import os
import sys
from unittest.mock import patch

import overlap_trial as trial
from check import HERE, digest, require

from model_pool_mcp.alignment_policy import selection

PLAN = HERE / "certainty-plan.json"
ROOT = trial.ROOT.parent / "certainty"
WORK = ROOT / "predictions"
PRIOR = (*trial.PRIOR, (trial.PLAN, trial.ROOT / "inputs"))
NAMES = ["gnome-tweaks", "cpio", "ktextwidgets6"]
ARMS = [*trial.ARMS, "margin"]
BASE = trial.freeze
MEASURE = trial.measure
SUMMARY = trial.summarize
VALIDATE = trial.validate
POLICY = selection(10, "margin")


def freeze():
    pin = BASE()
    for path in (
        "certainty_dev.py",
        "certainty_trial.py",
        "overlap-plan.json",
        "results/certainty-dev.json",
    ):
        pin["helpers"][path] = digest(HERE / path)
    require(
        pin["helpers"]["results/certainty-dev.json"] == POLICY["guard"]["calibration"],
        "Calibration",
    )
    pin["engines"]["margin"] = pin["engines"]["adaptive"]
    pin["configurations"]["margin"] = pin["policy"]
    pin["margin"] = POLICY
    pin["method"] = (
        pin["method"].replace("eighteen", "twenty-one")
        + " Also run margin directly, using primary bidirectional margin >= 0.01 OR secondary local contrast >= 0.12 after the overlap check. Validate support and competition diagnostics. Compare to guarded on the very same blocks. Require >=98% precision with decisions in every partial group and zero links on disjoint. Report all losses at price 10, including regressions. No promotion on a pooled gain alone."
    )
    pin["audit"] += (
        " The margin arm uses the identical four denial controls and parity checks as guarded."
    )
    return pin


def validate(out, left, right, arm, names):
    row = VALIDATE(out, left, right, arm, names)
    if "support" in row:
        support = row["support"]
        proof = support["separation"]
        require(
            [[v["source_index"], v["target_index"]] for v in proof] == row["links"]
            and all(
                v["primary_margin"] >= 0.01 or v["secondary_contrast"] >= 0.12
                for v in proof
            )
            and 0 <= support["margin_rejected"] <= support["rejected"],
            "Margin evidence",
        )
        # No individual scores or links in the public report.
        row["support"] = {k: v for k, v in support.items() if k != "separation"}
    return row


def with_margin(req):
    require(req["inputs"]["alignment_guard"] == "overlap", "Wrong control arm")
    return {**req, "inputs": {**req["inputs"], "alignment_guard": "margin"}}


async def measure(client, home, arm, left, right, audit, private):
    if arm != "margin":
        return await MEASURE(client, home, arm, left, right, audit, private)

    class MarginClient:
        async def tool(self, tool, **args):
            if tool == "ask":
                return await client.tool(tool, **with_margin(args))
            return await client.tool(tool, request=with_margin(args["request"]))

    def cli(req):
        return trial_cli(with_margin(req))

    trial_cli = trial.cli
    with patch.multiple(trial, GUARD=POLICY, validate=validate, cli=cli):
        return await MEASURE(
            MarginClient(), home, "guarded", left, right, audit, private
        )


def summarize(left, right, records):
    result = SUMMARY(left, right, records)
    first, second = (records[k] for k in ("guarded", "margin"))
    result["margin_effect"] = None
    if not first.get("error") and not second.get("error"):
        old, new = (set(map(tuple, r["links"])) for r in (first, second))
        require(new <= old, "Introduced link")
        removed = old - new
        if new:
            require(second["support"]["margin_rejected"] == len(removed), "Counts")
        methods = result["methods"]
        result["margin_effect"] = {
            "withheld": len(removed),
            "lost_correct": sum(left[i] == right[j] for i, j in removed),
            "avoided_wrong": sum(left[i] != right[j] for i, j in removed),
            "avoided_on_missing": sum(left[i] not in right for i, j in removed),
            "loss_change": methods["margin"]["loss"] - methods["guarded"]["loss"],
        }
    return result


def setup():
    return patch.multiple(
        trial,
        ROOT=ROOT,
        WORK=WORK,
        PRIOR=PRIOR,
        NAMES=NAMES,
        ARMS=ARMS,
        PLAN=PLAN,
        freeze=freeze,
        measure=measure,
        summarize=summarize,
    )


if __name__ == "__main__":
    with (
        setup(),
        trial.bitext.store(trial.bitext.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
    ):
        mode = sys.argv[1]
        if mode == "run":
            trial.run(home, sys.argv[2])
        else:
            require(mode in ("plan", "score"), "Action")
            print(
                json.dumps(
                    freeze() if mode == "plan" else trial.score(),
                    indent=2,
                    allow_nan=False,
                )
            )
