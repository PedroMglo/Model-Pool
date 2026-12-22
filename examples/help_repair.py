"""Propose one-to-one help links. Read JSON on stdin. Never write to source."""

import asyncio
import json
import sys
import time

from .bounded_client import LocalPool, SessionFailure, require
from .orphan_links import check_texts, reconcile, similarities

POLICY = {"max_seconds": 45, "max_mib": 3500, "max_threads": 1, "max_steps": 3}


async def review(pool, descriptions, snippets):
    for entries, limit in ((descriptions, 260), (snippets, 400)):
        check_texts(entries)
        require(
            len(entries) <= 48 and all(len(x.encode("utf-8")) <= limit for x in entries)
        )
    deadline = time.monotonic() + 300
    trace = []
    spaces = set()

    async def send(cap, inputs):
        require(len(trace) < 12)
        request = {"inputs": inputs, "capabilities": [cap], "policy": POLICY}
        preview = await pool.call("preview", request=request)
        require(
            preview["status"] == "preview"
            and preview["planning"]["steps"] == [cap]
            and not preview["execution"]["steps"]
            and not preview["execution"]["models_loaded"]
            and not preview["execution"]["generative_calls"]
        )
        out = await pool.call("analyze", request=request)
        usage = out["execution"]
        require(
            out["status"] == "ok"
            and usage["steps"] == [cap]
            and usage["steps_used"] == usage["models_loaded"] == 1
            and not usage["generative_calls"]
        )
        (e,) = out["evidence"]
        require(
            e["capability"] == cap
            and out["result_evidence"] == {cap: [e["id"]]}
            and e["id"]
        )
        result = out["result"]
        spaces.add(result["representation_id"])
        role = inputs["embedding_role"]
        first = sum(
            r["count"] for r in trace if r["capability"] == cap and r["role"] == role
        )
        trace.append(
            {
                "call": len(trace),
                "capability": cap,
                "role": role,
                "first": first,
                "count": len(inputs["texts"]),
                "evidence_id": e["id"],
            }
        )
        return result

    async with asyncio.timeout(300):
        first = await similarities(send, "embed", descriptions, snippets)
        second = await similarities(send, "embed_code", descriptions, snippets)
        require(len(spaces) == 2)
        reply = reconcile(first, second, deadline)
    proposals = [
        {"description": i, "snippet": j} for i, j in sorted(reply["links"].items())
    ]
    return {
        "status": "review" if proposals else "abstain",
        "proposals": proposals,
        "unresolved": reply["review"],
        "conflicts": reply["conflicts"],
        "unlinked_snippets": sorted(
            set(range(len(snippets))) - set(reply["links"].values())
        ),
        "trace": trace,
    }


async def run(data):
    require(isinstance(data, dict) and set(data) == {"descriptions", "snippets"})
    async with LocalPool(timeout=50) as pool:
        return await review(pool, data["descriptions"], data["snippets"])


def main():
    try:
        raw = sys.stdin.buffer.read(131073)
        require(len(raw) <= 131072)
        output = asyncio.run(run(json.loads(raw)))
    except SessionFailure as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except Exception:  # noqa: BLE001 - never echo code or private input
        print("Help review unavailable", file=sys.stderr)
        return 1
    print(json.dumps(output, indent=2))
    return 0 if output["status"] == "review" else 2


if __name__ == "__main__":
    sys.exit(main())
