"""Kaggle v1.1 fixture and queue lifecycle, entirely offline."""

from datetime import timedelta
from importlib.util import find_spec
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase, TestCase, skipUnless
from unittest.mock import patch
from uuid import uuid4

from model_pool_mcp.compute import lifecycle
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.reports import inventory, report
from model_pool_mcp.compute.kaggle_discovery import describe_tools
from model_pool_mcp.compute.provider_profiles import profile_for
from model_pool_mcp.compute.routing import Account, Observation, decide
from mcp.types import InitializeResult, ListToolsResult, ServerCapabilities, Tool
from test_compute import FIXED, MockProvider, fixture


class QueueProvider(MockProvider):
    def __init__(self, mode):
        super().__init__()
        self.mode = mode
        self.ticket = None
        self.now = 0

    def advance(self, seconds):
        self.now += seconds

    def allocate(self, resource, attempt, _):
        self.calls.append("allocate")
        self.ticket = lifecycle.Ticket(
            attempt_id=attempt,
            request_ref=uuid4().hex,
            target=resource,
            created_for_attempt=True,
        )
        return self.ticket

    def poll_pending(self, ticket, _):
        self.calls.append("poll")
        if self.mode == "assigned" or (self.mode == "late" and self.now >= 120):
            lease = lifecycle.Lease(
                attempt_id=ticket.attempt_id,
                assignment_id=uuid4().hex,
                target=ticket.target,
                device_refs=(uuid4().hex,),
                created_for_attempt=True,
            )
            return lifecycle.QueueStatus(
                request_ref=ticket.request_ref, state="allocated", lease=lease
            )
        if self.mode == "mismatch":
            return lifecycle.QueueStatus(request_ref=uuid4().hex, state="queued")
        if self.mode == "refused":
            return lifecycle.QueueStatus(
                request_ref=ticket.request_ref,
                state="refused",
                no_runtime_confirmed=True,
            )
        return lifecycle.QueueStatus(
            request_ref=ticket.request_ref,
            state="cancel_requested" if "cancel" in self.calls else "queued",
        )

    def cancel_pending(self, ticket, _):
        self.calls.append("cancel")
        if self.mode == "cancel":
            return lifecycle.QueueStatus(
                request_ref=ticket.request_ref,
                state="cancelled",
                no_runtime_confirmed=True,
            )
        return lifecycle.QueueStatus(
            request_ref=ticket.request_ref, state="cancel_requested"
        )


class QueueTest(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.ledger = Ledger(Path(directory.name))
        self.workload, cpu, self.gpu, policy = fixture()
        self.decision = decide(self.workload, (cpu, self.gpu), policy)

    def simulate(self, backend):
        with (
            patch.object(lifecycle, "monotonic", lambda: backend.now),
            patch.object(lifecycle, "sleep", backend.advance),
        ):
            return lifecycle.exercise(
                self.ledger,
                self.decision,
                self.workload,
                backend,
                lambda _: None,
                timeout=20,
                queue_timeout=120,
                overall_timeout=150,
            )

    def test_assignment_executes_and_is_measured_separately(self):
        backend = QueueProvider("assigned")
        row = self.simulate(backend)
        self.assertEqual(row.outcome, "completed")
        self.assertEqual(backend.calls, ["allocate", "poll", "execute", "release"])
        self.assertEqual(
            [event.state for event in row.queue_transitions], ["queued", "allocated"]
        )
        self.assertEqual(row.release_status, "confirmed")
        summary = report(self.ledger, {})["summary"]["synthetic"]
        self.assertEqual(
            (
                summary["allocation_requests"],
                summary["started"],
                summary["queue_assigned_samples"],
            ),
            (1, 1, 1),
        )

    def test_cancellation_resolves_queue_without_counting_accelerator_time(self):
        backend = QueueProvider("cancel")
        row = self.simulate(backend)
        self.assertEqual(row.outcome, "timeout")
        self.assertEqual(row.queue.state, "cancelled")
        self.assertEqual(row.queue.wait_elapsed_seconds, 120)
        self.assertIsNone(row.target)
        self.assertEqual(backend.calls.count("allocate"), 1)
        self.assertEqual(backend.calls.count("cancel"), 1)
        self.assertNotIn("execute", backend.calls)
        data = report(self.ledger, {})
        self.assertEqual(data["summary"]["synthetic"]["started"], 0)
        self.assertEqual(data["summary"]["synthetic"]["queue_censored_samples"], 1)
        self.assertEqual(data["resource_usage"], [])

    def test_late_assignment_released_without_execution(self):
        backend = QueueProvider("late")
        row = self.simulate(backend)
        self.assertEqual(row.outcome, "timeout")
        self.assertEqual(row.queue.state, "allocated")
        self.assertEqual(row.release_status, "confirmed")
        self.assertNotIn("execute", backend.calls)
        self.assertEqual(report(self.ledger, {})["summary"]["synthetic"]["started"], 0)

    def test_pending_blocks_until_exact_terminal_evidence_after_restart(self):
        backend = QueueProvider("unresolved")
        row = self.simulate(backend)
        self.assertTrue(row.allocation_unknown)
        self.assertEqual(row.queue.state, "cancel_requested")
        restarted = Ledger(self.ledger.directory.parent)
        with self.assertRaises(RuntimeError):
            lifecycle.exercise(
                restarted, self.decision, self.workload, backend, lambda _: None
            )
        self.assertEqual(lifecycle.reconcile(restarted, self.gpu.target, backend), [])
        backend.mode = "assigned"
        (resolved,) = lifecycle.reconcile(restarted, self.gpu.target, backend)
        self.assertEqual(resolved.release_status, "confirmed")
        self.assertEqual(resolved.outcome, "timeout")
        self.assertEqual(lifecycle.reconcile(restarted, self.gpu.target, backend), [])
        self.assertEqual(backend.calls.count("allocate"), 1)
        self.assertEqual(backend.calls.count("release"), 1)

    def test_mismatch_and_queue_refusal(self):
        backend = QueueProvider("refused")
        refused = self.simulate(backend)
        self.assertEqual(refused.outcome, "refused")
        self.assertFalse(refused.allocation_unknown)
        self.assertNotIn("cancel", backend.calls)
        backend = QueueProvider("mismatch")
        self.assertTrue(self.simulate(backend).allocation_unknown)
        self.assertNotIn("cancel", backend.calls)
        self.assertNotIn("release", backend.calls)

    @skipUnless(find_spec("jsonschema"), "JSON Schema development validation")
    def test_kaggle_observation_scopes_and_historical_entitlement(self):
        from jsonschema import Draft202012Validator, FormatChecker

        path = Path(__file__).resolve().parents[1] / "docs" / "compute-contracts"
        provider_schema = json.loads((path / "provider.schema.json").read_text())
        observation_schema = json.loads((path / "observation.schema.json").read_text())
        profile = profile_for("kaggle")
        Draft202012Validator(provider_schema, format_checker=FormatChecker()).validate(
            profile
        )
        account = Account(
            account_ref="c" * 32,
            provider_id="kaggle",
            plan_id="free",
            approved_resources={"tpu-v5e-8"},
            permitted_capabilities={"forecast"},
            interactive_approved=True,
        )
        quota = {
            key: None for key in observation_schema["properties"]["quota"]["required"]
        }
        raw = {
            "schema_version": "1.1.0",
            "provider_id": "kaggle",
            "plan_id": "free",
            "resource_id": "tpu-v5e-8",
            "observed_at": FIXED.isoformat(),
            "valid_until": (FIXED + timedelta(minutes=5)).isoformat(),
            "source": "local_ledger",
            "eligibility": "eligible",
            "availability": "queued",
            "assignment_id": None,
            "actual_hardware": None,
            "actual_device_count": None,
            "device_memory_total_bytes": None,
            "device_memory_free_bytes": None,
            "host_memory_free_bytes": None,
            "quota": {
                **quota,
                "scope_id": "tpu-weekly",
                "remaining_seconds": 72000,
                "used_seconds": 0,
                "limit_seconds": 72000,
            },
            "execution": None,
            "benchmark": None,
            "queue": {
                "state": "queued",
                "request_ref": None,
                "entered_at": FIXED.isoformat(),
                "wait_elapsed_seconds": 0,
                "estimated_remaining_wait_seconds": None,
                "estimated_wait_source": "unknown",
                "estimate_sample_count": None,
                "max_wait_seconds": 120,
                "deadline_at": (FIXED + timedelta(seconds=120)).isoformat(),
            },
        }
        Draft202012Validator(
            observation_schema, format_checker=FormatChecker()
        ).validate(raw)
        projected = Observation.from_fixture(profile, account, raw)
        self.assertEqual(projected.quota_scope_id, "tpu-weekly")
        self.assertEqual(projected.queue.state, "queued")
        workload, cpu, gpu, policy = fixture()
        tpu = gpu.model_copy(
            update={
                "account": account,
                "target": projected.target,
                "observation": projected,
            }
        )
        policy = policy.model_copy(update={"experimental_account": account.account_ref})
        decision = decide(workload, (cpu, tpu), policy)
        self.assertIn("availability-queued", decision.alternatives[1].reasons)
        self.assertIn("outstanding-provider-queue", decision.alternatives[1].reasons)
        self.assertEqual(
            decision.alternatives[1].fixture_quota_remaining_seconds, 72000
        )
        self.assertIsNone(
            decision.alternatives[1].queue.estimated_remaining_wait_seconds
        )
        kaggle = {
            row["target"]["resource_id"]: row
            for row in inventory()
            if row["target"]["provider_id"] == "kaggle"
        }
        self.assertTrue(kaggle["nvidia-t4-x2"]["historical_allocation_verified"])
        self.assertFalse(kaggle["tpu-v5e-8"]["historical_allocation_verified"])
        self.assertIsNone(kaggle["tpu-v5e-8"]["official_remaining_hours"])
        with self.assertRaises(ValueError):
            Observation.from_fixture(
                profile,
                account,
                {**raw, "quota": {**raw["quota"], "scope_id": "gpu-weekly"}},
            )


class DiscoveryTest(IsolatedAsyncioTestCase):
    async def test_catalogue_uses_only_initialize_and_list(self):
        class FakeSession:
            async def initialize(self):
                return InitializeResult(
                    protocolVersion="2025-11-25",
                    capabilities=ServerCapabilities(),
                    serverInfo={"name": "Kaggle", "version": "fixture"},
                )

            async def list_tools(self, cursor=None):
                if cursor is None:
                    return ListToolsResult(tools=[], nextCursor="next")
                return ListToolsResult(
                    tools=[
                        Tool(
                            name="cancel_notebook_session",
                            inputSchema={
                                "type": "object",
                                "properties": {
                                    "request": {
                                        "type": "object",
                                        "properties": {
                                            "kernelSessionId": {"type": "string"}
                                        },
                                    },
                                },
                            },
                        ),
                    ]
                )

        result = await describe_tools(FakeSession())
        self.assertEqual(result["access"], "public-tool-catalogue")
        self.assertEqual(
            result["tools"]["cancel_notebook_session"]["request"]["properties"],
            ["kernelSessionId"],
        )
