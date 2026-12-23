"""Small, in-memory MCP example. The local client grants a CSV but never parses it."""

import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
from uuid import uuid4

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from model_pool_mcp.references import grant, revoke

POLICY = {"max_threads": 2, "max_mib": 4096, "max_seconds": 60, "max_vram_mib": 0}


async def call(session, tool, **request):
    reply = await session.call_tool(tool, {"request": request})
    out = reply.structuredContent
    if reply.isError or not out or out.get("status") != "ok":
        code = ((out or {}).get("errors") or [(out or {}).get("error") or {}])[0].get(
            "code", "unavailable"
        )
        raise RuntimeError(f"{tool} did not complete ({code})")
    return out


async def read(session, token, columns, revision, page_size):
    segments = []
    cursor = 1
    requests = 0
    while cursor is not None:
        out = await call(
            session,
            "analyze",
            file_ref=token,
            capabilities=["rows"],
            inputs={
                "record_window": {
                    "columns": columns,
                    "first_record": cursor,
                    "record_count": page_size,
                }
            },
        )
        result = out["result"]
        requests += 1
        for n, lines, fields in zip(
            result["records"], result["line_ranges"], result["rows"], strict=True
        ):
            if len(segments) >= 64:
                raise ValueError(
                    "This example accepts at most 64 records. No partial search performed."
                )
            segments.append(
                {
                    "id": f"record-{n}",
                    "derivation": "structured_record",
                    "text": json.dumps(fields, ensure_ascii=False),
                    "source": {
                        "source_id": "input",
                        "revision": revision,
                        "modality": "structured",
                        "parent_id": f"record-{n}",
                        "locator": f"record={n}",
                        "provenance": {"physical_lines": f"{lines[0]}-{lines[1]}"},
                    },
                }
            )
        following = result["next_record"]
        if following is not None and (
            not result["records"] or following <= result["records"][-1]
        ):
            raise ValueError("Unexpected continuation")
        cursor = following
    if not segments:
        raise ValueError("No matching records")
    return segments, requests


async def search(
    session, path, question, columns, *, revision=None, page_size=2, show_text=False
):
    token = grant(path, ttl=180)["file_ref"]
    try:
        # A random snapshot label is local to this call. Provide a real source
        # revision to correlate results with an external versioned collection.
        records, calls = await read(
            session, token, columns, revision or uuid4().hex, page_size
        )
    finally:
        revoke(token)
    sliced = await call(session, "chunk_v1", segments=records, size=480, overlap=48)
    if sliced["empty_segments"] or len(sliced["chunks"]) > 64:
        raise ValueError(
            "Supply at most 64 nonempty chunks for the in-memory collection"
        )
    encoded = await call(
        session, "embed_chunks_v1", chunks=sliced["chunks"], policy=POLICY
    )
    query = await call(
        session,
        "analyze",
        capabilities=["embed"],
        policy=POLICY,
        language="multilingual",
        inputs={"embedding_batches": [[question]], "embedding_role": "query"},
    )
    q = query["result"]
    key = {
        "representation_id": q["representation_id"],
        "revision": query["operations"][0]["provenance"]["revision"],
        "dimension": q["dimension"],
    }
    if key != encoded["representation"] or q["role"] != "query":
        raise ValueError("Different query and index spaces")
    route = {"modality": q["modality"], "processing": q["processing"]}
    item = encoded["items"][0]["candidate"]
    profile = {
        "queries": [route],
        "indexed": [
            {"modality": "structured", "processing": item["embedding_processing"]}
        ],
    }
    result = await call(
        session,
        "knowledge_v1",
        limit=3,
        selection="distinct_parents",
        collections=[
            {
                "id": "records",
                "items": encoded["items"],
                "vector_profile": profile,
                "query": {**route, "representation": key, "values": q["vectors"][0]},
            }
        ],
    )
    hits = []
    for hit in result["hits"]:
        c = hit["candidate"]
        hits.append(
            {
                k: c[k]
                for k in ("source", "start", "end", "text")
                if show_text or k != "text"
            }
        )
    return {
        "records": len(records),
        "read_requests": calls,
        "chunks": len(encoded["items"]),
        "representation": key,
        "hits": hits,
    }


async def run(args):
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in {
            "HOME",
            "PATH",
            "PYTHONPATH",
            "XDG_RUNTIME_DIR",
            "MODEL_POOL_HOME",
            "MODEL_POOL_CONSUMER",
            "MODEL_POOL_PROFILE",
            "OMP_NUM_THREADS",
            "OPENBLAS_NUM_THREADS",
        }
    }
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "model_pool_mcp.server"],
        env={**env, "HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"},
    )
    async with (
        stdio_client(params) as (reader, writer),
        ClientSession(reader, writer) as session,
    ):
        await session.initialize()
        return await search(
            session,
            args.path,
            args.question,
            args.columns,
            revision=args.revision,
            page_size=args.page_size,
            show_text=args.show_text,
        )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("path", type=Path)
    cli.add_argument("question")
    cli.add_argument("--columns", nargs="+", required=True)
    cli.add_argument("--revision")
    cli.add_argument("--page-size", type=int, default=2)
    cli.add_argument("--show-text", action="store_true")
    print(json.dumps(asyncio.run(run(cli.parse_args())), ensure_ascii=False, indent=2))
