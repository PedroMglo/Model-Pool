"""Audit local weights, pin in a disposable store and exercise deterministic replay."""

import asyncio
import json
import os
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify

from model_pool_mcp.catalog import catalog, installed
from model_pool_mcp.policy import fingerprint, freeze

BASE = HERE.parent / "artifacts"


async def run():
    verify()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, MODEL_POOL_MINILM_RESEARCH="1"),
    ):
        folder = Path(home) / "models"
        folder.mkdir()
        sources = list((BASE / "store/models").iterdir()) + [
            BASE / "benchmarks/research-store/models/paraphrase-minilm"
        ]
        for path in sources:
            (folder / path.name).symlink_to(path.resolve(strict=True))
        items = {
            m["id"]: installed(m) for m in catalog() if (folder / m["id"]).is_dir()
        }
        require(
            len(items) == len(sources) and all(items.values()),
            "Incomplete installation",
        )
        start = time.monotonic()
        policy = freeze()
        elapsed = time.monotonic() - start
        req = {
            "policy": policy,
            "capabilities": ["count"],
            "inputs": {"text": "First second"},
        }
        async with server() as (session, protocol):
            caps = await call(session, "capabilities", {})
            require("count" in caps["contracts"], "Discovery")
            plan = await call(session, "preview", {"request": req})
            require(plan["status"] == "preview", "Plan")
            a = await call(session, "analyze", {"request": req})
            b = await call(session, "analyze", {"request": req})
            for out in (a, b):
                ex = out["execution"]
                require(
                    out["status"] == "ok"
                    and out["evidence"]
                    and out["result"] == a["result"]
                    and not ex["models_loaded"]
                    and not ex["generative_calls"],
                    "Replay",
                )
            emb = {
                "policy": policy,
                "capabilities": ["embed"],
                "inputs": {"texts": ["Bom dia"], "embedding_role": "query"},
            }
            blocked = await call(session, "analyze", {"request": emb})
            require(
                blocked.get("error", {}).get("code") == "quality_threshold"
                and not blocked["execution"]["models_loaded"],
                "Unqualified provider",
            )
        require(policy["fingerprint"] == fingerprint(), "Drift")
        return {
            "adapter": digest(Path(__file__)),
            "protocol": LOCK,
            "transport": protocol,
            "profile": policy["fingerprint"],
            "models": {k: v["revision"] for k, v in items.items()},
            "verified_files": sum(len(v["files"]) for v in items.values()),
            "seconds": elapsed,
            "deterministic_replays": 2,
            "unqualified_refusal": blocked["error"]["code"],
            "scope": "Disposable store only. Trusted local manifests. No model promotion or reserve evaluation.",
        }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2, sort_keys=True))
