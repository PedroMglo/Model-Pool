"""Freeze and observe residual alignment on unseen applications over offline MCP."""

import os
import sys
import time
from unittest.mock import patch

import priced_validation
import reciprocal_trial as grouping
import reciprocal_vectors as vectors
import session_timing as history
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from examples.centered_review import recover
from model_pool_mcp.qualification import seal

trial = priced_validation.trial
bitext = trial.bitext
ROOT = trial.ROOT.parent / "linkreview"
WORK = ROOT / "predictions"
PLAN = HERE / "recovery-plan.json"
DEV = HERE / "results/recovery-dev.json"
ENGINE = HERE / "results/source-inspection.json"
WHEEL = ROOT.parent / "inspection/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
APPS = ["xkeyboard-config", "nm-applet", "gnome-settings-daemon"]
HISTORY = (*history.HISTORY, (history.PLAN, history.ROOT / "inputs"))
BASE, PEER = "e5-small-centered", "paraphrase-minilm-centered"
JOBS = 3
ORIGINAL = trial.batch


def inventory():
    with (
        patch.multiple(vectors, ROOT=ROOT, APPS=APPS, BLOCKS=2, PRIOR=HISTORY),
        patch.object(grouping, "VIEWS", trial.VIEWS),
    ):
        spec, rows = vectors.inventory()
        cases = list(grouping.groups(rows))
    require(len(cases) == 12 and len(spec) == 3, "Population")
    return spec, rows, cases


def pin():
    verify()
    consumer = os.environ["MODEL_POOL_CONSUMER"]
    require(consumer == "link-review", "Consumer")
    wheel = read(ENGINE)["wheel"]
    check_install(WHEEL, wheel)
    calibration = read(DEV)
    require(
        calibration["minimum"] == 0.45
        and all(digest(HERE / k) == v for k, v in calibration["programs"].items()),
        "Calibration",
    )
    sources, _, cases = inventory()
    with bitext.store(bitext.ENCODERS):
        for name in bitext.ENCODERS:
            item = bitext.verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == bitext.PINS[name],
                "Weights",
            )
        engine = bitext.fingerprint()
    files = (
        set(read(trial.PLAN)["programs"])
        | set(calibration["programs"])
        | {p.name for p, _ in HISTORY}
        | {
            "priced_validation.py",
            "priced_pairs.py",
            "session_timing.py",
            "recovery_trial.py",
            "../examples/centered_review.py",
        }
    )
    return {
        "protocol": LOCK,
        "consumer": consumer,
        "engine": engine,
        "wheel": wheel,
        "network": network(),
        "sources": sources,
        "partition": seal(cases),
        "jobs": JOBS,
        "arms": trial.ARMS,
        "views": trial.VIEWS,
        "policy": bitext.POLICY,
        "case_seconds": trial.prior.LIMIT,
        "requests": {name: trial.prior.config(name) for name in trial.ARMS},
        "prompts": bitext.PROMPTS,
        "denials": [list(x) for x in trial.DENIALS],
        "parity": [BASE, PEER],
        "programs": {k: digest(HERE / k) for k in sorted(files)},
        "models": {k: bitext.PINS[k] for k in bitext.ENCODERS},
        "history": sum(len(read(p)["sources"]) for p, _ in HISTORY),
        "development": digest(DEV),
        "minimum": calibration["minimum"],
        "design": "Supplement only. Exclude both languages from previous catalogs. Two independent blocks of 80 per app, EN to PT with PT then EN instructions. Repeat with 16 target replacements as paired stress. Rotate nine methods with preview, denials, evidence and parity checks. Apply consumer to the two centered outputs before revealing labels. Allow only unoccupied endpoints on a supported primary and separation >=0.45 in the original reviewer output. Compare a second consumer with no extra gap filter. Charge both calls when requested, even on refusal. No retries or tuning.",
        "decision": "Loss = 10 per wrong plus one per omitted available source. Require fewer loss units than each direct method, unfiltered recovery, lexical and defer, precision >=98%, coverage >=50%, loss <=0.50 per source and zero new wrong links in each application on complete and partial separately. Report both views separately. No promotion.",
        "limits": "Replayed sequential call costs plus composition, without preview or parity. Worker peak excludes client. Concurrent cases. Private marker checks on wire and stderr, namespace and Python events only. No critical decisions or independent verification.",
    }


def validate(out, pre, arm, left, right, lang):
    row = priced_validation.validate(out, pre, arm, left, right, lang)
    if arm in (BASE, PEER):
        hits = out.get("result", {}).get("alignments", []) if row["links"] else []
        gaps = {
            (h["source"]["line"] - 1, h["target"]["line"] - 1): h["centering"][
                "separation"
            ]
            for h in hits
        }
        row["gaps"] = [gaps[tuple(p)] for p in row["links"]]
    return row


def compose(outputs, minimum):
    start = time.monotonic()
    used = [BASE]

    def reviewer():
        used.append(PEER)
        row = outputs[PEER]
        return [(i, j, g) for (i, j), g in zip(row["links"], row["gaps"], strict=True)]

    links = recover((80, 80), outputs[BASE]["links"], reviewer, minimum=minimum)
    charge = {
        k: sum(outputs[m][k] for m in used) for k in ("steps", "seconds", "loads")
    }
    charge["seconds"] += time.monotonic() - start
    require(
        charge["steps"] <= bitext.POLICY["max_steps"]
        and charge["seconds"] <= bitext.POLICY["max_seconds"],
        "Combined budget",
    )
    return {
        **charge,
        "peak": max(outputs[m]["peak"] for m in used),
        "links": links,
        "parents": [outputs[m]["trace"] for m in used],
    }


async def batch(*args):
    data = await ORIGINAL(*args)
    outputs = data["outputs"]
    outputs["review"] = compose(outputs, read(PLAN)["minimum"])
    outputs["unfiltered"] = compose(outputs, 0)
    outputs["defer"] = {"links": []}
    return data


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        save(PLAN, pin())
    elif sys.argv[1:] == ["run"]:
        with patch.multiple(
            trial,
            WORK=WORK,
            PLAN=PLAN,
            JOBS=JOBS,
            PARITY=(BASE, PEER),
            inventory=inventory,
            pin=pin,
            batch=batch,
            validate=validate,
        ):
            trial.run()
    else:
        raise SystemExit(2)
