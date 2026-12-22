"""Run a real conditional second opinion on unseen libraries and decoys."""

import asyncio
import os
import sys
import time
from collections import Counter

import orphan_trial as old
import symbol_inventory
from check import HERE, LOCK, digest, require, verify
from link_inventory import ROOT, TRACKS, inventory

from examples.selective_links import TRIGGER, selective
from model_pool_mcp.qualification import seal

PLAN = HERE / "link-policy-plan.json"
RESULT = HERE / "results/link-policy.json"
ARMS = old.ARMS + ["adaptive"]


def plan(manifest, tasks, key):
    verify()
    prior = old.read(old.PLAN)
    require(
        manifest == old.read(ROOT / "inventory.json")
        and len(tasks) == 6
        and os.getenv("MODEL_POOL_CONSUMER") == "link-policy"
        and prior["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in prior["files"].items()),
        "Inventory or prior experiment",
    )
    for cap, (name, rev) in prior["models"].items():
        state = old.verify_artifacts(name)
        require(
            state["status"] == "ok"
            and old.MODELS[cap] == name
            and state["revision"] == rev,
            "Model change",
        )
    return {
        "protocol": LOCK,
        "dataset": manifest,
        "order": {k: seal(v) for k, v in tasks.items()},
        "key_commitment": seal(key),
        "packages": list(tasks),
        "policy": old.POLICY,
        "arm_seconds": old.DEADLINE,
        "case_seconds": old.CASE,
        "max_steps_per_arm": 12,
        "models": prior["models"],
        "arms": ARMS,
        "tracks": list(TRACKS),
        "engine": old.fingerprint(),
        "consumer": "link-policy",
        "wheel": old.SHA,
        "installed_files": old.check_install(old.WHEEL, old.SHA),
        "versions": {k: old.version(k) for k in prior["versions"]},
        "python": sys.version.split()[0],
        "network": old.network(),
        "hardware": symbol_inventory.receipt()["hardware"],
        "previous": digest(old.PLAN),
        "simulation": digest(old.REPORT),
        "trigger": TRIGGER,
        "files": {
            **prior["files"],
            **{
                k: digest(HERE / k)
                for k in (
                    "link_trial.py",
                    "link_inventory.py",
                    "link_score.py",
                    "../examples/selective_links.py",
                )
            },
        },
        "scope": "Supplement only. Apply previous static eligibility filters. Deduplicate after all original package candidates, exclude overlap with previous API blocks. First six packages with 60 pairs. Independently hashed ordering. 48 descriptions. Remove twelve fragments by position for missing and replace them with 12 from the same package for decoys. Same underlying descriptions across tracks. Treat related packages cautiously. No automatic edits.",
        "design": "Each arm recomputes all inputs. Sparse BM25, E5 and Jina with the original reciprocal global assignment gate. Full agreement vs adaptive. Run Jina first for adaptive, request E5 only with fewer than 36 proposals. The threshold is frozen from a simulation on the original six packages. Alternate adaptive before/after rotating controls. Structured calls on singles and adaptive, PT and EN ask on both full team members, CLI parity on first complete batches, exclusions on both encoders in every case. Require the exact same score matrix per encoder across calls. No extra inference on abstention or after scoring. Seal all predictions before joining.",
        "measure": "Primary utility +1 per correct proposal, -10 per mistake, zero for review. Compare adaptive vs all four arms by package and condition via paired changes, two-sided exact sign on non-ties. Count avoided, new, shared and missed links. Coverage over all 48. Precision on proposals. Record actual arm wall cost including preview, first and repeated requests, server and worker RSS, number of loads. CPU locally under variable load. Require at least 98% precision and 50% coverage per package and condition, positive aggregate utility gains vs singles and lexical per condition and no loss vs full team at lower total time, before further evaluation. No promotion.",
    }


async def run_case(client, docs, codes, track, index, pin, start):
    async def conditional():
        tick = time.monotonic()
        encoders = {}

        async def encode(cap):
            require(cap not in encoders, "Unplanned retry")
            matrix, measures = await old.encode(
                client, "adaptive", cap, docs, codes, index, pin["models"]
            )
            encoders[cap] = measures
            return matrix

        result = await selective(encode, tick + old.DEADLINE)
        duration = time.monotonic() - tick
        require(duration < old.DEADLINE, "Deadline")
        return result, {"wall": duration, "encoders": encoders}

    if index % 2 == 0:
        result, details = await conditional()
    # The visible snippets have been selected before the trial. Preserve that order.
    base = await controls(client, docs, codes, track, index, pin, start)
    if index % 2:
        result, details = await conditional()
    require(
        sorted(result["links"].items()) == base["links"]["adaptive"]
        and result["primary"] == len(base["links"]["embed_code"])
        and result["escalated"] is ("embed" in details["encoders"]),
        "Branch drift",
    )
    for cap, stats in details["encoders"].items():
        require(
            stats["matrix"] == base["runs"][cap]["encoders"][cap]["matrix"],
            "Recomputation mismatch",
        )
    base["runs"]["adaptive"] = details
    base["links"]["adaptive"] = sorted(result["links"].items())
    base["conditional_first"] = index % 2 == 0
    base["elapsed"] = time.monotonic() - start
    require(base["elapsed"] < old.CASE, "Case timeout")
    return base


async def controls(client, docs, codes, track, index, pin, start):
    from unittest.mock import patch

    with patch.object(old, "visible", return_value=list(range(len(codes)))):
        return await old.case(client, docs, codes, track, index, pin, start)


async def run():
    start = time.monotonic()
    manifest, tasks, key = inventory()
    pin = plan(manifest, tasks, key)
    require(pin == old.read(PLAN), "Plan mismatch")
    del key
    events = ROOT / "events"
    require(not events.exists(), "Existing campaign")
    hashes = {}
    escalations = 0
    with old.observe(events):
        async with old.connect(
            {}, [str(HERE.parent), "link_policy_private_marker"]
        ) as client:
            for i, (name, (docs, sources)) in enumerate(tasks.items()):
                for j, track in enumerate(TRACKS):
                    label = name + "-" + track
                    async with asyncio.timeout(old.CASE):
                        data = await run_case(
                            client, docs, sources[track], track, 3 * i + j, pin, start
                        )
                    escalations += int("embed" in data["runs"]["adaptive"]["encoders"])
                    path = ROOT / (label + ".json")
                    old.save(path, data)
                    hashes[label] = digest(path)
                    print(label, flush=True)
                    start = time.monotonic()
    counts = Counter(events.read_text().splitlines())
    cli = 2 * len(tasks)
    expected = {
        "cli": cli,
        "server": 1,
        "worker": cli + 30 * len(hashes) + 6 * escalations,
    }
    require(
        counts == {**expected, "started": sum(expected.values())},
        "Unexpected observer event",
    )
    require(pin == plan(*inventory()), "Environment drift")
    old.save(
        ROOT / "commit.json",
        {"plan": digest(PLAN), "files": hashes, "events": dict(counts)},
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        old.save(PLAN, plan(*inventory()))
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(run())
