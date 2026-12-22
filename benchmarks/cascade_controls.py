"""Separate robustness track for the sealed cross-application alignment trial."""

import asyncio
import json
import math
import os
import sys
import time
from pathlib import Path
from unittest.mock import patch

import bitext as prior
import cascade_trial as main
from check import HERE, LOCK, digest, require
from disconnected_trial import network
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

PLAN = HERE / "cascade-controls-plan.json"
WORK = main.ROOT / "controls"
FIRST, OTHER = prior.ENCODERS
ARMS = ("budget", "exclude_peer", "absent_peer", "exclude_primary")


def store(arm):
    return prior.store([FIRST] if arm == "absent_peer" else prior.ENCODERS)


def policy(arm, size):
    require(arm in ARMS and 1 <= size <= 128, "Control type or size")
    config = dict(prior.POLICY)
    if arm == "budget":
        config["max_steps"] = 1 + 2 * math.ceil(size / 16)
    elif arm != "absent_peer":
        config["exclude_models"] = [FIRST if arm == "exclude_primary" else OTHER]
    return config


def pin():
    network()
    require(os.getenv("MODEL_POOL_CONSUMER") == "cascade", "Consumer")
    with store("budget"):
        primary = main.freeze()
    require(primary == json.loads(main.PLAN.read_text()), "Main trial changed")
    with store("absent_peer"):
        info = verify_artifacts(FIRST)
        require(info["status"] == "ok" and info["revision"] == prior.PINS[FIRST], "E5")
        missing = fingerprint()
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "trial": digest(main.PLAN),
        "engine": primary["engines"]["cascade"],
        "absent_engine": missing,
        "arms": list(ARMS),
        "scope": "Robustness replay only. All batches of the sealed trial. One pass with each encoder excluded, a one-encoder step budget and a physically absent reviewer. Same case deadline, offline stdio. Also deny one mandatory step before any batch. No tuning or new qualification evidence.",
        "cost": "Compare against identical full cascade inputs. Charge setup, evaluation and every variant against the original block deadline. Count stage decisions, exclusive correct links, shared false positives and cost per net additional hit.",
    }


async def measure(client, home, arm, left, right):
    chosen = OTHER if arm == "exclude_primary" else FIRST
    refs = []
    try:
        for i, col in enumerate((left, right)):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(grant(path, ttl=prior.CASE_SECONDS)["file_ref"])
        req = {
            "capabilities": ["align"],
            "file_refs": refs,
            "inputs": {"alignment_overflow": "pool", "alignment_mode": "cascade"},
            "policy": policy(arm, len(left)),
        }
        preview = await client.tool("preview", request=req)
        steps = [s for s in preview["planning"]["graph"] if s["capability"] == "embed"]
        require(
            preview["status"] == "preview"
            and not preview["execution"]["steps"]
            and len(steps) == 4
            and all(s["provider"]["id"] == chosen for s in steps[:2]),
            "Primary",
        )
        reason = {"budget": "step_budget", "absent_peer": "model_unavailable"}.get(
            arm, "model_excluded"
        )
        if arm == "budget":
            require(
                all(s["provider"]["id"] == OTHER for s in steps[2:]), "Optional peer"
            )
        else:
            require(
                all(s["unavailable"] == reason for s in steps[2:]),
                "Expected reviewer rejection",
            )
        limit = policy("budget", len(left))["max_steps"]
        deprived = {**req, "policy": {**req["policy"], "max_steps": limit - 1}}
        refusal = await client.tool("analyze", request=deprived)
        require(
            refusal["error"]["code"] == "step_budget"
            and not refusal.get("result")
            and not refusal["failure_trace"]["worker_attempts"]
            and refusal["execution"]["models_loaded"] == 0
            and not refusal["execution"]["generative_calls"],
            "Early budget guard",
        )
        start = time.monotonic()
        out = await client.tool("analyze", request=req)
        seconds = time.monotonic() - start
        run = out["execution"]
        require(run["generative_calls"] == 0 and run["steps_used"] == limit, "Costs")
        if out["status"] == "abstain":
            require(
                out["error"]["code"] == "ambiguous_alignment" and not out.get("result"),
                "Unexpected failure",
            )
            return {"links": [], "seconds": seconds, "reason": "abstain"}
        require(out["status"] == "ok", "Failed control")
        result = out["result"]
        decision = result["review"]
        require(
            list(result["representations"]) == [chosen]
            and decision["primary"] == chosen
            and decision["reason"] in (reason, "all_anchored")
            and decision["added"] == decision["conflicts"] == 0
            and decision["initial"] == len(result["alignments"])
            and all(h["stage"] == "anchor" for h in result["alignments"]),
            "Unplanned second pass",
        )
        single = {
            **out,
            "result": {
                **result,
                "representation_id": result["representations"][chosen],
            },
        }
        row = prior.check(single, left, right, [chosen], "cascade")
        return {**row, "seconds": seconds, "reason": decision["reason"]}
    finally:
        for token in refs:
            revoke(token)


async def run():
    start = time.monotonic()
    frozen = pin()
    require(frozen == json.loads(PLAN.read_text()), "Pin")
    WORK.mkdir()
    _, items = main.inventory()
    hashes = {}
    overhead = time.monotonic() - start
    for arm in ARMS:
        before = time.monotonic()
        with (
            store(arm) as home,
            patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
            (home / "server.log").open("xb") as log,
        ):
            expected = frozen["absent_engine" if arm == "absent_peer" else "engine"]
            require(fingerprint() == expected, "Engine")
            private = [str(home), str(main.ROOT)]
            launch = asyncio.create_subprocess_exec

            async def logged(*args, spawn=launch, stream=log, **kwargs):
                return await spawn(*args, stderr=stream, **kwargs)

            with patch.object(asyncio, "create_subprocess_exec", logged):
                async with connect({}, private) as client:
                    overhead += time.monotonic() - before
                    for name, rows in items.items():
                        for idx, a, b in main.base.groups(rows):
                            begin = time.monotonic()
                            row = await measure(
                                client,
                                home,
                                arm,
                                [rows[k][0] for k in a],
                                [rows[k][1] for k in b],
                            )
                            row["elapsed"] = time.monotonic() - begin
                            path = WORK / f"{name}-{idx}-{arm}.json"
                            with path.open("x") as stream:
                                json.dump(row, stream, allow_nan=False)
                            hashes[path.name] = digest(path)
                            print(path.name, file=sys.stderr, flush=True)
            log.flush()
            require(
                not any(k in (home / "server.log").read_text() for k in private),
                "Server disclosure",
            )
            require(fingerprint() == expected, "Engine changed")
    require(pin() == frozen, "Drift")
    with (WORK / "seal").open("x") as stream:
        json.dump(
            {"plan": digest(PLAN), "files": hashes, "overhead": overhead},
            stream,
            sort_keys=True,
        )


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        print(json.dumps(pin(), indent=2))
    elif sys.argv[1] == "run":
        asyncio.run(run())
