"""Preserve the original trial and count incomplete control lookups explicitly."""

import asyncio
import hashlib
import json
import sys
from pathlib import Path
from unittest.mock import patch

import line_trial as trial
from check import HERE, digest, require

PLAN = HERE / "line-lookup-audit.json"
PARENT = trial.PLAN
RETRY = HERE / "line-lookup-retry.json"
WORK = trial.WORK / "audit"
original_plan = trial.plan
original_control = trial.baseline


def plan():
    first = original_plan()
    parent = json.loads(PARENT.read_bytes())
    old = (
        Path(trial.__file__)
        .read_bytes()
        .replace(
            b'"started": 7, "server": 1, "cli": 6',
            b'"started": 8, "server": 1, "cli": 6',
        )
    )
    require(
        parent
        == {
            **first,
            "helpers": {
                **first["helpers"],
                "line_trial.py": hashlib.sha256(old).hexdigest(),
            },
        },
        "Original study drift",
    )
    previous = json.loads(RETRY.read_bytes())
    require(
        previous["parent"] == digest(PARENT)
        and all(previous[k] == v for k, v in parent.items()),
        "Prior retry drift",
    )
    return {
        **first,
        "parent": digest(PARENT),
        "retry": digest(RETRY),
        "process_correction": "One server and six CLI processes start seven interpreters. Previous run counted eight and stopped before report creation.",
        "amendment": digest(Path(__file__)),
        "reason": "The original control stopped on a truncated single lookup. No completed report. Keep all cases and both calls. Count truncated pairs separately as incomplete and never decide from their prefixes.",
    }


async def control(client, token, case, lines):
    if all(sum(s.count(t) for s in lines) <= 500 for t in case["refs"]):
        return await original_control(client, token, case, lines)
    partial = 0
    for term in case["refs"]:
        req = {
            "file_ref": token,
            "inputs": {"query": term},
            "capabilities": ["literal"],
            "policy": trial.CONTROL,
        }
        out = await client.tool("analyze", request=req)
        ex = out["execution"]
        result = out["result"]
        total = sum(s.count(term) for s in lines)
        require(
            out["status"] == ("partial" if total > 500 else "ok")
            and result["count"] == total
            and result["truncated"] is (total > 500)
            and len(result["matches"]) == min(total, 500)
            and ex["steps_used"] == 1
            and ex["models_loaded"] == ex["generative_calls"] == 0
            and out["result_evidence"] == {"literal": ["e0", "e1"]},
            "Truncation accounting",
        )
        partial += int(result["truncated"])
    require(partial, "Expected incomplete control")
    return {"decision": "truncated", "correct": False}


if __name__ == "__main__":
    if sys.argv[1] == "pin":
        trial.save(PLAN, plan())
    elif sys.argv[1] == "run":
        WORK.mkdir()
        with patch.multiple(trial, WORK=WORK, PLAN=PLAN, plan=plan, baseline=control):
            asyncio.run(trial.run())
