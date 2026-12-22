"""Persist one MCP measurement per request, including incomplete executions."""

import json
import time

from check import digest, require

from model_pool_mcp.references import grant, revoke


def save(path, data):
    with path.open("x") as stream:
        json.dump(data, stream, allow_nan=False)
    return digest(path)


def observation(out, elapsed, capability, page, pages, policy):
    ex = out["execution"]
    status = out["status"]
    result = out.get("result") or {}
    peak = ex.get("peak_tree_rss_kib")
    require(not ex["generative_calls"], "Generation")
    if capability != "ocr":
        require(ex["models_loaded"] == 0, "Unexpected model")
    text = ""
    if status == "ok":
        require(
            ex["steps"] == [capability]
            and out.get("result_evidence")
            and peak
            and 0 < peak <= policy["max_mib"] * 1024,
            "Incomplete success",
        )
        if capability == "count_pages":
            require(result["pages"] == pages, "Page count")
        elif capability == "read_page":
            require(
                result["method"] == "pdfium_text"
                and result["page"] == page
                and result["pages"] == pages,
                "Page identity",
            )
            text = result["text"]
        elif capability == "ocr":
            (image,) = result["pages"]
            require(image["page"] == 1, "Image identity")
            text = image["text"]
        if capability != "count_pages":
            require(
                text.strip() and len(text) < 100000 and not result.get("truncated"),
                "Incomplete text",
            )
    return {
        "page": page,
        "capability": capability,
        "text": text,
        "status": status,
        "error": (out.get("error") or {}).get("code"),
        "seconds": elapsed,
        "models": ex["models_loaded"],
        "peak_kib": peak,
        "traced": bool(out.get("result_evidence")),
    }


async def record(client, folder, path, capability, page, pages, policy):
    require(
        capability in ("read_page", "count_pages", "ocr") and 1 <= page <= pages,
        "Target",
    )
    name = folder / f"{capability}-{page}"
    # A transport failure leaves an attempt marker. Never replay it silently.
    save(
        name.with_suffix(".attempt"),
        {"file": digest(path), "pages": pages, "policy": policy},
    )
    token = grant(path)["file_ref"]
    try:
        request = {
            "capabilities": [capability],
            "inputs": {"page": page} if capability == "read_page" else {},
            "policy": policy,
            "file_ref": token,
            "language": "en",
        }
        preview = await client.tool("preview", request=request)
        require(
            preview["status"] == "preview" and not preview["execution"]["steps"],
            "Preview",
        )
        start = time.monotonic()
        out = await client.tool("analyze", request=request)
        elapsed = time.monotonic() - start
        require(token not in json.dumps(out), "Disclosure")
        result = observation(out, elapsed, capability, page, pages, policy)
        return save(name.with_suffix(".json"), result)
    finally:
        revoke(token)
