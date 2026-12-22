"""Confirm frozen choices on other applications with traced abstentions."""

import sys
from unittest.mock import patch

import priced_pairs as old
from check import HERE, digest, require

from model_pool_mcp.qualification import seal

trial = old.trial
PLAN = HERE / "priced-validation-plan.json"
ROOT = old.ROOT / "fresh"
WORK = ROOT / "predictions"
APPS = ["glib20", "fwupd", "pulseaudio"]
PREVIOUS = (*old.PRIOR, (old.PLAN, old.ROOT / "inputs"))
INTERRUPTED = HERE / "priced-interruption.json"
ORIGINAL = trial.validate


def inventory():
    with patch.multiple(old, APPS=APPS, ROOT=ROOT, PRIOR=PREVIOUS):
        return old.inventory()


def pin():
    failed = old.read(INTERRUPTED)
    require(
        failed["plan"] == digest(old.PLAN)
        and all(digest(old.ROOT / k) == v for k, v in failed["files"].items()),
        "Interrupted run",
    )
    base = old.pin()
    require(base == old.read(old.PLAN), "Frozen decisions")
    spec, _, cases = inventory()
    return {
        **base,
        "sources": spec,
        "partition": seal(cases),
        "programs": base["programs"]
        | {
            k: digest(HERE / k)
            for k in ("priced_validation.py", old.PLAN.name, INTERRUPTED.name)
        },
        "design": "Independent applications glib20, fwupd and pulseaudio. Exclude both languages from 48 earlier catalogs. Keep both proposed methods, prices, limits, controls and endpoint from the interrupted run. Identical 80-line bilingual ask blocks and paired replacement of 16 targets. Require charged alignment and encoding steps on traced abstentions, no result or evidence, count all eligible omissions. No retries. Interrupted study is separate.",
    }


def validate(out, pre, arm, left, right, lang):
    if out.get("status") != "abstain":
        return ORIGINAL(out, pre, arm, left, right, lang)
    # The failure path intentionally withholds the plan and all partial evidence.
    failure = out["failure_trace"]
    execution = out["execution"]
    loads = execution["models_loaded"]
    require(
        failure["phase"] == "execution"
        and not out.get("result_evidence")
        and loads in (2, 4)
        and len(left) == len(right) == 80
        and failure["charged_steps"] == ["align"] + ["embed"] * (loads * 5),
        "Unproven alignment refusal",
    )
    names = [
        k
        for k in trial.bitext.ENCODERS
        if k not in trial.prior.config(arm)["policy"].get("exclude_models", [])
    ]
    row = trial.prior.prior.overlap_trial.validate(
        out, left, right, "guarded" if arm.endswith("-centered") else arm, names
    )
    return row | {"trace": seal(failure), "language": lang}


def context():
    return patch.multiple(
        trial,
        ROOT=ROOT,
        WORK=WORK,
        PLAN=PLAN,
        APPS=APPS,
        inventory=inventory,
        pin=pin,
        validate=validate,
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        trial.save(PLAN, pin())
    elif sys.argv[1:] == ["run"]:
        with context():
            trial.run()
    else:
        raise SystemExit(2)
