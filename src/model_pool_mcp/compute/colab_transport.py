"""Exact-name Colab runtime queries and teardown via the reviewed MCP tools."""

import asyncio
import json
import logging
import re

from mcp.shared.exceptions import McpError

from . import provider_mcp

LOG = logging.getLogger(__name__)


class ProviderFailure(Exception):
    """A stable provider status that excludes raw responses and credentials."""


def _failure(payload):
    if (
        isinstance(payload, str)
        and payload.strip() == "Requested entity was not found."
    ):
        return ProviderFailure("not-found")
    text = json.dumps(payload, default=str)[:16000]
    match = re.search(
        r"\b(NOT_FOUND|FAILED_PRECONDITION|RESOURCE_EXHAUSTED|PERMISSION_DENIED|"
        r"UNAUTHENTICATED|INVALID_ARGUMENT|ALREADY_EXISTS|DEADLINE_EXCEEDED)\b",
        text,
        re.IGNORECASE,
    )
    if match:
        return ProviderFailure(match[1].lower().replace("_", "-"))
    if re.search(
        r'\b404\s*[: -]?\s*(?:runtime\b[^"\n]*?\s)?not found\b', text, re.IGNORECASE
    ):
        return ProviderFailure("not-found")
    return ProviderFailure("provider-error")


async def _call(session, tool, args, timeout):
    try:
        async with asyncio.timeout(timeout):
            result = await session.call_tool(tool, args)
    except McpError as error:
        raise _failure(error.error.model_dump()) from None
    payload = provider_mcp._tool_payload(result)
    if result.isError:
        raise _failure(payload)
    return payload


async def _lookup(session, plan):
    try:
        runtime = await _call(session, "get_runtime", {"name": plan.runtime_name}, 10)
    except ProviderFailure as error:
        if str(error) == "not-found":
            return None
        raise
    if not isinstance(runtime, dict) or runtime.get("name") != plan.runtime_name:
        raise ValueError("The lookup did not identify the exact requested runtime")
    return runtime


async def _release(session, owned):
    for _ in range(2):
        try:
            await _call(session, "delete_runtime", owned.delete_arguments(), 15)
        except Exception as error:  # noqa: BLE001 - verify independently after any lost acknowledgement
            LOG.warning(
                "Colab deletion acknowledgement unavailable (%s)", type(error).__name__
            )
        try:
            if await _lookup(session, owned.plan) is None:
                return True
        except Exception as error:  # noqa: BLE001 - preserve unresolved state on any lookup failure
            LOG.warning("Colab release lookup unavailable (%s)", type(error).__name__)
    return False
