import asyncio
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch

from mcp import types

from model_pool_mcp.compute import provider_mcp
from model_pool_mcp.compute.colab_headless import T4_KEY, lifecycle_tools
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.recovery import inspect, reconcile
from scripts import colab_t4_pilot, t4_pilot_fixture


class FixtureSession:
    def __init__(self, *, cancelled=False, lost_create=False, confirmed=True):
        self.cancelled = cancelled
        self.lost_create = lost_create
        self.confirmed = confirmed
        self.runtime = None
        self.calls = []

    async def call_tool(self, name, args):
        self.calls.append((name, args))
        if name == "get_runtime":
            if self.runtime is None:
                return types.CallToolResult(
                    content=[
                        types.TextContent(
                            type="text",
                            text="Requested entity was not found.",
                        )
                    ],
                    isError=True,
                )
            result = self.runtime
        elif name == "create_runtime":
            self.runtime = {
                "name": "runtimes/" + args["runtimeId"],
                "runtimeSpec": T4_KEY,
                "connectionInfo": {"token": "private-runtime-token"},
            }
            if self.lost_create:
                raise TimeoutError
            result = self.runtime
        elif name == "create_session":
            result = {"name": args["parent"] + "/sessions/" + args["sessionId"]}
        elif name == "execute_code":
            if self.cancelled:
                raise asyncio.CancelledError
            report = {
                "fixture": t4_pilot_fixture.IMPLEMENTATION,
                "profile": "colab-t4",
                "data": "synthetic",
                "pytorch": "2.14.1+cu130",
                "precision": "fp32",
                "train_samples": 2048,
                "test_samples": 512,
                "results": [
                    {
                        "device": "cuda:0",
                        "hardware": "Tesla T4",
                        "held_out_accuracy": 0.984375,
                        "setup_wall_seconds": 4.0,
                        "computation_wall_seconds": 0.5,
                        "pipeline_wall_seconds": 4.6,
                        "gpu_stream_elapsed_seconds": 0.49,
                        "peak_pytorch_tensor_bytes": 17500000,
                        "free_before_bytes": 15500000000,
                        "total_device_bytes": 15600000000,
                    }
                ],
            }
            result = {"executionId": args["executionId"], "stdout": json.dumps(report)}
        elif name == "delete_runtime":
            if args["name"] != self.runtime["name"]:
                raise AssertionError("Wrong deletion target")
            if self.confirmed:
                self.runtime = None
            result = {}
        else:
            raise AssertionError("Unexpected provider tool")
        return types.CallToolResult(content=[], structuredContent=result)


class PilotTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.ledger = Ledger(Path(temp))
        self.enterContext(
            patch.object(
                provider_mcp,
                "describe_tools",
                return_value={
                    "tools": dict.fromkeys(lifecycle_tools()),
                },
            )
        )
        self.enterContext(
            patch.object(
                provider_mcp,
                "account_evidence",
                return_value=[
                    {"tool": "get_subscription", "status": "observed", "facts": "free"},
                    {
                        "tool": "list_runtime_specs",
                        "status": "observed",
                        "facts": {"eligible_t4": [T4_KEY]},
                    },
                ],
            )
        )

    async def test_success_records_compute_and_separate_release(self):
        provider = FixtureSession()
        receipt = await colab_t4_pilot.run(provider, self.ledger, "a" * 32)
        self.assertEqual(receipt.outcome, "completed")
        self.assertEqual(receipt.release_status, "confirmed")
        self.assertEqual(receipt.notebook_measurement.computation_wall_ms, 500)
        self.assertIsNone(receipt.active_device_seconds)
        self.assertNotIn("private-runtime-token", receipt.model_dump_json())
        self.assertEqual(
            [tool for tool, _ in provider.calls],
            [
                "get_runtime",
                "create_runtime",
                "create_session",
                "execute_code",
                "delete_runtime",
                "get_runtime",
            ],
        )

    async def test_lost_create_ack_releases_exact_late_assignment_without_execution(
        self,
    ):
        provider = FixtureSession(lost_create=True)
        receipt = await colab_t4_pilot.run(provider, self.ledger, "a" * 32)
        self.assertEqual(receipt.outcome, "timeout")
        self.assertEqual(receipt.release_status, "confirmed")
        self.assertNotIn("execute_code", [tool for tool, _ in provider.calls])

    async def test_unconfirmed_delete_preserves_computation_and_blocks_another_allocation(
        self,
    ):
        provider = FixtureSession(confirmed=False)
        receipt = await colab_t4_pilot.run(provider, self.ledger, "a" * 32)
        self.assertEqual(receipt.release_status, "unknown")
        self.assertEqual(receipt.notebook_measurement.computation_wall_ms, 500)
        self.assertIsNone(
            receipt.notebook_measurement.observed_assignment_to_release_ms
        )
        self.assertTrue(self.ledger.has_unresolved_provider_pilot())
        with self.assertRaises(RuntimeError):
            await colab_t4_pilot.run(provider, self.ledger, "a" * 32)
        self.assertEqual(
            [tool for tool, _ in provider.calls].count("create_runtime"), 1
        )

    async def test_restart_recovers_late_assignment_then_releases_once(self):
        class LateSession(FixtureSession):
            async def call_tool(self, name, args):
                if name == "create_runtime":
                    self.calls.append((name, args))
                    self.late = {
                        "name": "runtimes/" + args["runtimeId"],
                        "runtimeSpec": T4_KEY,
                    }
                    raise TimeoutError
                return await super().call_tool(name, args)

        provider = LateSession()
        receipt = await colab_t4_pilot.run(provider, self.ledger, "a" * 32)
        ledger = Ledger(self.ledger.directory.parent)
        self.assertTrue(receipt.allocation_unknown)
        self.assertNotIn(
            provider.late["name"], json.dumps(inspect(ledger, receipt.attempt_id))
        )
        with self.assertRaises(RuntimeError):
            await colab_t4_pilot.run(FixtureSession(), ledger, "a" * 32)
        empty = await reconcile(ledger, receipt.attempt_id, provider, release=True)
        self.assertEqual(empty["resource_status"], "allocation-uncertain")
        self.assertTrue(ledger.has_unresolved_provider_pilot())
        provider.runtime = {
            **provider.late,
            "runtimeSpec": {**T4_KEY, "shape": "SHAPE_HIGHMEM"},
        }
        with self.assertRaises(ValueError):
            await reconcile(ledger, receipt.attempt_id, provider, release=True)
        self.assertFalse(any(name == "delete_runtime" for name, _ in provider.calls))
        provider.runtime = provider.late
        observed = await reconcile(ledger, receipt.attempt_id, provider)
        self.assertEqual(observed["resource_status"], "present")
        self.assertEqual(
            observed["receipt"]["ended_at"], receipt.model_dump(mode="json")["ended_at"]
        )
        self.assertFalse(any(name == "delete_runtime" for name, _ in provider.calls))
        for _ in range(2):
            released = await reconcile(
                ledger, receipt.attempt_id, provider, release=True
            )
            self.assertEqual(released["receipt"]["release_status"], "confirmed")
            self.assertEqual(released["receipt"]["outcome"], "timeout")
        self.assertEqual(
            [name for name, _ in provider.calls].count("delete_runtime"), 1
        )
        self.assertFalse(ledger.has_unresolved_provider_pilot())

    async def test_result_checkpoint_survives_interrupted_cleanup(self):
        provider = FixtureSession()
        with patch.object(
            colab_t4_pilot, "_release", side_effect=asyncio.CancelledError
        ):
            with self.assertRaises(asyncio.CancelledError):
                await colab_t4_pilot.run(provider, self.ledger, "a" * 32)
        from model_pool_mcp.compute.reports import report

        (row,) = report(self.ledger, {})["receipts"]
        self.assertEqual(row["outcome"], "completed")
        self.assertEqual(row["release_status"], "pending")
        recovered = await reconcile(
            self.ledger, row["attempt_id"], provider, release=True
        )
        self.assertEqual(recovered["receipt"]["outcome"], "completed")
        self.assertEqual(
            recovered["receipt"]["notebook_measurement"]["computation_wall_ms"], 500
        )

    async def test_absence_from_another_credential_cannot_confirm_release(self):
        provider = FixtureSession(confirmed=False)
        receipt = await colab_t4_pilot.run(
            provider,
            self.ledger,
            "a" * 32,
            credential_scope="original-credential",
        )
        provider.runtime = None
        unknown = await reconcile(
            self.ledger,
            receipt.attempt_id,
            provider,
            credential_scope="other-credential",
        )
        self.assertEqual(unknown["resource_status"], "release-uncertain")
        self.assertTrue(self.ledger.has_unresolved_provider_pilot())
        confirmed = await reconcile(
            self.ledger,
            receipt.attempt_id,
            provider,
            credential_scope="original-credential",
        )
        self.assertEqual(confirmed["resource_status"], "confirmed")
        self.assertFalse(self.ledger.has_unresolved_provider_pilot())

    async def test_checkpoint_write_failure_still_releases(self):
        provider = FixtureSession()
        save = self.ledger.save

        def fail_once(receipt, **kwargs):
            if receipt.outcome == "completed" and receipt.release_status == "pending":
                raise OSError("storage failure")
            return save(receipt, **kwargs)

        with patch.object(self.ledger, "save", side_effect=fail_once):
            receipt = await colab_t4_pilot.run(provider, self.ledger, "a" * 32)
        self.assertEqual(receipt.release_status, "confirmed")
        self.assertEqual(receipt.outcome, "completed")
        self.assertIsNone(provider.runtime)

    async def test_cancelled_execution_releases_its_runtime(self):
        provider = FixtureSession(cancelled=True)
        with self.assertRaises(asyncio.CancelledError):
            await colab_t4_pilot.run(provider, self.ledger, "a" * 32)
        self.assertIsNone(provider.runtime)
        self.assertFalse(self.ledger.has_unresolved_provider_pilot())
