import json
import os
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from model_pool_mcp.compute.account_evidence import AccountEvidence
from model_pool_mcp.compute.contracts import utcnow
from model_pool_mcp.compute.credits import confirm_billing, pilot_reserve_cents
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.recovery import reconcile
from model_pool_mcp.compute.reports import report
from scripts import hpc_dashboard, hpc_usage, modal_t4_pilot, t4_capacity_fixture, t4_pilot_fixture
from scripts.hpc_accounts import Profile


class ModalPilotTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.ledger = Ledger(Path(directory))
        self.alias = "a" * 32

    def billing(self, *, minutes_ago=0, spend_cap=0, usage=0, limit=3000, workspace="test"):
        now = utcnow()
        self.ledger.record_account_evidence(
            AccountEvidence(
                provider_id="modal",
                source="official-workspace-ui",
                access="operator-supervised-ui",
                account_ref=self.alias,
                observations=[
                    {
                        "tool": "usage-and-billing",
                        "status": "observed",
                        "observed_at": now - timedelta(minutes=minutes_ago),
                        "facts": {
                            "plan": "starter",
                            "currency": "USD",
                            "cycle_start": now.date(),
                            "cycle_end_inclusive": now.date(),
                            "displayed_credits_cents": 3000,
                            "usage_cents": usage,
                            "usage_limit_cents": limit,
                            "net_spend_limit_cents": spend_cap,
                        },
                    }
                ],
            ),
            modal_workspace=workspace,
        )

    def sdk(self):
        @asynccontextmanager
        async def open_app(*, detach):
            self.assertFalse(detach)
            yield SimpleNamespace(app_id="ap-test")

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
        process = SimpleNamespace(
            stdout=SimpleNamespace(
                read=SimpleNamespace(aio=AsyncMock(return_value=json.dumps(report)))
            ),
            wait=SimpleNamespace(aio=AsyncMock(return_value=0)),
        )
        sandbox = SimpleNamespace(
            object_id="sb-test-only",
            exec=SimpleNamespace(aio=AsyncMock(return_value=process)),
            terminate=SimpleNamespace(aio=AsyncMock(return_value=0)),
            poll=SimpleNamespace(aio=AsyncMock(return_value=0)),
        )
        modal = SimpleNamespace(
            App=Mock(return_value=SimpleNamespace(run=SimpleNamespace(aio=open_app))),
            Image=SimpleNamespace(from_registry=Mock(return_value="fixed-image")),
            Sandbox=SimpleNamespace(
                create=SimpleNamespace(aio=AsyncMock(return_value=sandbox)),
                from_id=Mock(return_value=sandbox),
            ),
        )
        return modal, sandbox

    async def test_only_exact_sandbox_is_terminated_and_verified(self):
        self.billing()
        modal, sandbox = self.sdk()
        receipt = await modal_t4_pilot.run(modal, self.ledger, self.alias)
        self.assertEqual(receipt.release_status, "confirmed")
        self.assertEqual(receipt.outcome, "completed")
        self.assertEqual(receipt.notebook_measurement.computation_wall_ms, 500)
        self.assertEqual(
            receipt.notebook_measurement.confirmation_source, "modal-sandbox"
        )
        self.assertIsNone(receipt.active_device_seconds)
        expected = modal.Sandbox.create.aio.call_args.kwargs
        self.assertEqual(expected["gpu"], "T4")
        self.assertTrue(expected["block_network"])
        self.assertNotIn("volumes", expected)
        self.assertNotIn("sb-test-only", receipt.model_dump_json())
        sandbox.terminate.aio.assert_awaited_once_with(wait=True)
        modal.Sandbox.from_id.assert_called_once_with(sandbox.object_id)

    async def test_capacity_measurement_is_reconciled_with_the_reference_and_release(
        self,
    ):
        self.billing()
        modal, sandbox = self.sdk()
        working = t4_capacity_fixture.WORKING_BYTES
        measurement = {
            "fixture": t4_capacity_fixture.FIXTURE,
            "backend": "cuda",
            "hardware": "Tesla T4",
            "pytorch": "2.14.1+cu130",
            "numpy": "2.5.0",
            "cuda": "13.0",
            "batch": 54,
            "size": 4096,
            "repetitions": 8,
            "seed": 18,
            "precision": "fp32",
            "input_sha256": "a" * 64,
            "sample_sha256": "b" * 64,
            "validated_cells": 918,
            "max_absolute_error": 0.0,
            "working_bytes": working,
            "free_before_bytes": 14 * 2**30,
            "total_device_bytes": 15 * 2**30,
            "peak_tensor_bytes": working,
            "peak_reserved_bytes": working + 2**20,
            "init_ms": 1000,
            "staging_ms": 5000,
            "generation_ms": 3000,
            "transfer_ms": 1700,
            "compute_ms": [1000] * 8,
            "device_ms": [980] * 8,
            "verification_ms": 30,
            "pipeline_ms": 14100,
        }
        sandbox.exec.aio.return_value.stdout.read.aio.return_value = json.dumps(
            measurement
        )
        with (
            patch.object(
                t4_capacity_fixture, "reference", return_value=("a" * 64, "b" * 64)
            ),
            patch.object(
                modal_t4_pilot, "workspace_name", AsyncMock(return_value="test")
            ),
        ):
            receipt = await modal_t4_pilot.run_capacity(
                modal, self.ledger, self.alias, workspace="test"
            )
        self.assertEqual(receipt.outcome, "completed")
        self.assertEqual(receipt.release_status, "confirmed")
        self.assertEqual(receipt.tensor_capacity_measurement.validated_cells, 918)
        saved, _ = self.ledger.attempt(receipt.attempt_id)
        self.assertEqual(saved.tensor_capacity_measurement.sample_sha256, "b" * 64)

    async def test_stale_or_positive_net_spend_limit_keeps_app_uncreated(self):
        modal, _ = self.sdk()
        for data in ({"minutes_ago": 17}, {"spend_cap": 1}):
            self.billing(**data)
            with self.assertRaises(ValueError):
                await modal_t4_pilot.run(modal, self.ledger, self.alias)
        modal.App.assert_not_called()

    async def test_scoped_dispatch_requires_billing_from_the_same_workspace(self):
        modal, _ = self.sdk()
        for workspace in (None, "other-workspace"):
            self.billing(workspace=workspace)
            with self.assertRaisesRegex(ValueError, "selected Modal workspace"):
                await modal_t4_pilot.run(modal, self.ledger, self.alias, workspace="test")
        modal.App.assert_not_called()
        self.billing()
        with patch.object(modal_t4_pilot, "workspace_name", AsyncMock(return_value="test")):
            receipt = await modal_t4_pilot.run(
                modal, self.ledger, self.alias, workspace="test"
            )
        self.assertEqual(receipt.release_status, "confirmed")

    def test_usage_lists_an_unobserved_account_and_hides_stale_credit(self):
        second = "b" * 32
        profile = Profile(
            provider="modal",
            project_or_workspace="second",
            credentials_file=Path("/unused/token-fixture"),
        )
        self.billing(minutes_ago=16)
        with (
            patch.dict(os.environ, {"HPC_MODAL_ACCOUNT": self.alias, "HPC_MODAL_WORKSPACE": "test"}),
            patch.object(hpc_usage, "profiles", return_value={second: profile}),
        ):
            stale, missing = hpc_usage.usage(self.ledger, "modal", 7).accounts
            self.assertEqual((stale.account, stale.status), (self.alias, "stale"))
            self.assertIsNone(stale.estimated_remaining_credit_usd)
            self.assertEqual((missing.account, missing.status), (second, "unavailable"))
            self.assertIsNone(missing.observed_at)
            self.assertIn("Expirada", hpc_dashboard.render(self.ledger, {}))
            self.billing()
            fresh, _ = hpc_usage.usage(self.ledger, "modal", 7).accounts
            self.assertEqual((fresh.status, fresh.remaining_credit_cents), ("observed", 2700))

    async def test_wrong_termination_identity_remains_unresolved(self):
        self.billing()
        modal, _ = self.sdk()
        modal.Sandbox.from_id.return_value = SimpleNamespace(object_id="sb-unrelated")
        receipt = await modal_t4_pilot.run(modal, self.ledger, self.alias)
        self.assertEqual(receipt.release_status, "unknown")
        self.assertTrue(self.ledger.has_unresolved_provider_pilot())
        with self.assertRaises(RuntimeError):
            await modal_t4_pilot.run(modal, self.ledger, self.alias)
        modal.Sandbox.create.aio.assert_awaited_once()

    async def test_reservation_survives_release_and_consumes_headroom(self):
        amount = pilot_reserve_cents()
        self.billing(usage=2700 - amount)
        modal, _ = self.sdk()
        receipt = await modal_t4_pilot.run(modal, self.ledger, self.alias)
        self.assertEqual(receipt.credit.reserved_cents, amount)
        self.assertEqual(receipt.credit.status, "pending")
        with self.assertRaisesRegex(ValueError, "Insufficient"):
            await modal_t4_pilot.run(modal, self.ledger, self.alias)
        (billing,) = report(self.ledger, {"provider": "modal"})["billing"]
        self.assertEqual(billing["pending_reserved_cents"], amount)
        self.assertIsNone(billing["confirmed_usage_cents"])
        billed = confirm_billing(self.ledger, receipt, 2, utcnow())
        self.assertEqual(billed.credit.confirmed_usage_cents, 2)
        # A previous aggregate observation may still omit the now-confirmed cost.
        with self.assertRaisesRegex(ValueError, "Insufficient"):
            await modal_t4_pilot.run(modal, self.ledger, self.alias)
        self.billing(usage=2700 - amount)
        self.assertEqual(
            (await modal_t4_pilot.run(modal, self.ledger, self.alias)).outcome,
            "completed",
        )
        (billing,) = report(self.ledger, {"provider": "modal"})["billing"]
        self.assertEqual(billing["pending_reserved_cents"], amount)
        self.assertEqual(billing["confirmed_usage_cents"], 2)

    async def test_above_spending_cap_is_refused_before_app(self):
        self.billing(limit=3001)
        modal, _ = self.sdk()
        with self.assertRaises(ValueError):
            await modal_t4_pilot.run(modal, self.ledger, self.alias)
        modal.App.assert_not_called()

    async def test_restarts_with_exact_modal_identity(self):
        self.billing()
        modal, sandbox = self.sdk()
        sandbox.poll.aio.return_value = None
        receipt = await modal_t4_pilot.run(modal, self.ledger, self.alias)
        self.assertEqual(receipt.release_status, "unknown")
        self.assertEqual(receipt.outcome, "completed")
        sandbox.poll.aio.return_value = 0
        count = sandbox.terminate.aio.await_count
        ledger = Ledger(self.ledger.directory.parent)
        checked = await reconcile(ledger, receipt.attempt_id, modal)
        self.assertEqual(checked["receipt"]["release_status"], "confirmed")
        self.assertEqual(checked["receipt"]["outcome"], "completed")
        self.assertEqual(sandbox.terminate.aio.await_count, count)
        self.assertEqual(checked["receipt"]["credit"]["status"], "pending")

    async def test_modal_empty_list_keeps_account_blocked_until_late_assignment(self):
        self.billing()
        modal, sandbox = self.sdk()
        delayed = []

        async def list_sandboxes(*, app_id, tags):
            self.assertEqual(app_id, "ap-test")
            self.assertEqual(set(tags), {"model-pool-pilot"})
            for item in delayed:
                yield item

        modal.Sandbox.list = SimpleNamespace(aio=list_sandboxes)
        modal.Sandbox.create.aio.side_effect = TimeoutError
        receipt = await modal_t4_pilot.run(modal, self.ledger, self.alias)
        self.assertTrue(receipt.allocation_unknown)
        ledger = Ledger(self.ledger.directory.parent)
        self.assertTrue(ledger.has_unresolved_provider_pilot())
        delayed.append(sandbox)
        checked = await reconcile(ledger, receipt.attempt_id, modal, release=True)
        self.assertEqual(checked["receipt"]["release_status"], "confirmed")
        self.assertEqual(checked["receipt"]["outcome"], "timeout")
        self.assertFalse(ledger.has_unresolved_provider_pilot())
