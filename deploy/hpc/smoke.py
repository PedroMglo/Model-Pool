"""Check the installed MCP transport and the local dashboard without dispatching GPU work."""

import asyncio
import sys
from datetime import timedelta
from time import sleep
from urllib.error import URLError
from urllib.request import ProxyHandler, build_opener

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check_stdio(launcher):
    async with stdio_client(StdioServerParameters(command=launcher)) as (read, write):
        async with ClientSession(
            read, write, read_timeout_seconds=timedelta(seconds=10)
        ) as client:
            await client.initialize()
            tools = {tool.name for tool in (await client.list_tools()).tools}
            required = {"hpc_capabilities", "hpc_run", "hpc_status", "hpc_usage_report"}
            if not required <= tools:
                raise RuntimeError("The installed MCP is missing required tools")
            result = await client.call_tool("hpc_capabilities", {})
            if result.isError or set(result.structuredContent["providers"]) != {
                "google-colab",
                "modal",
            }:
                raise RuntimeError(
                    "The installed HPC MCP returned unexpected providers"
                )


def check_dashboard():
    opener = build_opener(ProxyHandler({}))
    for attempt in range(10):
        try:
            with opener.open("http://127.0.0.1:8890/", timeout=2) as response:
                page = response.read().decode()
            if "Utilização de GPUs" in page and "Tarefas lançadas" in page:
                return
        except (URLError, TimeoutError):
            if attempt == 9:
                raise
        sleep(1)
    raise RuntimeError("The new dashboard did not serve the expected page")


if __name__ == "__main__":
    asyncio.run(check_stdio(sys.argv[1]))
    check_dashboard()
