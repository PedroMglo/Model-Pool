"""Qualify the official local Colab browser bridge and its changing tool list."""

import argparse
import asyncio
import json
import os
import sys
from contextlib import asynccontextmanager

from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

from .provider_mcp import _failure

REVISION = "b85ab6ec5206e06fdd289ff4ff3f9c4ee767b422"
BOOTSTRAP = "open_colab_browser_connection"
EDIT_TOOLS = {"add_code_cell", "add_text_cell", "update_cell"}
RUN_TOOLS = {"execute_cell", "run_code_cell"}
NOTEBOOK_TOOLS = EDIT_TOOLS | RUN_TOOLS | {"get_cells", "delete_cell", "move_cell"}


def _desktop_env(connect):
    if not connect:
        return None
    return {
        name: os.environ[name]
        for name in (
            "DISPLAY",
            "WAYLAND_DISPLAY",
            "XDG_RUNTIME_DIR",
            "XDG_SESSION_TYPE",
            "XDG_CURRENT_DESKTOP",
            "DBUS_SESSION_BUS_ADDRESS",
        )
        if name in os.environ
    }


async def inspect_bridge(session, changed, *, connect=False, connect_timeout=45):
    info = await session.initialize()
    initial = {tool.name for tool in (await session.list_tools()).tools}
    current = initial
    status = "catalogue-ready"
    if connect:
        if BOOTSTRAP not in initial:
            status = "connection-tool-missing"
        else:
            changed.clear()
            connection = await session.call_tool(BOOTSTRAP, {})
            if connection.isError:
                status = "connection-failed"
            elif (connection.structuredContent or {}).get("result") is False:
                status = "connection-timeout"
            else:
                try:
                    await asyncio.wait_for(changed.wait(), timeout=connect_timeout)
                except TimeoutError:
                    status = "notification-timeout"
                current = {tool.name for tool in (await session.list_tools()).tools}
                if EDIT_TOOLS <= current and changed.is_set():
                    status = (
                        "notebook-tools-ready"
                        if RUN_TOOLS & current
                        else "notebook-edit-tools-ready"
                    )
                elif status != "notification-timeout":
                    status = "notebook-tools-incomplete"
    visible = NOTEBOOK_TOOLS | {BOOTSTRAP}
    return {
        "provider_id": "google-colab",
        "source": "official-browser-mcp",
        "revision": REVISION,
        "server_version": info.serverInfo.version,
        "protocol_version": info.protocolVersion,
        "status": status,
        "initial_tools": sorted(initial & visible),
        "notebook_tools": sorted(current & NOTEBOOK_TOOLS),
        "execution_tools_advertised": sorted(current & RUN_TOOLS),
        "tool_change_observed": changed.is_set(),
    }


@asynccontextmanager
async def bridge_session(*, connect=False):
    changed = asyncio.Event()

    async def message_handler(message):
        if isinstance(message, types.ServerNotification) and isinstance(
            message.root, types.ToolListChangedNotification
        ):
            changed.set()

    parameters = StdioServerParameters(
        command="uvx",
        env=_desktop_env(connect),
        args=[
            "--python",
            "3.13",
            "--no-python-downloads",
            "--from",
            f"git+https://github.com/googlecolab/colab-mcp@{REVISION}",
            "colab-mcp",
        ],
    )
    with open(os.devnull, "w") as private_stderr:
        async with stdio_client(parameters, errlog=private_stderr) as (read, write):
            async with ClientSession(
                read, write, message_handler=message_handler
            ) as session:
                yield session, changed


async def run(*, connect=False):
    async with (
        asyncio.timeout(100),
        bridge_session(connect=connect) as (session, changed),
    ):
        return await inspect_bridge(session, changed, connect=connect)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--connect",
        action="store_true",
        help="Open the official device-local browser connection",
    )
    args = parser.parse_args()
    try:
        result = asyncio.run(run(connect=args.connect))
    except Exception as exc:
        print(
            json.dumps(
                {
                    "provider_id": "google-colab",
                    "status": "bridge-check-failed",
                    **_failure(exc),
                }
            ),
            file=sys.stderr,
        )
        return 1
    print(json.dumps(result, indent=2))
    return int(
        result["status"]
        not in ("catalogue-ready", "notebook-tools-ready", "notebook-edit-tools-ready")
    )


if __name__ == "__main__":
    raise SystemExit(main())
