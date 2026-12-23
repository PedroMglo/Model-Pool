"""Check the activated MCP contract using synthetic input and stdio."""

import asyncio
import base64
import io
import os
import sys
import wave
from pathlib import Path

from faster_whisper import WhisperModel
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from psycopg import pq


async def call(session, name, args):
    response = await session.call_tool(name, args)
    if response.isError or not response.structuredContent:
        raise RuntimeError(f"MCP validation failed at {name}")
    return response.structuredContent


def synthetic_wav():
    output = io.BytesIO()
    with wave.open(output, "wb") as audio:
        audio.setparams((1, 2, 16000, 0, "NONE", "not compressed"))
        audio.writeframes(bytes(3200))
    return output.getvalue()


async def analyze_media(session, capability, file_type, content, **inputs):
    inputs.update(
        file_type=file_type, file_b64=base64.b64encode(content).decode("ascii")
    )
    result = await call(
        session,
        "analyze",
        {"request": {"capabilities": [capability], "inputs": inputs}},
    )
    if result["status"] != "ok":
        raise RuntimeError(
            f"MCP {capability} did not complete on the synthetic fixture"
        )
    return result["result"]


async def check(launcher):
    # Import the native database and ASR bindings without contacting a database or loading weights.
    if pq.version() <= 0 or not callable(WhisperModel):
        raise RuntimeError("PostgreSQL or ASR bindings unavailable")
    env = dict(os.environ)
    env.pop("MODEL_POOL_PG_CONFIG", None)
    async with asyncio.timeout(45):
        params = StdioServerParameters(command=launcher, env=env)
        async with stdio_client(params) as pipes, ClientSession(*pipes) as session:
            await session.initialize()
            tools = {tool.name for tool in (await session.list_tools()).tools}
            required_tools = {
                "capabilities",
                "ask",
                "analyze",
                "ask_sources_v1",
                "chunk_v1",
                "embed_chunks_v1",
                "knowledge_v1",
                "observe_media_v1",
            }
            if not required_tools <= tools:
                raise RuntimeError("The MCP tool inventory is incomplete")
            capabilities = await call(session, "capabilities", {})
            if capabilities["schema_version"] != 1:
                raise RuntimeError("Unexpected MCP tool contract")
            result = await call(
                session,
                "analyze",
                {
                    "request": {
                        "capabilities": ["stats"],
                        "inputs": {"values": [2, 4, 6]},
                    }
                },
            )
            costs = result["execution"]
            if (
                result["status"] != "ok"
                or costs["steps"] != ["stats"]
                or costs["generative_calls"] != 0
            ):
                raise RuntimeError(
                    "The native stats operation did not complete as expected"
                )
            native_pdf = Path(__file__).with_name("smoke-native.pdf").read_bytes()
            count = await analyze_media(session, "count_pages", "pdf", native_pdf)
            page = await analyze_media(session, "read_page", "pdf", native_pdf, page=1)
            if (
                count["pages"] != 1
                or page["page"] != 1
                or "123.45 EUR" not in page["text"]
            ):
                raise RuntimeError(
                    "The native PDF did not return the expected page and text"
                )
            audio = await analyze_media(session, "media_info", "wav", synthetic_wav())
            streams = audio["streams"]
            if len(streams) != 1 or streams[0]["sample_rate_hz"] != 16000:
                raise RuntimeError(
                    "The synthetic WAV did not return the expected stream"
                )
        print(f"MCP readiness passed ({len(tools)} tools, native stats, PDF and WAV)")


if __name__ == "__main__":
    asyncio.run(check(sys.argv[1]))
