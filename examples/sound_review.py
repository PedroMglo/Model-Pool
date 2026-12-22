"""Plan a timed review of authorized local sounds. No playback or transcription.

From the project root run python -m examples.sound_review --percent 40 --slots 3
with a JSON array of {"path": ..., "priority": ...} objects on stdin.
"""

import argparse
import asyncio
import json
import math
import sys
from pathlib import Path

from .bounded_client import LocalPool, SessionFailure
from .review_budget import plan

LIMITS = {
    "max_threads": 1,
    "max_mib": 1024,
    "max_seconds": 15,
    "max_steps": 2,
    "exclude": ["transcribe"],
}
PADDING = 1  # Extra decisecond per item, in addition to rounding up.


def check(ok):
    if not ok:
        raise ValueError("Invalid input or incomplete review evidence")


def inspect_metadata(out):
    check(out["status"] == "ok")
    result = out["result"]
    duration = result["duration_seconds"]
    (stream,) = result["streams"]
    check(
        stream["type"] == "audio"
        and isinstance(stream["codec"], str)
        and stream["codec"]
        and all(
            type(stream[k]) is int and stream[k] > 0
            for k in ("channels", "sample_rate_hz")
        )
        and type(duration) in (float, int)
        and math.isfinite(duration)
        and 0 < duration <= 86400
    )
    (e,) = out["evidence"]
    (op,) = out["operations"]
    check(
        e["id"] == op["evidence_id"]
        and out["result_evidence"] == {"metadata": [e["id"]]}
        and e["capability"] == op["capability"] == "media_info"
        and e["source"] == 0
        and not e["depends_on"]
    )
    return {
        "seconds": duration,
        "ticks": math.ceil(10 * duration) + PADDING,
        "rate": stream["sample_rate_hz"],
        "channels": stream["channels"],
        "codec": stream["codec"],
    }


class Review:
    """The launcher supplies grant/revoke. Only opaque grants cross the MCP pipe."""

    def __init__(self, pool, grant, revoke):
        self.pool = pool
        self.grant = grant
        self.revoke = revoke
        self.trace = []

    async def invoke(self, tool, args):
        (cap,) = args["request"]["capabilities"]
        out = await self.pool.call(tool, **args)
        usage = out["execution"]
        check(usage["models_loaded"] == usage["generative_calls"] == 0)
        if tool == "preview":
            check(
                out["status"] == "preview"
                and not usage["steps"]
                and usage["steps_used"] == 0
                and not out["result"]
                and not out["evidence"]
                and out["planning"]["graph"][0]["capability"] == cap
            )
        else:
            check(out["status"] == "ok" and usage["steps"] == [cap])
            ids = [e["id"] for e in out["evidence"]]
            if cap == "media_info":
                check(usage["steps_used"] == len(ids) == 1)
            else:
                (proof,) = usage["critical_checks"]
                check(
                    usage["steps_used"] == len(ids) == len(set(ids)) == 2
                    and proof["verified"] is True
                    and proof["capability"] == cap
                    and ids == [proof["proposal_id"], proof["verification_id"]]
                    and out["result_evidence"] == {proof["goal"]: ids}
                )
            self.trace.append(
                {"request": self.pool.sequence, "operation": cap, "evidence": ids}
            )
        return out

    async def measure(self, paths):
        check(
            1 <= len(paths) <= 100
            and len({p.resolve(strict=True) for p in paths}) == len(paths)
        )
        clips = []
        for path in paths:
            token = self.grant(path, ttl=90)["file_ref"]
            with self.pool.lease(token, self.revoke):
                args = {
                    "request": {
                        "inputs": {},
                        "file_ref": token,
                        "capabilities": ["media_info"],
                        "policy": {**LIMITS, "max_steps": 1},
                    }
                }
                await self.invoke("preview", args)
                clip = inspect_metadata(await self.invoke("analyze", args))
                clips.append(clip)
        return clips

    async def choose(self, clips, priorities, percent, slots):
        weights = [c["ticks"] for c in clips]
        check(
            len(weights) == len(priorities)
            and all(type(v) is int and v > 0 for v in priorities)
        )
        result = await plan(self.invoke, weights, priorities, percent, slots, LIMITS)
        used = sum(weights[i] for i in result["selected"])
        check(0 <= used <= result["capacity"])
        if not result["selected"]:
            check(min(weights) > result["capacity"])
            return {
                "status": "abstain",
                "reason": "no_clip_fits",
                "capacity": result["capacity"],
            }
        return {"status": "ok", "used": used, **result}


async def run(items, percent, slots):
    from model_pool_mcp.references import grant, revoke

    check(isinstance(items, list) and 1 <= len(items) <= 100)
    check(
        all(
            isinstance(x, dict)
            and set(x) == {"path", "priority"}
            and isinstance(x["path"], str)
            and type(x["priority"]) is int
            and 1 <= x["priority"] <= 1000000
            for x in items
        )
    )
    check(1 <= percent <= 100 and 1 <= slots <= 100)
    async with LocalPool() as pool:
        review = Review(pool, grant, revoke)
        clips = await review.measure([Path(x["path"]) for x in items])
        result = await review.choose(
            clips, [x["priority"] for x in items], percent, slots
        )
        return {
            **result,
            "unit": "100 ms",
            "trace": review.trace,
            "ticks": [x["ticks"] for x in clips],
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--percent", type=int, required=True)
    parser.add_argument("--slots", type=int, required=True)
    args = parser.parse_args()
    try:
        raw = sys.stdin.buffer.read(65537)
        check(len(raw) <= 65536)
        out = asyncio.run(run(json.loads(raw), args.percent, args.slots))
    except SessionFailure as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception:  # noqa: BLE001 - never echo file paths or failed request bodies
        print("Review unavailable", file=sys.stderr)
        return 1
    print(json.dumps(out, indent=2))
    return 0 if out["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
