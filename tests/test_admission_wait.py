"""Launcher-only backpressure cannot expand the request's authority or budget."""

import json
import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp import daily
from model_pool_mcp.contracts import AskRequest, PoolError, Request
from model_pool_mcp.policy import admission_limits, fingerprint
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import execute, execution_slot, preview


class AdmissionWait(unittest.TestCase):
    def setUp(self):
        self.home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                MODEL_POOL_HOME=self.home,
                XDG_RUNTIME_DIR=self.home,
                MODEL_POOL_WAIT_MS="250",
                MODEL_POOL_QUEUE_MS="0",
                MODEL_POOL_QUEUE_PER_CONSUMER="0",
                MODEL_POOL_NATIVE_SLOT="0",
            )
        )
        self.request = Request(capabilities=["stats"], inputs={"values": [1, 2, 3]})

    def wait_for_tickets(self, count):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if len(list(Path(self.home).glob("execution.queue/wait-*"))) == count:
                return
            time.sleep(0.005)
        self.fail("Registration timed out")

    def test_registered_order_and_cleanup(self):
        order = []

        def claim(i):
            with execution_slot(queue_ms=5000) as waited:
                self.assertTrue(waited)
                order.append(i)

        with ThreadPoolExecutor(max_workers=4) as pool:
            with execution_slot():
                jobs = []
                for i in range(4):
                    jobs.append(pool.submit(claim, i))
                    self.wait_for_tickets(i + 1)
                with execution_slot(queue_ms=500, native=True):
                    self.assertFalse(order)
            for job in jobs:
                job.result(timeout=5)
        self.assertEqual(order, [0, 1, 2, 3])
        self.wait_for_tickets(0)

    def test_ordered_cancellation_and_timeout(self):
        event = threading.Event()
        with (
            patch.dict(os.environ, MODEL_POOL_WAIT_MS="0", MODEL_POOL_QUEUE_MS="3000"),
            ThreadPoolExecutor(max_workers=2) as pool,
        ):
            with execution_slot():
                first = pool.submit(execute, self.request, cancelled=event)
                self.wait_for_tickets(1)
                second = pool.submit(execute, self.request)
                self.wait_for_tickets(2)
                event.set()
                self.assertEqual(first.result(timeout=2)["error"]["code"], "cancelled")
                self.wait_for_tickets(1)
                with self.assertRaises(PoolError) as err, execution_slot(queue_ms=20):
                    self.fail("Overtaken")
                self.assertEqual(err.exception.code, "busy")
            self.assertEqual(second.result(timeout=3)["status"], "ok")
        self.wait_for_tickets(0)

    def test_ordered_admission_configuration(self):
        old = fingerprint()
        for value in ("-1", "bad", "20001", "500"):
            with patch.dict(os.environ, MODEL_POOL_QUEUE_MS=value):
                self.assertEqual(
                    execute(self.request)["error"]["code"], "invalid_config"
                )
        with patch.dict(os.environ, MODEL_POOL_WAIT_MS="0", MODEL_POOL_QUEUE_MS="500"):
            self.assertNotEqual(old, fingerprint())
            self.assertEqual(admission_limits()["queue_ms"], 500)
            path = Path(self.home) / "execution.queue"
            path.mkdir()
            (path / "wait-abandoned").touch()
            self.assertEqual(execute(self.request)["status"], "ok")

    def test_ordered_revocation_and_capacity(self):
        path = Path(self.home) / "source.txt"
        path.write_text("hidden message")
        token = grant(path)["file_ref"]
        req = Request(capabilities=["count"], file_ref=token, inputs={})
        with (
            patch.dict(os.environ, MODEL_POOL_QUEUE_MS="3000", MODEL_POOL_WAIT_MS="0"),
            ThreadPoolExecutor(max_workers=1) as pool,
            patch("model_pool_mcp.admission.MAX_WAITING", 1),
        ):
            with execution_slot():
                job = pool.submit(execute, req)
                self.wait_for_tickets(1)
                out = execute(self.request)
                self.assertEqual(out["error"]["code"], "busy")
                self.assertEqual(out["failure_trace"]["charged_steps"], [])
                revoke(token)
            denied = job.result(timeout=3)
            self.assertEqual(denied["error"]["code"], "invalid_reference")
            self.assertNotIn("hidden", str(denied))
            self.assertEqual(denied["failure_trace"]["charged_steps"], [])

    def test_group_ordering_needs_trusted_identity(self):
        with patch.dict(
            os.environ, MODEL_POOL_WAIT_MS="0", MODEL_POOL_QUEUE_PER_CONSUMER="1"
        ):
            os.environ.pop("MODEL_POOL_CONSUMER", None)
            for timeout in ("0", "500"):
                with patch.dict(os.environ, MODEL_POOL_QUEUE_MS=timeout):
                    self.assertEqual(
                        execute(self.request)["error"]["code"], "invalid_config"
                    )
            with patch.dict(
                os.environ, MODEL_POOL_QUEUE_MS="500", MODEL_POOL_CONSUMER="library"
            ):
                self.assertTrue(admission_limits()["queue_per_consumer"])
                self.assertEqual(execute(self.request)["status"], "ok")
                self.assertFalse(
                    any("library" in str(p) for p in Path(self.home).rglob("*"))
                )

    def test_only_one_shared_ticket_per_consumer(self):
        launcher = threading.local()
        order = []

        def claim(name, number):
            launcher.name = name
            with execution_slot(queue_ms=5000, queue_per_consumer=True):
                order.append(number)

        with (
            patch(
                "model_pool_mcp.service.consumer_scope",
                side_effect=lambda: launcher.name,
            ),
            ThreadPoolExecutor(max_workers=3) as pool,
        ):
            with execution_slot():
                a = pool.submit(claim, "a", 1)
                self.wait_for_tickets(1)
                b = pool.submit(claim, "a", 2)
                deadline = time.monotonic() + 2
                while not list(Path(self.home).glob("execution-a.queue/wait-*")):
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.005)
                self.wait_for_tickets(1)
                c = pool.submit(claim, "b", 3)
                self.wait_for_tickets(2)
            for job in (a, b, c):
                job.result(timeout=5)
        self.assertEqual(order, [1, 3, 2])

    def test_registration_deadline_is_shared(self):
        with (
            patch.dict(os.environ, MODEL_POOL_CONSUMER="library"),
            patch("model_pool_mcp.admission.ordered_acquire") as acquire,
            execution_slot(queue_ms=250, queue_per_consumer=True),
        ):
            self.assertEqual(acquire.call_count, 2)
            first, second = acquire.call_args_list
            self.assertEqual(first.args[2], second.args[2])

    def test_available_after_contention(self):
        self.assertEqual(admission_limits()["wait_ms"], 250)
        before = fingerprint()
        with patch.dict(os.environ, MODEL_POOL_WAIT_MS="0"):
            self.assertNotEqual(fingerprint(), before)
        with patch(
            "model_pool_mcp.service.fcntl.flock",
            side_effect=[BlockingIOError, None, None],
        ):
            out = execute(self.request)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["execution"]["steps_used"], 1)

    def test_native_slot_is_bounded_and_opt_in(self):
        baseline = fingerprint()
        self.assertFalse(admission_limits()["native_slot"])
        path = Path(self.home) / "short.txt"
        path.write_text("a red door")
        token = grant(path)["file_ref"]
        count = Request(
            capabilities=["count", "literal"], file_ref=token, inputs={"query": "door"}
        )
        with patch.dict(os.environ, MODEL_POOL_NATIVE_SLOT="1", MODEL_POOL_WAIT_MS="0"):
            self.assertNotEqual(baseline, fingerprint())
            self.assertTrue(admission_limits()["native_slot"])
            for req in (self.request, count):
                self.assertEqual(preview(req)["planning"]["execution_slot"], "native")
                with (
                    execution_slot(),
                    patch("model_pool_mcp.service._run_step") as worker,
                ):
                    out = execute(req)
                    worker.assert_not_called()
                    self.assertEqual(out["status"], "ok", out.get("error"))
                with execution_slot(native=True):
                    self.assertEqual(execute(req)["error"]["code"], "busy")
            revoke(token)
            self.assertEqual(execute(count)["error"]["code"], "invalid_reference")
        with patch.dict(os.environ, MODEL_POOL_NATIVE_SLOT="2"):
            self.assertEqual(execute(self.request)["error"]["code"], "invalid_config")

    def test_workers_and_file_dependencies_keep_shared_admission(self):
        path = Path(self.home) / "doc.pdf"
        path.write_bytes(b"%PDF-1.6")
        requests = [
            Request(
                capabilities=["count"], file_ref=grant(path)["file_ref"], inputs={}
            ),
            Request(
                capabilities=["embed"],
                inputs={"texts": ["one"], "embedding_role": "query"},
            ),
            Request(
                capabilities=["stats", "forecast"],
                inputs={"values": list(range(60)), "horizon": 1},
            ),
        ]
        with (
            patch.dict(os.environ, MODEL_POOL_NATIVE_SLOT="1", MODEL_POOL_WAIT_MS="0"),
            execution_slot(),
            patch("model_pool_mcp.service._run_step") as worker,
        ):
            for req in requests:
                self.assertEqual(preview(req)["planning"]["execution_slot"], "shared")
                self.assertEqual(execute(req)["error"]["code"], "busy")
            worker.assert_not_called()

    def test_invalid_or_expired_wait(self):
        for v in ("-1", "1001", "nan"):
            with patch.dict(os.environ, MODEL_POOL_WAIT_MS=v):
                self.assertEqual(
                    execute(self.request)["error"]["code"], "invalid_config"
                )
        with execution_slot(), patch.dict(os.environ, MODEL_POOL_WAIT_MS="2"):
            out = execute(self.request)
        self.assertEqual(out["error"]["code"], "busy")
        self.assertTrue(out["error"]["retryable"])
        self.assertEqual(out["execution"]["steps_used"], 0)

    def test_cancel_during_contention(self):
        cancelled = threading.Event()
        with (
            execution_slot(),
            patch(
                "model_pool_mcp.service.time.sleep",
                side_effect=lambda _: cancelled.set(),
            ),
        ):
            out = execute(self.request, cancelled=cancelled)
        self.assertEqual(out["error"]["code"], "cancelled")
        self.assertEqual(out["execution"]["steps_used"], 0)

    def test_wait_cannot_mask_deadline(self):
        def expired():
            raise PoolError("timeout", "Expired")

        with (
            execution_slot(),
            self.assertRaises(PoolError) as err,
            execution_slot(wait_ms=250, check=expired),
        ):
            self.fail("Entered a busy slot")
        self.assertEqual(err.exception.code, "timeout")

    @contextmanager
    def clock(self, *, opening=0, closing=0, interrupt=None):
        # A first sample of zero must be a valid start, including for preview.
        now = 0.0
        original = daily.selected

        @contextmanager
        def delayed(*args):
            nonlocal now
            with original(*args) as pair:
                now += opening
                yield pair
                now += closing
                if interrupt:
                    interrupt()

        with (
            patch.object(daily, "selected", delayed),
            patch("time.monotonic", side_effect=lambda: now),
        ):
            yield

    def test_deadline_covers_source_setup(self):
        self.request.policy.max_seconds = 1
        for fn in (execute, preview):
            with self.clock(opening=2):
                result = fn(self.request)
            self.assertEqual(result["error"]["code"], "timeout")
            self.assertEqual(result["execution"]["elapsed_ms"], 2000)
            self.assertEqual(result["execution"]["steps_used"], 0)
            self.assertEqual(result["failure_trace"]["phase"], "source")
            self.assertNotIn("result", result)

    def test_deadline_covers_final_grant_checks(self):
        self.request.policy.max_seconds = 1
        self.request.policy.risk = "critical"
        for fn in (execute, preview):
            with self.clock(opening=0.25, closing=0.75):
                out = fn(self.request)
            self.assertEqual(out["error"]["code"], "timeout")
            self.assertEqual(out["execution"]["elapsed_ms"], 1000)
            self.assertEqual(out["failure_trace"]["phase"], "return")
            self.assertEqual(out["execution"]["steps_used"], 2 if fn is execute else 0)
            for name in (
                "result",
                "evidence",
                "operations",
                "planning",
                "result_evidence",
            ):
                self.assertNotIn(name, out)
            self.assertNotIn("critical_checks", out["execution"])

    def test_elapsed_includes_source_and_return(self):
        with self.clock(opening=0.25, closing=0.125):
            for fn in (execute, preview):
                result = fn(self.request)
                self.assertEqual(result["execution"]["elapsed_ms"], 375)
                self.assertIn(result["status"], ("ok", "preview"))
            out = daily.ask(
                AskRequest(instruction="Calculate the mean", inputs=self.request.inputs)
            )
            self.assertEqual(out["execution"]["elapsed_ms"], 375)
            self.assertEqual(out["status"], "ok")

    def test_late_cancel_and_revocation(self):
        path = Path(self.home) / "private.txt"
        path.write_text("hidden-sequence")
        token = grant(path)["file_ref"]
        req = Request(file_ref=token, capabilities=["count"], inputs={})
        for code in ("cancelled", "invalid_reference"):
            cancelled = threading.Event()

            def stop(code=code, cancelled=cancelled):
                cancelled.set()
                if code == "invalid_reference":
                    revoke(token)

            with self.clock(closing=0.5, interrupt=stop):
                out = execute(req, cancelled=cancelled)
            self.assertEqual(out["error"]["code"], code)
            self.assertEqual(out["execution"]["elapsed_ms"], 500)
            self.assertEqual(out["failure_trace"]["charged_steps"], ["count"])
            self.assertNotIn("result", out)
            for private in (token, "hidden-sequence", str(path)):
                self.assertNotIn(private, json.dumps(out))

    def test_elapsed_on_admission_and_source_failure(self):
        with (
            patch.dict(os.environ, MODEL_POOL_WAIT_MS="invalid"),
            patch.object(daily, "selected") as selected,
        ):
            out = execute(self.request)
        selected.assert_not_called()
        self.assertEqual(out["failure_trace"]["phase"], "admission")
        self.assertIs(type(out["execution"]["elapsed_ms"]), int)
        req = Request(file_ref="local:" + "0" * 64, capabilities=["count"], inputs={})
        out = execute(req)
        self.assertEqual(out["failure_trace"]["phase"], "source")
        self.assertGreaterEqual(out["execution"]["elapsed_ms"], 0)

    def test_multiple_sources_share_one_setup_budget(self):
        paths = [Path(self.home) / f"version{i}.txt" for i in range(2)]
        for path in paths:
            path.write_text("example")
        req = Request(capabilities=["compare"], inputs={}, policy={"max_seconds": 1})
        with (
            self.clock(opening=0.625),
            patch.object(daily, "limits", wraps=daily.limits) as limits,
        ):
            out = daily.dispatch(req, path=paths)
        limits.assert_called_once()
        self.assertEqual(out["error"]["code"], "timeout")
        self.assertEqual(out["execution"]["steps_used"], 0)
        self.assertEqual(out["execution"]["elapsed_ms"], 1250)

    def test_revocation_prevents_charging_after_wait(self):
        path = Path(self.home) / "example.txt"
        path.write_text("hidden message")
        token = grant(path)["file_ref"]
        req = Request(capabilities=["count"], file_ref=token, inputs={})
        with (
            patch(
                "model_pool_mcp.service.fcntl.flock",
                side_effect=[BlockingIOError, None, None],
            ),
            patch(
                "model_pool_mcp.service.time.sleep", side_effect=lambda _: revoke(token)
            ),
        ):
            out = execute(req)
        self.assertEqual(out["error"]["code"], "invalid_reference")
        self.assertEqual(out["failure_trace"]["charged_steps"], [])
        self.assertNotIn("result", out)
        self.assertNotIn("hidden", str(out))
