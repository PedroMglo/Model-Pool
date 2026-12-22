"""Exercise the hardened embedding boundary without reopening relevance judgments."""

import asyncio
import json
import sys
import tempfile
from pathlib import Path

import title_vectors as build
from check import HERE, call, digest, require, server
from disconnected_trial import network
from entity_validation import cli
from squad_context import read
from title_rank import checked

from model_pool_mcp import graph
from model_pool_mcp.contracts import Inputs
from model_pool_mcp.references import grant, revoke


def replay():
    parts = build.inventory()
    stamp = read(build.WORK / "seal")
    require(stamp["plan"] == digest(build.PLAN), "Build")
    totals = {m: {"passage": 0, "query": 0} for m in build.NAMES}
    for i, (task, expected) in enumerate(
        zip(build.batches(parts), stamp["hashes"], strict=True)
    ):
        name, role, _, texts, _ = task
        row = checked(build.WORK / f"{i}.json", expected)
        require(row["input"] == build.seal(task), "Order")
        graph.validate("embed", row["result"], Inputs(texts=texts, embedding_role=role))
        totals[name][role] += len(texts)
    return {
        "build": digest(build.WORK / "seal"),
        "batches": len(stamp["hashes"]),
        "validated": totals,
    }


async def exercise():
    from PIL import Image

    answers = []
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "private-fixture.png"
        Image.new("RGB", (320, 240), "blue").save(path)
        async with server() as (session, version):
            token = grant(path, ttl=240)["file_ref"]
            try:
                caps = await call(session, "capabilities", {})
                for cap, dim in (
                    ("embed", 384),
                    ("embed_code", 768),
                    ("embed_image", 512),
                ):
                    require(cap in caps["contracts"], "Discovery")
                    for query in (False, True):
                        inputs = {"query": "a blue rectangle"} if query else {}
                        if cap != "embed_image":
                            inputs = {
                                "texts": [
                                    "def total(a, b): return a + b"
                                    if cap == "embed_code"
                                    else "Um exemplo."
                                ],
                                "embedding_role": "query" if query else "passage",
                            }
                        req = {
                            "inputs": inputs,
                            "capabilities": [cap],
                            "policy": {
                                "max_mib": 4096,
                                "max_threads": 1,
                                "max_seconds": 60,
                                "max_steps": 1,
                            },
                        }
                        if cap == "embed_image":
                            req["file_ref"] = token
                        preview = await call(session, "preview", {"request": req})
                        require(
                            preview["status"] == "preview"
                            and preview["execution"]["models_loaded"] == 0,
                            "Preview",
                        )
                        direct = await call(session, "analyze", {"request": req})
                        other = await asyncio.to_thread(cli, req)
                        for out in (direct, other):
                            ex = out["execution"]
                            require(
                                out["status"] == "ok"
                                and ex["models_loaded"] == ex["steps_used"] == 1
                                and not ex["generative_calls"]
                                and ex["steps"] == [cap]
                                and out["result_evidence"][
                                    "visual" if cap == "embed_image" else cap
                                ]
                                == [out["evidence"][0]["id"]]
                                and out["result"]["dimension"] == dim
                                and all(
                                    k not in json.dumps(out)
                                    for k in (tmp, token, path.name)
                                ),
                                "Trace or privacy",
                            )
                        require(direct["result"] == other["result"], "Parity")
                        answers.append(
                            {
                                "capability": cap,
                                "query": query,
                                "dimension": dim,
                                "representation": direct["result"]["representation_id"],
                                "cli_equal": True,
                            }
                        )
            finally:
                revoke(token)
    return {"protocol": version, "requests": answers}


if __name__ == "__main__":
    (action,) = sys.argv[1:]
    receipt = read(HERE / "results/offline-vectorcheck.json")
    require(
        digest(Path(graph.__file__))
        == digest(HERE.parent / "src/model_pool_mcp/graph.py"),
        "Validator drift",
    )
    result = {
        "network": network(),
        "adapter": digest(Path(__file__)),
        "validator": digest(Path(graph.__file__)),
        "wheel": receipt["installation"]["candidate"]["wheel"],
    }
    if action == "live":
        result.update(asyncio.run(exercise()))
    else:
        require(action == "replay", "live or replay")
        result.update(replay())
    print(json.dumps(result, sort_keys=True, indent=2))
