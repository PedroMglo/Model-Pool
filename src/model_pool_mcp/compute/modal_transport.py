"""Exact Sandbox discovery and teardown via the reviewed Modal SDK."""

import asyncio
import logging

from .credits import RECOVERY_LOOKUP_SECONDS

LOG = logging.getLogger(__name__)


async def workspace_name(modal, **connection):
    async with asyncio.timeout(15):
        workspace = modal.Workspace.from_context(**connection)
        await workspace.hydrate.aio()
        return workspace.name


async def _release(modal, sandbox, **connection):
    for _ in range(2):
        try:
            async with asyncio.timeout(20):
                await sandbox.terminate.aio(wait=True)
        except Exception as error:  # noqa: BLE001 - verify independently after any lost acknowledgement
            LOG.warning(
                "Modal termination acknowledgement unavailable (%s)",
                type(error).__name__,
            )
        try:
            async with asyncio.timeout(15):
                check = modal.Sandbox.from_id(sandbox.object_id, **connection)
                if (
                    check.object_id == sandbox.object_id
                    and await check.poll.aio() is not None
                ):
                    return True
        except Exception as error:  # noqa: BLE001 - retain unresolved state if the status cannot be verified
            LOG.warning(
                "Modal termination lookup unavailable (%s)", type(error).__name__
            )
    return False


async def _recover(modal, app_id, tags, **connection):
    try:
        async with asyncio.timeout(RECOVERY_LOOKUP_SECONDS):
            match = None
            async for candidate in modal.Sandbox.list.aio(app_id=app_id, tags=tags, **connection):
                if match is not None:
                    return None
                match = candidate
            return match
    except Exception as error:  # noqa: BLE001 - keep the unconfirmed allocation visible and block further pilots
        LOG.warning("Modal allocation lookup unavailable (%s)", type(error).__name__)
        return None
