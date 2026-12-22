"""Exercise late encoder refusal and recovery in a single installed stdio session."""

import asyncio
import json
import sys
from pathlib import Path

import bitext
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from squad_context import read

from examples.bounded_client import LocalPool
from model_pool_mcp.provision import verify_artifacts


async def run():
    report = {}
    with bitext.store(["e5-small"]):
        item = verify_artifacts("e5-small")
        require(
            item["status"] == "ok" and item["revision"] == bitext.PINS["e5-small"],
            "Weights",
        )
        async with LocalPool(timeout=40) as app:
            for case, text, steps, error, counts in [
                ("budget", "short", 1, "step_budget", (0, 0)),
                ("limit", "word " * 700, 2, "token_limit", (1, 2)),
                ("fresh", "short", 2, None, (1, 2)),
            ]:
                req = {
                    "capabilities": ["embed"],
                    "inputs": {
                        "embedding_role": "query",
                        "embedding_batches": [["first"], [text]],
                    },
                    "policy": {"max_steps": steps, "max_threads": 1},
                }
                out = await app.call("analyze", request=req)
                cost = out["execution"]
                count = len((out.get("result") or {}).get("vectors", []))
                require(
                    app.sessions == 1
                    and (cost["models_loaded"], cost["steps_used"]) == counts
                    and out["status"] == ("error" if error else "ok")
                    and (out.get("error") or {}).get("code") == error
                    and count == (0 if error else 2)
                    and ('"vectors"' in json.dumps(out)) == (error is None)
                    and not cost["generative_calls"],
                    "Failure or partial vector leak",
                )
                report[case] = {
                    "sessions": app.sessions,
                    "status": out["status"],
                    "error": error,
                    "loads": counts[0],
                    "steps": counts[1],
                    "vector_count": count,
                }
    return report


if __name__ == "__main__":
    verify()
    wheel = Path(sys.argv[1])
    pin = read(HERE / "nano-build-plan.json")
    files = check_install(wheel, pin["archive"])
    evidence = {
        "protocol": LOCK,
        "files": files,
        "wheel": digest(wheel),
        "adapter": digest(Path(__file__)),
        "client": digest(HERE.parent / "examples/bounded_client.py"),
        "network": network(),
        "revision": bitext.PINS["e5-small"],
        "cases": asyncio.run(run()),
    }
    print(json.dumps(evidence, sort_keys=True, indent=2))
