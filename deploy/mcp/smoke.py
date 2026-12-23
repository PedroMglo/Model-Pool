"""Check the activated MCP contract using synthetic input and stdio."""

import asyncio
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def call(session, name, args):
    response = await session.call_tool(name, args)
    if response.isError or not response.structuredContent:
        raise RuntimeError(f"MCP validation failed at {name}")
    return response.structuredContent


async def check(launcher):
    async with asyncio.timeout(45):
        params = StdioServerParameters(command=launcher, env=dict(os.environ))
        async with stdio_client(params) as pipes, ClientSession(*pipes) as session:
            await session.initialize()
            tools = {tool.name for tool in (await session.list_tools()).tools}
            if not {"capabilities", "ask", "analyze", "ask_sources_v1"} <= tools:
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
        print(f"MCP readiness passed ({len(tools)} tools, stdio and native stats)")


if __name__ == "__main__":
    asyncio.run(check(sys.argv[1]))
