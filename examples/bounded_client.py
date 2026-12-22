"""Single-flight, local stdio client for the Model Pool. Python 3.11+."""

import asyncio
import json
import math
import os
import sys
from contextlib import contextmanager, suppress

VERSION = "2025-11-25"
LIMIT = 4 * 1024**2


class SessionFailure(RuntimeError):
    """No request is retried. Only these fields are suitable for diagnostics."""

    def __init__(self, number, phase, cause, outcome, cleanup):
        self.number = number
        self.phase = phase
        self.cause = cause
        self.outcome = outcome
        self.cleanup = cleanup
        super().__init__(f"Request {number} {phase} {cause} {outcome} {cleanup}")


def require(ok):
    if not ok:
        raise ValueError("Unexpected MCP response")


class LocalPool:
    """One trusted launcher, one owned subprocess. Reconnect on the next new call."""

    def __init__(self, *, timeout=30, grace=1):
        for value in (timeout, grace):
            require(type(value) in (float, int) and math.isfinite(value) and value > 0)
        self.timeout = timeout
        self.grace = grace
        self._env = dict(os.environ)
        require(self._env.get("MODEL_POOL_CONSUMER"))
        self._proc = None
        self._busy = False
        self._leases = {}
        self.revocation_failed = False
        self._expected = None
        self.sessions = 0
        self.sequence = 0
        self.last_cleanup = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, kind, value, tb):
        require(not self._busy)
        cleanup = await self._drop()
        if kind is None and (cleanup == "unconfirmed" or self._leases):
            raise RuntimeError("Client cleanup incomplete")

    @contextmanager
    def lease(self, token, revoke):
        """Own an already-issued grant for this block, including early disconnects."""
        require(isinstance(token, str) and token and token not in self._leases)
        self._leases[token] = revoke
        try:
            yield token
        finally:
            if token in self._leases and not self.revocation_failed:
                self._revoke(token)
                if self.revocation_failed:
                    raise RuntimeError("Grant cleanup incomplete")

    def _revoke(self, token):
        try:
            self._leases[token](token)
        except Exception:  # noqa: BLE001 - a launcher callback cannot prevent closing the pipe
            self.revocation_failed = True
        else:
            del self._leases[token]

    async def _spawn(self):
        return await asyncio.create_subprocess_exec(
            sys.executable,
            "-m",
            "model_pool_mcp.server",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=self._env,
            limit=LIMIT,
        )

    async def _drop(self, cancel=None):
        for token in list(self._leases):
            self._revoke(token)
        p = self._proc
        if p is None:
            return "absent"
        if cancel is not None and not p.stdin.is_closing():
            with suppress(OSError, RuntimeError):
                p.stdin.write(
                    self._encode("notifications/cancelled", {"requestId": cancel})
                )
        p.stdin.close()
        for state, stop in (
            ("exited", None),
            ("terminated", p.terminate),
            ("killed", p.kill),
        ):
            if stop is not None and p.returncode is None:
                with suppress(ProcessLookupError):
                    stop()
            try:
                async with asyncio.timeout(self.grace):
                    # A late response can fill the pipe. Drain without retaining it.
                    while await p.stdout.read(65536):
                        pass
                    await p.wait()
            except (TimeoutError, OSError):
                continue
            self._proc = None
            self.last_cleanup = state
            return state
        self.last_cleanup = "unconfirmed"
        return self.last_cleanup

    @staticmethod
    def _encode(method, params, number=None):
        message = {"jsonrpc": "2.0", "method": method, "params": params}
        if number is not None:
            message["id"] = number
        return (json.dumps(message, allow_nan=False) + "\n").encode()

    async def _exchange(self, method, params, *, task=False):
        self.sequence += 1
        data = self._encode(method, params, self.sequence)
        if task:
            self._sent = True
        self._proc.stdin.write(data)
        await self._proc.stdin.drain()
        for _ in range(64):
            line = await self._proc.stdout.readline()
            if not line:
                raise EOFError
            row = json.loads(line)
            require(isinstance(row, dict) and row.get("jsonrpc") == "2.0")
            if "id" not in row:
                require(
                    isinstance(row.get("method"), str)
                    and "result" not in row
                    and "error" not in row
                )
                continue
            require(
                type(row["id"]) is int
                and row["id"] == self.sequence
                and "error" not in row
            )
            require(isinstance(row.get("result"), dict))
            return row["result"]
        raise ValueError("Too many notifications")

    async def _tool(self, name, args, *, task=False):
        result = await self._exchange(
            "tools/call", {"name": name, "arguments": args}, task=task
        )
        if result.get("isError") is True:
            self._rejected = result.get("content") == [
                {
                    "type": "text",
                    "text": "Invalid tool arguments. Check the input schema in tools/list.",
                }
            ]
            raise ValueError("Tool error")
        out = result.get("structuredContent")
        require(result.get("isError") is False and isinstance(out, dict) and out)
        return out

    async def _start(self):
        self._proc = await self._spawn()
        self._phase = "initialize"
        info = await self._exchange(
            "initialize",
            {
                "protocolVersion": VERSION,
                "capabilities": {},
                "clientInfo": {"name": "bounded-local-client", "version": "1"},
            },
        )
        require(info["protocolVersion"] == VERSION and "tools" in info["capabilities"])
        self._proc.stdin.write(self._encode("notifications/initialized", {}))
        self._phase = "discovery"
        listing = await self._exchange("tools/list", {})
        names = {tool["name"] for tool in listing["tools"]}
        require(
            not listing.get("nextCursor")
            and {"capabilities", "preview", "analyze", "ask"} <= names
        )
        description = await self._tool("capabilities", {})
        require(description["policy_version"] == description["schema_version"] == 1)
        require(
            description["storage_path"] is None
            and description["admission"]
            and description["contracts"]
        )
        workload = (description["admission"], description["contracts"])
        if self._expected is not None:
            require(self._expected == workload)
        self._expected = workload
        self.sessions += 1

    async def call(self, name, **args):
        require(
            not self._busy and name in ("ask", "preview", "analyze", "capabilities")
        )
        require(self.last_cleanup != "unconfirmed" and not self.revocation_failed)
        self._busy = True
        self._phase, self._sent, self._rejected = "start", False, False
        try:
            async with asyncio.timeout(self.timeout):
                if self._proc is None:
                    await self._start()
                self._phase = name
                return await self._tool(name, args, task=True)
        except asyncio.CancelledError:
            await self._drop(self.sequence if self._sent else None)
            raise
        except (
            TimeoutError,
            OSError,
            EOFError,
            ValueError,
            TypeError,
            KeyError,
            RuntimeError,
        ) as exc:
            cause = "timeout" if isinstance(exc, TimeoutError) else "transport"
            outcome = "unknown" if self._sent else "not_sent"
            if self._rejected:
                cause = "tool_error"
                if self._sent:
                    outcome = "rejected"
            cleanup = await self._drop(self.sequence if outcome == "unknown" else None)
            raise SessionFailure(
                self.sequence, self._phase, cause, outcome, cleanup
            ) from None
        finally:
            self._busy = False
