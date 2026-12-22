"""Prospective cost-sensitive selection using three untouched application catalogs."""

import os
import sys
from pathlib import Path
from unittest.mock import patch

import audited_pairs as trial
import audited_selection
import stress_choice
from check import HERE, digest, require, verify
from squad_context import read

from model_pool_mcp.qualification import seal
from model_pool_mcp.tradeoff import TradeoffLimits, tradeoff

PLAN = HERE / "priced-pairs-plan.json"
ROOT = trial.ROOT.parent / "pricedreview"
WORK = ROOT / "predictions"
PRIOR = (
    *trial.prior.PRIOR,
    (trial.prior.PLAN, trial.prior.ROOT / "inputs"),
    (trial.PLAN, trial.ROOT / "inputs"),
)
APPS = ["appstream", "virt-manager", "gsettings-desktop-schemas"]
WHEEL = (
    HERE.parent
    / "artifacts/benchmarks/offline-full-uqnmlvga/wheels/model_pool_mcp-0.5.1-py3-none-any.whl"
)
SHA = "b3ba2a92af59f2feba2d36eb944b44c389e1c2062b85ef5d7cd46f6ce970633b"
HISTORY = trial.PLAN
SINGLE = "paraphrase-minilm-centered"
TEAM = "assignment"


def inventory():
    with patch.multiple(
        trial.prior.prior, ROOT=ROOT, APPS=APPS, VIEWS=trial.VIEWS, PRIOR=PRIOR
    ):
        return trial.prior.prior.inventory()


def choices():
    rows, _ = audited_selection.inputs()
    profiles = {}
    for seconds in (6, 15):
        for price in (1000, 5000):
            limits = {
                **audited_selection.LIMITS,
                "mean_loss_metric": "loss_per_source_10",
                "max_p95_ms": seconds * 1000,
                "ms_per_loss_unit": price,
            }
            decision = stress_choice.invoke("--tradeoff", [r.key for r in rows], limits)
            require(
                decision == tradeoff(rows, TradeoffLimits(**limits))
                and decision["fastest_choice"] == SINGLE
                and decision["choice"]
                == (TEAM if seconds == 15 and price == 5000 else SINGLE)
                and not decision["promotion"],
                "Training choice drift",
            )
            profiles[f"{seconds}s-{price}ms"] = decision
    return profiles


def pin():
    verify()
    ref = read(HISTORY)
    require(os.getenv("MODEL_POOL_CONSUMER") == ref["consumer"], "Consumer")
    trial.prior.check_install(WHEEL, SHA)
    with trial.bitext.store(trial.bitext.ENCODERS):
        for name in trial.bitext.ENCODERS:
            item = trial.bitext.verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == ref["models"][name],
                "Model",
            )
        engine = trial.bitext.fingerprint()
    hardware = seal(
        [
            next(
                x
                for x in Path("/proc/cpuinfo").read_text().splitlines()
                if x.startswith("model name")
            ),
            Path("/proc/meminfo").read_text().splitlines()[0],
            sorted(os.sched_getaffinity(0)),
        ]
    )
    require(
        hardware == ref["hardware"]
        and trial.network() == ref["network"]
        and {k: trial.prior.config(k) for k in trial.ARMS} == ref["requests"]
        and all(digest(HERE / k) == v for k, v in ref["programs"].items()),
        "Environment",
    )
    programs = dict(ref["programs"])
    for k in (
        "priced_pairs.py",
        HISTORY.name,
        "audited_records.py",
        "audited_selection.py",
        "audited_score.py",
        "results/audited-pairs.json",
        "choice_records.py",
        "stress_choice.py",
        "choice_transfer_score.py",
    ):
        programs[k] = digest(HERE / k)
    sources, _, cases = inventory()
    require(len(cases) == 12 and len(sources) == 3, "Population")
    return {
        **ref,
        "engine": engine,
        "wheel": SHA,
        "programs": programs,
        "sources": sources,
        "partition": seal(cases),
        "profiles": choices(),
        "design": "Same bilingual ask harness and nine model options plus lexical control. Fresh appstream, virt-manager and gsettings-desktop-schemas. Exclude either side seen across the previous 45 catalogs. Two blocks of 80 per origin, complete and paired replacement of 16 targets. No fitting, changes or retries. Monitor all model calls. Compare all fixed alternatives.",
        "criterion": "Train --tradeoff only on the previous three applications. Freeze p95 ceilings 6 and 15 seconds (post-run eligibility on each pair of requests, not execution timeouts), value each saved unit of loss at 1000 or 5000 ms, error 10, omission of an available translation 1. Each choice must meet precision >=98%, coverage >=50%, loss <=0.50 per source, p95 and full audit on each application in both views. Primary question: at 15s and 5000ms, does assignment improve on centered MiniLM without greater loss or negative net benefit on any application or view and with positive net benefit on complete lists? Also compare all controls. No promotion.",
        "limits": ref["limits"]
        + " Training measurements use the earlier build. Compare code separately. Values and deadlines are illustrative and informed by training measurements, not user commitments.",
    }


def context():
    return patch.multiple(
        trial, ROOT=ROOT, WORK=WORK, PLAN=PLAN, APPS=APPS, inventory=inventory, pin=pin
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        trial.save(PLAN, pin())
    elif sys.argv[1:] == ["run"]:
        with context():
            trial.run()
    else:
        raise SystemExit(2)
