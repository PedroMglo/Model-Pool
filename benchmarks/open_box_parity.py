"""Keep strict parity failures. Separately replay empty detections on all surfaces."""

import asyncio
import json
import os
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import open_boxes as trial
from check import call, digest, require, server

from model_pool_mcp.qualification import seal as fingerprint
from model_pool_mcp.references import grant, revoke


def inspect(reply):
    status = reply["status"]
    code = reply.get("error", {}).get("code")
    require(
        status in ("error", "abstain")
        and code == "empty_result"
        and not reply.get("result")
        and reply.get("failure_trace", {}).get("code") == code
        and not reply["execution"]["generative_calls"],
        "Different refusal",
    )
    return status


async def replay(session, path, pin):
    token = grant(path, ttl=pin["case_seconds"])["file_ref"]
    try:
        args = {"file_ref": token, "inputs": {}, "policy": pin["policy"]}
        req = {**args, "capabilities": ["detect_objects"]}
        plan = await call(session, "preview", {"request": req})
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and plan["planning"]["steps"] == req["capabilities"],
            "Preview",
        )
        results = {"analyze": inspect(await call(session, "analyze", {"request": req}))}
        for lang, text in pin["prompts"].items():
            results[lang] = inspect(
                await call(
                    session,
                    "ask",
                    {**args, "instruction": text, "presentation": "diagnostic"},
                )
            )
        results["cli"] = inspect(await asyncio.to_thread(trial.detect.cli, req))
        return results
    finally:
        revoke(token)


async def main():
    seal = json.loads((trial.WORK / "seal").read_text())
    require(seal["plan"] == digest(trial.PLAN), "Plan")
    totals = {k: Counter() for k in ("analyze", "pt", "en", "cli")}
    strict = Counter()
    empty = []
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, MODEL_POOL_HOME=tmp),
    ):
        home = Path(tmp)
        (home / "models").mkdir()
        (home / "models/yolos-int8").symlink_to(trial.WEIGHTS.resolve(strict=True))
        pin = trial.plan()
        require(pin == json.loads(trial.PLAN.read_text()), "Drift")
        async with server() as (session, version):
            require(
                "detect_objects"
                in (await call(session, "capabilities", {}))["contracts"],
                "Discovery",
            )
            for i, (key, sha) in enumerate(trial.trial.population()):
                old = trial.WORK / f"{i}.json"
                require(digest(old) == seal["hashes"][str(i)], "Frozen prediction")
                row = json.loads(old.read_text())
                strict.update(row["parity"])
                if row["error"] != "empty_result":
                    continue
                path = home / "input.jpg"
                path.write_bytes(
                    (trial.source.ROOT / "photos" / (key + ".jpg")).read_bytes()
                )
                require(digest(path) == sha, "Input")
                answers = await replay(session, path, pin)
                for k, v in answers.items():
                    totals[k][v] += 1
                empty.append(i)
    print(
        json.dumps(
            {
                "adapter": digest(Path(__file__)),
                "sealed": digest(trial.WORK / "seal"),
                "protocol": version,
                "empty": len(empty),
                "partition": fingerprint(empty),
                "strict_original_matches": strict,
                "replayed": totals,
                "code": "empty_result",
                "scope": "Secondary replay on every empty detection. Require no result, a matching error and failure trace, and zero generation. No replacement of original observations.",
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
