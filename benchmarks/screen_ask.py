"""Audit semantic parity separately from exact envelope equality on OCR refusals."""

import asyncio
import json
import time
from collections import Counter

from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from screen_trace import baseline, compare
from screen_trial import DATA, POLICY

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

PROMPTS = {
    "pt": "Extrai o texto da imagem com OCR",
    "en": "Extract text from the image with OCR",
}


async def run():
    verify()
    network()
    start = time.monotonic()
    prior = HERE / "results/screen-trace.json"
    engine = fingerprint()
    require(engine == json.loads(prior.read_text())["engine"], "Engine drift")
    inputs = baseline()
    methods = {"analyze": Counter(), **{k: Counter() for k in PROMPTS}}
    elapsed = Counter()
    exact = Counter()
    cases = Counter()
    async with server() as (session, version):
        for i, row in enumerate(inputs):
            path = DATA / f"frames/{i:03}.png"
            require(digest(path) == row["source"], "Frame order")
            token = grant(path)["file_ref"]
            args = {
                "analyze": {
                    "request": {
                        "file_ref": token,
                        "inputs": {},
                        "language": "en",
                        "capabilities": ["ocr"],
                        "policy": POLICY,
                    }
                }
            }
            for lang, q in PROMPTS.items():
                args[lang] = {
                    "instruction": q,
                    "presentation": "diagnostic",
                    "inputs": {"ocr_language": "en"},
                    "file_ref": token,
                    "policy": POLICY,
                }
            order = list(args)
            offset = i % len(order)
            output = {}
            try:
                for key in order[offset:] + order[:offset]:
                    t = time.monotonic()
                    out = await call(
                        session, "analyze" if key == "analyze" else "ask", args[key]
                    )
                    elapsed[key] += time.monotonic() - t
                    require(token not in json.dumps(out), "Disclosure")
                    kind = compare(row, out)
                    methods[key][kind] += 1
                    if kind == "measured_abstention":
                        if key == "analyze":
                            require("result" not in out, "Unexpected result field")
                        else:
                            require(out["result"] == {}, "Refusal content")
                    output[key] = out.get("result")
                for lang in PROMPTS:
                    exact[lang] += output[lang] == output["analyze"]
                    cases[lang] += (output[lang] or {}) == (output["analyze"] or {})
            finally:
                revoke(token)
            denial = await call(session, "preview", args["analyze"])
            require(
                (denial.get("error") or {}).get("code") == "invalid_reference"
                and token not in json.dumps(denial),
                "Revocation",
            )
    return {
        "protocol": LOCK,
        "version": version,
        "engine": engine,
        "adapter": digest(HERE / "screen_ask.py"),
        "trace": digest(prior),
        "prompts": PROMPTS,
        "methods": methods,
        "exact_result": exact,
        "equivalent": cases,
        "revoked": len(inputs),
        "seconds": elapsed,
        "wall": time.monotonic() - start,
        "scope": "All methods must match the sealed text or give a measured abstention without evidence. Empty result object in diagnostic ask and omitted field in strict analyze count as different representations.",
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
