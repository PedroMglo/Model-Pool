"""Reproduce the exact published result digests and compare all extracted characters."""

import asyncio
import json
from pathlib import Path
from unittest.mock import patch

from check import HERE, digest, require
from isolation_probe import connect
from typography_trial import PLAN, SOURCES, VERSION, WORK, pages, pin

from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

REFERENCE = HERE / "results/typography.json"


async def replay():
    report = json.loads(REFERENCE.read_bytes())
    require(
        digest(REFERENCE)
        == "3b81c7803255cb5ba1d15f49bb6d36d1aab9d3fb097b4d3e78b6f91eec26ae7b"
        and pin() == json.loads(PLAN.read_bytes()),
        "Source",
    )
    seen = {}
    shapes = {}
    private = [str(WORK)]
    async with connect({}, private) as client:
        for name, path in SOURCES.items():
            ref = grant(Path(path), ttl=240)["file_ref"]
            private.extend([ref, path])
            try:
                for row in report["cases"]:
                    if row["doc"] != name or row["cap"] != "read_page":
                        continue
                    channel, lang = row["arm"].split(".")
                    p = row["page"]
                    message = pages.PROMPTS["read_page"][lang].format(p)
                    common = {"file_ref": ref, "inputs": {}, "policy": pages.POLICY}
                    if channel == "analyze":
                        answer = await client.tool(
                            "analyze",
                            request={
                                **common,
                                "capabilities": ["read_page"],
                                "prompt": message,
                            },
                        )
                    else:
                        answer = await client.tool(
                            "ask",
                            instruction=message,
                            **common,
                            presentation="diagnostic",
                        )
                    result = answer["result"]
                    require(
                        seal(result) == row["response"]
                        and answer["status"] == "ok"
                        and not answer["execution"]["models_loaded"]
                        and not answer["execution"]["generative_calls"],
                        "Replay drift",
                    )
                    if isinstance(result["pages"], list):
                        (part,) = result["pages"]
                    else:
                        part = result
                    require(part["page"] == p, "Page address")
                    shapes[channel] = {"outer": sorted(result), "page": sorted(part)}
                    seen.setdefault(f"{name}-{p}", {})[row["arm"]] = seal(part["text"])
            finally:
                revoke(ref)
    require(
        len(seen) == 9 and all(set(g) == set(pages.ARMS) for g in seen.values()),
        "Missing case",
    )
    return {
        "reference": digest(REFERENCE),
        "adapter": digest(Path(__file__)),
        "shapes": shapes,
        "equal": {k: len(set(v.values())) == 1 for k, v in seen.items()},
        "checks": sum(map(len, seen.values())),
    }


if __name__ == "__main__":
    with patch.multiple(
        pages, PLAN=PLAN, WORK=WORK, VERSIONS=(VERSION,), SOURCES=SOURCES
    ):
        data = asyncio.run(replay())
        with (HERE / "results/typography-parity.json").open("x") as f:
            print(json.dumps(data, indent=2, sort_keys=True), file=f)
        print(data)
