"""One pool, two independently launched stdio consumers with separate file grants."""

import json
import os
import sys
import tempfile
import threading
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from model_pool_mcp.contracts import Request
from model_pool_mcp.policy import freeze
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import execute, execution_slot, preview


@asynccontextmanager
async def client(consumer, excluded, minimum_risk="standard"):
    config = StdioServerParameters(
        command=sys.executable,
        args=["-m", "model_pool_mcp.server"],
        env={
            **os.environ,
            "MODEL_POOL_CONSUMER": consumer,
            "MODEL_POOL_EXCLUDE": excluded,
            "MODEL_POOL_MIN_RISK": minimum_risk,
        },
    )
    async with stdio_client(config) as pipes, ClientSession(*pipes) as session:
        await session.initialize()
        yield session


class Consumers(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        env = patch.dict(os.environ, XDG_RUNTIME_DIR=tmp.name, MODEL_POOL_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)

    async def test_unscoped_discovery_keeps_host_path_local(self):
        from model_pool_mcp.service import discover

        with patch.dict(os.environ):
            os.environ.pop("MODEL_POOL_CONSUMER", None)
            self.assertEqual(discover()["storage_path"], str(self.root))
            config = StdioServerParameters(
                command=sys.executable,
                args=["-m", "model_pool_mcp.server"],
                env=dict(os.environ),
            )
            async with stdio_client(config) as pipes, ClientSession(*pipes) as session:
                await session.initialize()
                response = await session.call_tool("capabilities", {})
                self.assertFalse(response.isError)
                self.assertIsNone(response.structuredContent["storage_path"])
                self.assertNotIn(str(self.root), response.model_dump_json())

    async def test_invalid_tool_arguments_are_private(self):
        marker = "synthetic-private-input"
        invalid = {"file_type": marker}
        cases = [
            ("ask", {"instruction": "metadata", "inputs": invalid}),
            ("analyze", {"request": {"inputs": invalid}}),
            ("preview", {"request": {"prompt": marker}}),
            ("specialized", {"request": {"inputs": {marker: 1}}}),
            ("classify", {"text": "test", "labels": marker}),
            ("verify_claim", {"claim": "test", "evidence": [marker]}),
            ("embed", {"texts": marker, "role": "passage"}),
            ("rerank", {"query": "test", "passages": marker}),
            ("inspect_python", {"code": {marker: True}}),
        ]
        async with client("private-errors", "") as session:
            for name, args in cases:
                with self.subTest(tool=name):
                    reply = await session.call_tool(name, args)
                    self.assertTrue(reply.isError)
                    self.assertIsNone(reply.structuredContent)
                    self.assertNotIn(marker, reply.model_dump_json())
                    self.assertNotIn("input_value", reply.model_dump_json())
                    self.assertIn("Invalid tool arguments", reply.content[0].text)
            reply = await session.call_tool("inspect_python", {"code": "x = 1"})
            self.assertFalse(reply.isError)
            self.assertEqual(reply.structuredContent["status"], "ok")

    async def test_tool_error_does_not_quote_exception_or_swallow_cancellation(self):
        import asyncio

        from mcp.server.fastmcp import FastMCP
        from mcp.server.fastmcp.exceptions import ToolError

        from model_pool_mcp.server import mcp

        with patch.object(FastMCP, "call_tool", side_effect=ToolError("private")):
            with self.assertRaisesRegex(ToolError, "^Tool call failed") as caught:
                await mcp.call_tool("analyze", {})
            self.assertNotIn("private", str(caught.exception))
        with (
            patch.object(FastMCP, "call_tool", side_effect=asyncio.CancelledError),
            self.assertRaises(asyncio.CancelledError),
        ):
            await mcp.call_tool("analyze", {})

    def issue(self, consumer, words):
        path = self.root / (consumer + ".txt")
        path.write_text(words)
        with patch.dict(os.environ, MODEL_POOL_CONSUMER=consumer):
            return grant(path)["file_ref"]

    async def test_opposite_policies_and_shared_admission(self):
        async with (
            client("books", "stats,embed") as a,
            client("events", "literal,rerank") as b,
        ):
            # Start the short lifetime after both subprocesses have initialized.
            left = self.issue("books", "private-left sales")
            right = self.issue("events", "private-right public events")

            async def invoke(session, tool, args):
                response = await session.call_tool(tool, args)
                self.assertFalse(response.isError)
                out = response.structuredContent
                payload = json.dumps(out)
                for private in (
                    left,
                    right,
                    str(self.root),
                    "private-right" if session is a else "private-left",
                ):
                    self.assertNotIn(private, payload)
                return out

            for session, own, other, count in (
                (a, left, right, 2),
                (b, right, left, 3),
            ):
                caps = await invoke(session, "capabilities", {})
                self.assertIsNone(caps["storage_path"])
                request = {"capabilities": ["count"], "inputs": {}, "file_ref": own}
                out = await invoke(session, "analyze", {"request": request})
                self.assertEqual(out["status"], "ok", out.get("error", {}).get("code"))
                self.assertEqual(out["result"]["words"], count)
                self.assertEqual(out["execution"]["models_loaded"], 0)
                for tool in ("preview", "analyze"):
                    denial = await invoke(
                        session, tool, {"request": dict(request, file_ref=other)}
                    )
                    self.assertEqual(denial["error"]["code"], "invalid_reference")
                with execution_slot():
                    self.assertEqual(
                        (await invoke(session, "analyze", {"request": request}))[
                            "error"
                        ]["code"],
                        "busy",
                    )
                    self.assertEqual(
                        (await invoke(session, "preview", {"request": request}))[
                            "status"
                        ],
                        "preview",
                    )
            stats = {
                "request": {
                    "capabilities": ["stats"],
                    "inputs": {"values": [2, 4, 8]},
                    "policy": {"exclude": []},
                }
            }
            self.assertEqual(
                (await invoke(a, "analyze", stats))["error"]["code"], "excluded"
            )
            self.assertEqual((await invoke(b, "analyze", stats))["status"], "ok")
            literal = {"instruction": 'Find "public"', "file_ref": right}
            self.assertEqual(
                (await invoke(b, "ask", literal))["error"]["code"], "excluded"
            )
            self.assertEqual(
                (await invoke(a, "embed", {"texts": ["x"], "role": "query"}))["error"][
                    "code"
                ],
                "excluded",
            )
            with patch.dict(os.environ, MODEL_POOL_CONSUMER="events"):
                revoke(left)
            req = {
                "request": {"capabilities": ["count"], "inputs": {}, "file_ref": left}
            }
            self.assertEqual((await invoke(a, "analyze", req))["status"], "ok")
            with patch.dict(os.environ, MODEL_POOL_CONSUMER="books"):
                revoke(left)
            self.assertEqual(
                (await invoke(a, "analyze", req))["error"]["code"], "invalid_reference"
            )

    def test_elapsed_grant_after_resume(self):
        # A suspended client must acquire a new grant even when the file is unchanged.
        with (
            patch.dict(os.environ, MODEL_POOL_CONSUMER="books"),
            patch("model_pool_mcp.references.time") as clock,
        ):
            clock.time.return_value = 1000
            token = self.issue("books", "private-left sales")
            req = Request(capabilities=["count"], file_ref=token, inputs={})
            clock.time.return_value = 8200
            for handle in (preview, execute):
                out = handle(req)
                self.assertEqual(out["error"]["code"], "invalid_reference")
                self.assertFalse(out.get("result"))
                self.assertEqual(out["execution"]["models_loaded"], 0)

    def test_scoped_pins_limits_and_errors(self):
        req = Request(
            capabilities=["count", "stats"],
            inputs={"text": "demo", "values": [1, 2, 3]},
        )
        for invalid in (
            {"MODEL_POOL_CONSUMER": ""},
            {"MODEL_POOL_CONSUMER": "../test"},
            {"MODEL_POOL_EXCLUDE": "stats,typo"},
            {"MODEL_POOL_MAX_STEPS": "0"},
            {"MODEL_POOL_MIN_RISK": "wrong"},
        ):
            with patch.dict(os.environ, invalid):
                self.assertEqual(preview(req)["error"]["code"], "invalid_config")
        with patch.dict(os.environ, MODEL_POOL_MAX_STEPS="1"):
            self.assertEqual(execute(req)["error"]["code"], "step_budget")
            self.assertEqual(req.policy.max_steps, 64)
        with patch.dict(os.environ, MODEL_POOL_CONSUMER="books"):
            req.policy = type(req.policy)(**freeze())
            self.assertEqual(preview(req)["status"], "preview")
            with patch.dict(os.environ, MODEL_POOL_CONSUMER="events"):
                self.assertEqual(preview(req)["error"]["code"], "profile_mismatch")
        self.assertEqual(preview(req)["error"]["code"], "profile_mismatch")

    async def test_minimum_risk_over_stdio(self):
        async with (
            client("audit", "embed", "critical") as audit,
            client("notes", "ocr") as notes,
        ):

            async def tool(session, name, **args):
                reply = await session.call_tool(name, args)
                self.assertFalse(reply.isError)
                return reply.structuredContent

            for session, risk, excluded in (
                (audit, "critical", "embed"),
                (notes, "standard", "ocr"),
            ):
                caps = await tool(session, "capabilities")
                self.assertEqual(caps["admission"]["minimum_risk"], risk)
                self.assertEqual(caps["admission"]["exclude"], [excluded])
            req = {
                "capabilities": ["count"],
                "inputs": {"text": "test"},
                "policy": {"risk": "standard"},
            }
            for method in ("preview", "analyze"):
                out = await tool(audit, method, request=req)
                self.assertEqual(out["status"], "abstain")
                self.assertFalse(out["execution"]["steps"])
            for prompt in ("Count words", "Conta as palavras"):
                out = await tool(
                    audit,
                    "ask",
                    instruction=prompt,
                    inputs=req["inputs"],
                    policy=req["policy"],
                )
                self.assertEqual(
                    out["error"]["code"], "independent_verification_unavailable"
                )
            self.assertEqual(
                (await tool(notes, "analyze", request=req))["status"], "ok"
            )
            req["policy"]["risk"] = "critical"
            self.assertEqual(
                (await tool(notes, "analyze", request=req))["status"], "abstain"
            )
            exact = {
                "capabilities": ["solve_linear"],
                "inputs": {"matrix": [[2]], "values": [4]},
            }
            plan = await tool(audit, "preview", request=exact)
            self.assertEqual(plan["planning"]["risk"], "critical")
            self.assertEqual(len(plan["planning"]["graph"]), 2)

    def test_cancelled_and_revoked_before_return(self):
        with patch.dict(os.environ, MODEL_POOL_CONSUMER="events"):
            ref = self.issue("events", "private-right")
            req = Request(capabilities=["count"], inputs={}, file_ref=ref)
            cancelled = threading.Event()
            cancelled.set()
            self.assertEqual(
                execute(req, cancelled=cancelled)["error"]["code"], "cancelled"
            )
            from model_pool_mcp.daily import Run

            original = Run.solve

            def during(run, goal):
                result = original(run, goal)
                revoke(ref)
                return result

            with patch.object(Run, "solve", during):
                denied = execute(req)
            self.assertEqual(denied["error"]["code"], "invalid_reference")
            self.assertNotIn("result", denied)
            self.assertNotIn("private-right", json.dumps(denied))
            self.assertEqual(denied["failure_trace"]["phase"], "return")
            self.assertEqual(denied["failure_trace"]["charged_steps"], ["count"])
            self.assertEqual(denied["execution"]["models_loaded"], 0)
            self.assertNotIn(ref, json.dumps(denied))
            self.assertNotIn(str(self.root), json.dumps(denied))
            rejected = execute(req)
            self.assertEqual(rejected["failure_trace"]["phase"], "source")
            self.assertEqual(rejected["execution"]["steps_used"], 0)

    def test_revocation_overrides_source_dependent_errors(self):
        from model_pool_mcp.contracts import PoolError
        from model_pool_mcp.daily import Run

        with patch.dict(os.environ, MODEL_POOL_CONSUMER="events"):
            ref = self.issue("events", "private-right")
            req = Request(capabilities=["count"], inputs={}, file_ref=ref)

            def failing(run, goal):
                run.trace.operations.append(
                    {"capability": "count", "error": "empty_result"}
                )
                revoke(ref)
                raise PoolError("empty_result", "private-right")

            with patch.object(Run, "solve", failing):
                out = execute(req)
            self.assertEqual(out["error"]["code"], "invalid_reference")
            self.assertEqual(out["failure_trace"]["worker_errors"], [])
            self.assertNotIn("result", out)
            for value in (ref, "empty_result", "private-right"):
                self.assertNotIn(value, json.dumps(out))


class TimingTests(unittest.TestCase):
    def setUp(self):
        from model_pool_mcp.server import SessionTiming

        env = patch.dict(os.environ, MODEL_POOL_CONSUMER="clock-a")
        env.start()
        self.addCleanup(env.stop)
        self.clock = SessionTiming()
        self.req = Request(
            capabilities=["rerank"],
            language="en",
            inputs={
                "query": "private-marker",
                "passages": ["sensitive", "private-candidate"],
            },
        )
        self.plan = {
            "threads": 1,
            "profile": "adaptive",
            "risk": "standard",
            "budget_seconds": 1,
        }
        self.prov = {"model": "pilot", "revision": "v1"}

    def record(self, ms, **changes):
        self.clock.observe(
            self.req,
            {
                "planning": self.plan,
                "status": "ok",
                "execution": {"models_loaded": 1, "elapsed_ms": ms},
                "result_evidence": {"rerank": ["e0"]},
                "result": {"ranking": [1, 0]},
                "operations": [{"provenance": self.prov}],
                **changes,
            },
        )

    def review(self, revision="v1", **changes):
        plan = {
            **self.plan,
            "graph": [
                {"id": "rerank", "provider": {"id": "pilot", "revision": revision}}
            ],
            "cost_review": {},
            **changes,
        }
        self.clock.observe(
            self.req.model_copy(update={"preview": True}),
            {"planning": plan, "status": "preview"},
        )
        return plan["cost_review"].get("session_timing")

    def test_scoped_successes_only(self):
        for i in range(7):
            self.record(1000 + i)
        for status in ("error", "partial", "clarify", "abstain"):
            self.record(1, status=status)
        self.record(1, result_evidence={})
        self.record(1, execution={"models_loaded": 2, "elapsed_ms": 1})
        self.record(0)
        self.assertIsNone(self.review())
        self.record(1007)
        review = self.review()
        self.assertEqual(review["median_elapsed_ms"], 1003.5)
        self.assertTrue(review["deadline_risk"])
        self.assertFalse(self.review(budget_seconds=2)["deadline_risk"])
        self.assertEqual(self.review()["successful_requests"], 8)
        for secret in ("private-marker", "private-candidate", "sensitive", "clock-a"):
            self.assertNotIn(secret, repr(self.clock.samples))
        with patch.dict(os.environ, MODEL_POOL_CONSUMER="clock-b"):
            self.assertIsNone(self.review())
            self.record(3)
        self.assertEqual(self.review(), review)
        self.clock = type(self.clock)()
        self.assertIsNone(self.review())

    def test_route_boundaries(self):
        for _ in range(8):
            self.record(500)
        self.assertIsNone(self.review(revision="v2"))
        self.assertIsNone(self.review(threads=2))
        self.assertIsNone(self.review(profile="reproducible"))
        self.assertIsNone(self.review(risk="critical"))
        self.assertIsNone(
            self.review(graph=[{"id": "rerank", "unavailable": "excluded"}])
        )
        self.req.language = "pt"
        self.assertIsNone(self.review())
        self.req.language = "en"
        self.req.inputs.query = "different content"
        self.assertIsNotNone(self.review())
        self.req.inputs.passages.append("new")
        self.assertIsNone(self.review())
        self.req.inputs.passages = ["long" * 33, "right"]
        self.assertIsNone(self.review())

    def test_window_and_eviction(self):
        for i in range(40):
            self.record(10 + i)
        self.assertEqual(self.review()["successful_requests"], 32)
        self.assertEqual(self.review()["median_elapsed_ms"], 33.5)
        for i in range(self.clock.capacity):
            self.prov["revision"] = str(i)
            self.record(300)
        self.assertEqual(len(self.clock.samples), self.clock.capacity)
        self.assertIsNone(self.review())

    def test_stdio_denied_local_notification_stops_before_reading_input(self):
        import socket

        from model_pool_mcp import server

        seen = []

        def refuse(sock, data):
            seen.append((sock.family, data, threading.current_thread()))
            raise PermissionError("private marker")

        with (
            patch.object(socket.socket, "send", refuse),
            patch.object(server.mcp, "run") as run,
            self.assertRaisesRegex(SystemExit, "^stdio_unavailable") as stopped,
        ):
            server.main()
        run.assert_not_called()
        self.assertIsNone(server._timing)
        self.assertNotIn("private marker", str(stopped.exception))
        (attempt,) = seen
        self.assertEqual(attempt[:2], (socket.AF_UNIX, b"\0"))
        self.assertIsNot(attempt[2], threading.current_thread())

    def test_stdio_socket_creation_failure_is_sanitized(self):
        from model_pool_mcp import server

        with (
            patch("socket.socketpair", side_effect=OSError("private marker")),
            patch.object(server.mcp, "run") as run,
            self.assertRaisesRegex(SystemExit, "^stdio_unavailable") as stopped,
        ):
            server.main()
        run.assert_not_called()
        self.assertNotIn("private marker", str(stopped.exception))

    def test_stdio_opt_in(self):
        from model_pool_mcp import server
        from model_pool_mcp.contracts import PoolError

        with (
            patch.dict(os.environ, MODEL_POOL_SESSION_TIMING="1"),
            patch.object(server.mcp, "run") as run,
        ):
            os.environ.pop("MODEL_POOL_CONSUMER")
            with self.assertRaises(PoolError):
                server.main()
            run.assert_not_called()
            os.environ["MODEL_POOL_CONSUMER"] = "clock-a"
            run.side_effect = lambda **kwargs: self.assertIsNotNone(server._timing)
            server.main()
            self.assertIsNone(server._timing)
            os.environ.pop("MODEL_POOL_SESSION_TIMING")
            run.side_effect = lambda **kwargs: self.assertIsNone(server._timing)
            server.main()
