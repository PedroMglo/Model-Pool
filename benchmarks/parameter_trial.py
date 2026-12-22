"""Evaluate signature checks against independent encoders under equal limits."""

import asyncio
import os
import sys
import time
from collections import Counter

import link_trial
import orphan_trial as old
import symbol_inventory
from check import HERE, LOCK, digest, require, verify
from horizon_trial import save
from parameter_inventory import PACKAGES, ROOT, TRACKS

from examples.parameter_review import review, support
from model_pool_mcp.qualification import seal

PLAN = HERE / "parameter-plan.json"
REPORT = HERE / "results/parameter.json"
ARMS = [*old.ARMS, "signature", "checked"]
WHEEL = ROOT.parent / "rebuilt-avtext" / old.WHEEL.name
SHA = "b2046e839f52782f7c3ad695ec5207e14d9260f65e277cbaa16f037316c46db0"


def pin():
    verify()
    prior = old.read(link_trial.PLAN)
    manifest = old.read(ROOT / "inventory.json")
    tasks = old.read(ROOT / "tasks.json")
    require(
        set(tasks) == set(manifest) == set(PACKAGES)
        and all(seal(tasks[p]) == manifest[p]["order"] for p in tasks)
        and not set(tasks).intersection(
            prior["packages"] + old.read(old.PLAN)["packages"]
        )
        and os.environ["MODEL_POOL_CONSUMER"] == "signature-links",
        "Inputs",
    )
    for cap, (name, rev) in prior["models"].items():
        state = old.verify_artifacts(name)
        require(
            state["status"] == "ok"
            and old.MODELS[cap] == name
            and state["revision"] == rev,
            "Encoder",
        )
    files = {
        **prior["files"],
        **{
            k: digest(HERE / k)
            for k in (
                "parameter_trial.py",
                "parameter_inventory.py",
                "parameter_score.py",
                "../examples/parameter_review.py",
            )
        },
    }
    require(all(digest(HERE / k) == h for k, h in files.items()), "Helper drift")
    return {
        "protocol": LOCK,
        "dataset": manifest,
        "inputs": digest(ROOT / "tasks.json"),
        "key_commitment": digest(ROOT / "key.json"),
        "policy": old.POLICY,
        "arm_seconds": old.DEADLINE,
        "max_steps_per_arm": 12,
        "case_seconds": old.CASE,
        "models": prior["models"],
        "arms": ARMS,
        "tracks": list(TRACKS),
        "packages": list(PACKAGES),
        "files": files,
        "engine": old.fingerprint(),
        "consumer": "signature-links",
        "wheel": SHA,
        "installed_files": old.check_install(WHEEL, SHA),
        "network": old.network(),
        "hardware": symbol_inventory.receipt()["hardware"],
        "python": sys.version.split()[0],
        "versions": {k: old.version(k) for k in prior["versions"]},
        "previous": digest(link_trial.PLAN),
        "scope": "Diagnostic, four previously unscored distributions in this series. 48 summaries, 48 code snippets per library. Complete and fixed-size decoys replacing twelve targets. Same underlying summaries. Derive named parameters only from detached documentation and parse candidate signatures without execution. Only raw summaries reach the query encoders. No promotion or edits to code under review.",
        "design": "Recompute BM25, E5, Jina and systematic agreement as before. Add signature-only unique inclusion without competition and checked Jina. For checked Jina reject contradictions, allow unique unopposed structural support, escalate remaining proposals to full E5 and retain only agreements. No second call if none remain. Alternate checked order, rotate four controls, confirm parity of matrices across structured calls and bilingual requests. Report ablations on saved proposals separately. Seal before joining.",
        "measure": "Correct minus ten times wrong, zero for review. Report coverage over all 48 and precision on suggestions. Require >=98% precision and >=50% coverage for every library and scenario. Require greater utility per scenario than every individual and deterministic control and at least systematic agreement utility at lower total time. Stop this variant on any miss. Report omissions, avoided and introduced errors, wall time including previews and count of inferences. No independent-origin claim.",
    }


async def case(client, task, track, index, plan):
    docs, names, codes = task["docs"], task["names"], task["codes"][track]
    start = time.monotonic()
    _, unique = support(names, codes)
    simple = {"wall": time.monotonic() - start, "encoders": {}}

    async def checked():
        tick = time.monotonic()
        encoders = {}

        async def encode(cap):
            require(cap not in encoders, "Retry")
            matrix, encoders[cap] = await old.encode(
                client, "checked", cap, docs, codes, index, plan["models"]
            )
            return matrix

        result = await review(encode, names, codes, tick + old.DEADLINE)
        return result, {"wall": time.monotonic() - tick, "encoders": encoders}

    if index % 2 == 0:
        result, details = await checked()
    base = await link_trial.controls(client, docs, codes, track, index, plan, start)
    if index % 2:
        result, details = await checked()
    for cap, stats in details["encoders"].items():
        require(
            stats["matrix"] == base["runs"][cap]["encoders"][cap]["matrix"],
            "Recomputation mismatch",
        )
    links = {arm: base["links"][arm] for arm in old.ARMS}
    links.update(
        signature=sorted(unique.items()), checked=sorted(result.pop("links").items())
    )
    runs = {**base["runs"], "signature": simple, "checked": details}
    return {
        "elapsed": time.monotonic() - start,
        "runs": runs,
        "links": links,
        "audit": result,
        "first": index % 2 == 0,
    }


async def run():
    spec = pin()
    events = ROOT / "events"
    require(
        spec == old.read(PLAN) and not events.exists(), "Plan or existing predictions"
    )
    tasks = old.read(ROOT / "tasks.json")
    files = {}
    with old.observe(events):
        async with old.connect(
            {}, [str(HERE.parent), "parameter_private_marker"]
        ) as client:
            for i, pkg in enumerate(PACKAGES):
                for j, track in enumerate(TRACKS if i % 2 == 0 else TRACKS[::-1]):
                    label = pkg + "-" + track
                    async with asyncio.timeout(old.CASE):
                        data = await case(client, tasks[pkg], track, 2 * i + j, spec)
                    path = ROOT / (label + ".json")
                    save(path, data)
                    files[label] = digest(path)
                    print(label, flush=True)
    require(spec == pin(), "Drift")
    save(
        ROOT / "commit.json",
        {
            "plan": digest(PLAN),
            "events": Counter(events.read_text().splitlines()),
            "files": files,
        },
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, pin())
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(run())
