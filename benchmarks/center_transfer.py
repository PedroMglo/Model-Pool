"""Prospective test of the previously strongest single encoder on unseen catalogs."""

import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import audited_score
import priced_validation as previous
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from squad_context import read

from model_pool_mcp.qualification import seal

trial = previous.trial
PLAN = HERE / "center-transfer-plan.json"
ROOT = previous.old.ROOT.parent / "centertransfer"
WORK = ROOT / "predictions"
PRIOR = (*previous.PREVIOUS, (previous.PLAN, previous.ROOT / "inputs"))
APPS = ["grub", "system-config-printer", "gweather-locations"]
PRIMARY = "e5-small-centered"
CONSUMER = "catalog-transfer"


def inventory():
    with patch.multiple(previous.old, APPS=APPS, ROOT=ROOT, PRIOR=PRIOR):
        spec, rows, cases = previous.old.inventory()
    require(len(cases) == 12 and len(spec) == 3, "Wrong population")
    return spec, rows, cases


def pin():
    verify()
    ref = read(previous.PLAN)
    programs = ref["programs"]
    require(
        all(digest(HERE / k) == v for k, v in programs.items()),
        "Prior programs changed",
    )
    require(os.getenv("MODEL_POOL_CONSUMER") == CONSUMER, "Consumer")
    install = HERE / "results/delivery-runtimecheck.json"
    wheel = ROOT.parent / "rebuilt-runtimecheck/model_pool_mcp-0.5.1-py3-none-any.whl"
    trial.prior.check_install(wheel, read(install)["archive"])
    with trial.bitext.store(trial.bitext.ENCODERS):
        for name in trial.bitext.ENCODERS:
            item = trial.bitext.verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == ref["models"][name],
                "Model drift",
            )
        engine = trial.bitext.fingerprint()
    spec, _, cases = inventory()
    settings = {
        "views": trial.VIEWS,
        "arms": trial.ARMS,
        "jobs": trial.JOBS,
        "case_seconds": trial.prior.LIMIT,
        "policy": trial.bitext.POLICY,
        "requests": {name: trial.prior.config(name) for name in trial.ARMS},
        "prompts": trial.bitext.PROMPTS,
        "parity": list(trial.PARITY),
        "denials": [list(x) for x in trial.DENIALS],
    }
    require(all(ref[k] == v for k, v in settings.items()), "Changed controls")
    require(sum(len(read(p)["sources"]) for p, _ in PRIOR) == 51, "History")
    return {
        **settings,
        "protocol": LOCK,
        "network": network(),
        "consumer": CONSUMER,
        "engine": engine,
        "wheel": digest(wheel),
        "hardware": seal(
            [
                next(
                    x
                    for x in Path("/proc/cpuinfo").read_text().splitlines()
                    if x.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "models": ref["models"],
        "sources": spec,
        "partition": seal(cases),
        "programs": programs
        | {
            k: digest(HERE / k)
            for k in (
                "center_transfer.py",
                "priced-validation-plan.json",
                "results/priced-pairs.json",
                "results/delivery-runtimecheck.json",
                "retrieval_diagnostic.py",
            )
        },
        "primary": PRIMARY,
        "design": "Three new installed applications. Remove text overlap with 51 prior catalogs on either side. Use the same hash selection, price and requests as priced-validation. Two 80-source blocks per application. Full target lists and paired replacement of 16 targets per block. Distinct PT and EN instructions. Match one-to-one ground truth by hidden catalog keys after sealing every arm. One attempt. No tuning.",
        "criterion": "E5 centered was strongest after opening the prior results. Require 98% precision, 50% source coverage, loss per source <=0.50 and strictly lower loss than every one of eight model alternatives, lexical and abstain-all on both views of EACH application. Wrong costs ten, withholding an available link costs one. Require every preview, denial, parity and trace check. Report latency, memory, loads, missed links and the marginal contributions of each model. Primary views are complete. Partial views can veto but never count as independent. No automatic promotion.",
        "limits": "Short EN to PT messages. Same source format and language as previous trials. Only two requests per application per method per view. Concurrent jobs may affect timing. Network namespace and Python event observer. Privacy checks limited to private markers and grants. No new weights or release.",
    }


def context():
    return patch.multiple(
        trial,
        ROOT=ROOT,
        WORK=WORK,
        PLAN=PLAN,
        APPS=APPS,
        inventory=inventory,
        pin=pin,
        validate=previous.validate,
    )


if __name__ == "__main__":
    (action,) = sys.argv[1:]
    if action == "plan":
        trial.save(PLAN, pin())
    elif action == "run":
        with context():
            trial.run()
    elif action == "score":
        with context():
            result = audited_score.report()
        print(json.dumps(result, indent=2, sort_keys=True, allow_nan=False))
    else:
        raise SystemExit(2)
