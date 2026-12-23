import asyncio
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import httpx
from pydantic import ValidationError

from model_pool_mcp.contracts import PoolError
from model_pool_mcp.inference_api import InferenceAPI
from model_pool_mcp.llm_pool import Config, HOP_HEADER
from model_pool_mcp.service import execution_slot

BASE = "http://127.0.0.1:8765"
CHAT = "/v1/chat/completions"
REVISION = "a" * 64
MESSAGES = [{"role": "user", "content": "Say hello"}]
DIRECT = [
    {
        "role": "user",
        "content": "Inspect Python syntax and symbols:\n```python\ndef hello(): pass\n```",
    }
]


def model(id="local", backend="runtime/chat", **overrides):
    return {
        "id": id,
        "runtime_model": backend,
        "endpoint": "http://127.0.0.1:11434",
        "capabilities": ["chat", "streaming", "tools"],
        "ram_mib": 512,
        **overrides,
    }


def config(**overrides):
    return Config.model_validate(
        {"schema_version": 1, "models": [model()], "auto_model": "local", **overrides}
    )


def completion():
    return {
        "id": "test",
        "object": "chat.completion",
        "created": 1,
        "model": "runtime/chat",
        "choices": [
            {
                "index": 0,
                "finish_reason": "stop",
                "message": {"role": "assistant", "content": "hello"},
            }
        ],
    }


class TraceStream(httpx.AsyncByteStream):
    def __init__(self, chunks, block=False):
        self.chunks = chunks
        self.block = block
        self.closed = False

    async def __aiter__(self):
        for chunk in self.chunks:
            yield chunk
        if self.block:
            await asyncio.Event().wait()

    async def aclose(self):
        self.closed = True


class ConfigTests(unittest.TestCase):
    def test_strict_local_config_and_stable_ids(self):
        for overrides in (
            {"endpoint": "http://example.test:1111"},
            {"endpoint": "http://localhost:1111/v1"},
            {"endpoint": "http://secret@127.0.0.1:1111"},
            {"id": "auto"},
            {"discovery": False},
            {"runtime_model": "x:cloud"},
        ):
            with self.subTest(overrides=overrides), self.assertRaises(ValidationError):
                config(models=[model(**overrides)])
        with self.assertRaises(ValidationError):
            config(models=[model(), model(backend="another")])
        self.assertEqual(
            config(models=[model(endpoint="http://[::1]:11434")])
            .models[0]
            .url("/api/tags"),
            "http://[::1]:11434/api/tags",
        )

    def test_shared_cpu_and_vram_admission(self):
        from model_pool_mcp.resources import admit_attached

        settings = {
            "ram_mib": 640,
            "vram_mib": 512,
            "device": 0,
            "budget_mib": 512,
            "reserve_mib": 2048,
        }
        with patch("model_pool_mcp.resources.available_mib", return_value=4096):
            with self.assertRaisesRegex(PoolError, "RAM"):
                admit_attached(**settings, resident_ram_mib=0)
            with patch("model_pool_mcp.resources.gpu", return_value={"free_mib": 256}):
                with self.assertRaisesRegex(PoolError, "VRAM"):
                    admit_attached(**settings, resident_ram_mib=256)
            with patch("model_pool_mcp.resources.gpu", return_value=None):
                with self.assertRaisesRegex(PoolError, "unknown"):
                    admit_attached(**settings, resident_ram_mib=256)
            with patch("model_pool_mcp.resources.gpu", return_value={"free_mib": 768}):
                admit_attached(**settings, resident_ram_mib=256)


class InferenceTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        env = patch.dict(os.environ, {"MODEL_POOL_HOME": self.home.name})
        env.start()
        self.addCleanup(env.stop)
        self.calls = []
        self.inventory = [{"name": "runtime/chat", "digest": REVISION}]
        self.specialized_calls = []
        self.response = None
        self.admission = patch("model_pool_mcp.llm_pool.admit_attached")
        self.admit = self.admission.start()
        self.addCleanup(self.admission.stop)
        self.backend = httpx.AsyncClient(transport=httpx.MockTransport(self.upstream))
        self.addAsyncCleanup(self.backend.aclose)
        self.set_api(config())

    def set_api(self, configuration):
        self.app = InferenceAPI(configuration, self.backend)
        self.app.router.executor = self.specialist
        self.client = httpx.AsyncClient(
            transport=httpx.ASGITransport(app=self.app), base_url=BASE
        )
        self.addAsyncCleanup(self.client.aclose)

    def upstream(self, request):
        self.assertEqual(request.headers[HOP_HEADER], "1")
        payload = json.loads(request.content) if request.content else None
        self.calls.append((request.url.path, payload))
        path = request.url.path
        if path == "/api/tags":
            return httpx.Response(200, json={"models": self.inventory})
        if path == "/api/ps":
            return httpx.Response(200, json={"models": []})
        if path == "/v1/models":
            return httpx.Response(
                200, json={"data": [{"id": name["name"]} for name in self.inventory]}
            )
        self.assertEqual(path, CHAT)
        if self.response is not None:
            return self.response
        return httpx.Response(200, json=completion())

    def specialist(self, request, **kwargs):
        self.specialized_calls.extend(request.capabilities)
        return {
            "status": "ok",
            "result": {"answer": "fixture"},
            "operations": [
                {"capability": capability, "provenance": {"engine": "fixture"}}
                for capability in request.capabilities
            ],
        }

    async def chat(self, **overrides):
        return await self.client.post(
            CHAT, json={"model": "local", "messages": MESSAGES, **overrides}
        )

    async def test_health_inventory_configured_ids_and_one_probe(self):
        self.inventory.append(
            {"name": "remote", "remote_host": "example.test", "digest": REVISION}
        )
        self.set_api(
            config(
                models=[model(), model("another", "remote"), model("absent", "missing")]
            )
        )
        listing = await self.client.get("/v1/models")
        self.assertEqual(
            [row["id"] for row in listing.json()["data"]], ["auto", "local"]
        )
        self.assertEqual(self.calls, [("/api/tags", None)])

    async def test_three_routes_and_explicit_model_pinning(self):
        response = await self.chat(model="auto", messages=DIRECT)
        self.assertEqual(response.headers["x-model-pool-route"], "specialized")
        self.assertEqual(response.json()["choices"][0]["message"]["role"], "assistant")
        self.assertEqual(self.calls, [])
        self.assertEqual(self.specialized_calls, ["inspect_python"])
        self.specialized_calls.clear()
        explicit = await self.chat(messages=DIRECT)
        self.assertEqual(explicit.headers["x-model-pool-route"], "llm")
        self.assertEqual(explicit.headers["x-model-pool-revision"], REVISION)
        self.assertEqual(self.calls[-1][1]["model"], "runtime/chat")
        self.assertEqual(self.calls[-1][1]["messages"], DIRECT)
        self.assertEqual(self.specialized_calls, [])
        auto = await self.chat(model="auto", messages=MESSAGES)
        self.assertEqual(auto.headers["x-model-pool-reason"], "configured_auto_model")
        self.assertEqual(auto.json()["model"], "auto")

    async def test_combined_orders_steps_once_and_preserves_provenance(self):
        request = {
            "capabilities": ["inspect_python", "solve_linear"],
            "inputs": {"code": "pass", "matrix": [[1]], "values": [2]},
        }
        response = await self.chat(model="auto", model_pool={"specialized": request})
        self.assertEqual(response.headers["x-model-pool-route"], "combined")
        self.assertEqual(self.specialized_calls, ["inspect_python", "solve_linear"])
        self.assertEqual([path for path, _ in self.calls].count(CHAT), 1)
        payload = self.calls[-1][1]
        self.assertEqual(payload["messages"][:-1], MESSAGES)
        transcript = json.loads(payload["messages"][-1]["content"].split("\n", 1)[1])
        self.assertEqual(
            [op["capability"] for op in transcript["operations"]],
            self.specialized_calls,
        )
        self.assertEqual(
            response.json()["model_pool"]["operations"][0]["provenance"]["engine"],
            "fixture",
        )

    async def test_combined_reuses_the_actual_specialist_graph_under_one_lock(self):
        self.app.router.executor = None
        request = {
            "capabilities": ["inspect_python", "solve_linear"],
            "inputs": {"code": "def hello(): pass", "matrix": [[1]], "values": [2]},
        }
        response = await self.chat(model="auto", model_pool={"specialized": request})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["x-model-pool-route"], "combined")
        summary = response.json()["model_pool"]["operations"]
        self.assertEqual(
            [op["capability"] for op in summary], ["inspect_python", "solve_linear"]
        )
        transcript = json.loads(
            self.calls[-1][1]["messages"][-1]["content"].split("\n", 1)[1]
        )
        self.assertTrue(transcript["result_evidence"])
        self.assertEqual(
            transcript["result"]["inspect_python"]["symbols"][0]["name"], "hello"
        )

    async def test_combined_fails_before_backend_on_missing_input_or_failed_step(self):
        typed = {
            "capabilities": ["inspect_python", "solve_linear"],
            "inputs": {"code": "pass"},
        }
        with patch.object(self.app.router, "executor", None):
            response = await self.chat(model="auto", model_pool={"specialized": typed})
        self.assertEqual(response.status_code, 400)
        self.assertIn(response.json()["error"]["code"], {"missing_inputs", "matrix"})
        self.assertFalse(self.specialized_calls)
        self.assertFalse(self.calls)
        typed["inputs"].update({"matrix": [[1]], "values": [2]})
        with patch.object(
            self.app.router,
            "executor",
            side_effect=PoolError("inference_failure", "fixture"),
        ) as step:
            response = await self.chat(model="auto", model_pool={"specialized": typed})
        self.assertEqual(response.status_code, 502)
        step.assert_called_once()
        self.assertFalse(self.calls)

    async def test_context_controls_and_tool_history_are_passed_through(self):
        messages = [
            {"role": "system", "content": "Use the tools only as instructed"},
            *DIRECT,
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "call_1",
                        "type": "function",
                        "function": {"name": "inspect", "arguments": "{}"},
                    }
                ],
            },
            {"role": "tool", "content": "complete", "tool_call_id": "call_1"},
        ]
        tools = [
            {
                "type": "function",
                "function": {"name": "inspect", "parameters": {"type": "object"}},
            }
        ]
        response = await self.chat(
            model="auto", messages=messages, tools=tools, tool_choice="auto"
        )
        self.assertEqual(response.headers["x-model-pool-route"], "llm")
        forwarded = self.calls[-1][1]
        self.assertEqual(forwarded["messages"], messages)
        self.assertEqual(forwarded["tools"], tools)
        response = await self.chat(
            model="auto", messages=DIRECT, max_completion_tokens=16
        )
        self.assertEqual(response.headers["x-model-pool-route"], "llm")
        self.assertEqual(self.calls[-1][1]["max_tokens"], 16)
        self.assertFalse(self.specialized_calls)

    async def test_ambiguous_intent_defaults_to_llm_without_classification(self):
        messages = [
            {"role": "user", "content": "Could you inspect or explain Python maybe?"}
        ]
        response = await self.chat(model="auto", messages=messages)
        self.assertEqual(response.headers["x-model-pool-route"], "llm")
        self.assertEqual(self.calls[-1][1]["messages"], messages)
        self.assertFalse(self.specialized_calls)

    async def test_stream_preserves_tool_delta_usage_and_end_marker(self):
        tool_call = {
            "index": 0,
            "id": "call_1",
            "type": "function",
            "function": {"name": "inspect", "arguments": "{}"},
        }
        delta = {
            "object": "chat.completion.chunk",
            "choices": [{"delta": {"tool_calls": [tool_call]}}],
        }
        usage = {
            "object": "chat.completion.chunk",
            "choices": [],
            "usage": {"total_tokens": 2},
        }
        wire = f"data: {json.dumps(delta)}\r\n\r\ndata: {json.dumps(usage)}\n\ndata: [DONE]\n\n".encode()
        stream = TraceStream([wire[:15], wire[15:]])
        self.response = httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=stream
        )
        response = await self.chat(
            model="auto", stream=True, stream_options={"include_usage": True}
        )
        self.assertEqual(response.headers["content-type"], "text/event-stream")
        frames = [
            line[6:] for line in response.text.splitlines() if line.startswith("data: ")
        ]
        self.assertEqual(
            json.loads(frames[0])["choices"][0]["delta"]["tool_calls"][0], tool_call
        )
        self.assertEqual(json.loads(frames[1])["usage"], {"total_tokens": 2})
        self.assertEqual(json.loads(frames[0])["model"], "auto")
        self.assertEqual(frames[2], "[DONE]")
        self.assertTrue(stream.closed)

    async def test_non_streaming_preserves_tool_calls(self):
        document = completion()
        document["choices"] = [
            {
                "index": 0,
                "finish_reason": "tool_calls",
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": "call_1",
                            "type": "function",
                            "function": {"name": "inspect", "arguments": "{}"},
                        }
                    ],
                },
            }
        ]
        self.response = httpx.Response(200, json=document)
        response = await self.chat()
        self.assertEqual(response.json()["choices"], document["choices"])

    async def test_errors_do_not_retry_fall_back_or_disclose_upstream_body(self):
        missing = await self.chat(model="does-not-exist")
        self.assertEqual(missing.status_code, 404)
        self.assertFalse(self.calls)
        self.response = httpx.Response(400, text="private prompt")
        rejected = await self.chat()
        self.assertEqual(rejected.json()["error"]["code"], "backend_rejected")
        self.assertNotIn("private prompt", rejected.text)
        self.assertEqual([path for path, _ in self.calls].count(CHAT), 1)
        self.assertFalse(self.specialized_calls)
        self.inventory.clear()
        unavailable = await self.chat()
        self.assertEqual(unavailable.status_code, 503)
        self.assertEqual([path for path, _ in self.calls].count(CHAT), 1)
        direct = await self.chat(model="auto", messages=DIRECT)
        self.assertEqual(direct.headers["x-model-pool-route"], "specialized")

    async def test_reject_unsupported_options_and_recursion_at_boundary(self):
        for kwargs in (
            {"response_format": {"type": "json_object"}},
            {"stream_options": {"include_usage": True}},
            {"messages": [{"role": "tool", "content": "result"}]},
            {"max_tokens": 0},
        ):
            response = await self.chat(**kwargs)
            self.assertEqual(response.status_code, 400)
        recursive = await self.client.get("/v1/models", headers={HOP_HEADER: "1"})
        self.assertEqual(recursive.json()["error"]["code"], "recursive_request")
        wrong_origin = await self.client.get(
            "/v1/models", headers={"origin": "http://example.test"}
        )
        self.assertEqual(wrong_origin.status_code, 403)
        self.assertFalse(self.calls)

    async def test_disabled_feature_and_explicit_generic_attached_provider(self):
        self.set_api(
            config(
                models=[model(runtime="openai", discovery=False, capabilities=["chat"])]
            )
        )
        denied = await self.chat(stream=True)
        self.assertEqual(denied.json()["error"]["code"], "unsupported_feature")
        self.assertFalse(self.calls)
        allowed = await self.chat()
        self.assertEqual(allowed.status_code, 200)
        self.assertEqual([path for path, _ in self.calls], [CHAT])

    async def test_resource_rejection_and_cross_process_contention(self):
        self.admit.side_effect = PoolError("resource_budget", "fixture")
        denied = await self.chat()
        self.assertEqual(denied.status_code, 503)
        self.assertNotIn(CHAT, [path for path, _ in self.calls])
        payload = json.dumps(
            {"capabilities": ["inspect_python"], "inputs": {"code": "pass"}}
        )
        with execution_slot():
            busy = await self.chat()
            self.assertEqual(busy.status_code, 429)
            process = await asyncio.create_subprocess_exec(
                sys.executable,
                "-m",
                "model_pool_mcp.cli",
                "run",
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )
            stdout, _ = await process.communicate(payload.encode())
            self.assertEqual(json.loads(stdout)["error"]["code"], "busy")
        self.admit.side_effect = None
        self.assertEqual((await self.chat()).status_code, 200)

    async def test_stream_disconnect_closes_upstream_and_releases_slot(self):
        delta = {"object": "chat.completion.chunk", "choices": []}
        stream = TraceStream([f"data: {json.dumps(delta)}\n\n".encode()], block=True)
        self.response = httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=stream
        )
        events = asyncio.Queue()
        events.put_nowait(
            {
                "type": "http.request",
                "body": json.dumps(
                    {"model": "local", "stream": True, "messages": MESSAGES}
                ).encode(),
            }
        )
        scope = {
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "path": CHAT,
            "headers": [(b"host", b"127.0.0.1:8765")],
            "query_string": b"",
        }

        async def send(message):
            if message["type"] == "http.response.body":
                with self.assertRaises(PoolError) as busy, execution_slot():
                    self.fail("Reservation released before disconnect")
                self.assertEqual(busy.exception.code, "busy")
                events.put_nowait({"type": "http.disconnect"})

        await asyncio.wait_for(self.app(scope, events.get, send), 2)
        self.assertTrue(stream.closed)
        with execution_slot():
            pass

    async def test_deadline_errors_cancel_upstream_and_release_slot(self):
        self.set_api(config(models=[model(timeout_seconds=0.04)]))
        stream = TraceStream([], block=True)
        self.response = httpx.Response(200, stream=stream)
        response = await self.chat()
        self.assertEqual(response.status_code, 504)
        self.assertTrue(stream.closed)
        with execution_slot():
            pass

    async def test_malformed_stream_ends_with_error_without_fake_success(self):
        stream = TraceStream([b"data: invalid\n\n"])
        self.response = httpx.Response(
            200, headers={"content-type": "text/event-stream"}, stream=stream
        )
        response = await self.chat(stream=True)
        self.assertIn('"code":"backend_response"', response.text)
        self.assertNotIn("[DONE]", response.text)
        self.assertTrue(stream.closed)

    async def test_cancelled_specialized_worker_exits_before_reservation_release(self):
        self.app.router.executor = None
        started = asyncio.Event()
        loop = asyncio.get_running_loop()
        processes = []
        popen = subprocess.Popen

        def slow_worker(*args, **kwargs):
            proc = popen(
                [sys.executable, "-c", "import time; time.sleep(20)"], **kwargs
            )
            processes.append(proc)
            loop.call_soon_threadsafe(started.set)
            return proc

        events = asyncio.Queue()
        events.put_nowait(
            {
                "type": "http.request",
                "body": json.dumps({"model": "auto", "messages": DIRECT}).encode(),
            }
        )
        scope = {
            "type": "http",
            "method": "POST",
            "scheme": "http",
            "path": CHAT,
            "headers": [(b"host", b"127.0.0.1:8765")],
            "query_string": b"",
        }

        async def send(message):
            self.fail(f"Unexpected response after disconnect: {message['type']}")

        with patch("model_pool_mcp.service.subprocess.Popen", side_effect=slow_worker):
            task = asyncio.create_task(self.app(scope, events.get, send))
            await asyncio.wait_for(started.wait(), 2)
            events.put_nowait({"type": "http.disconnect"})
            await asyncio.wait_for(task, 2)
        self.assertIsNotNone(processes[0].returncode)
        with execution_slot():
            pass
