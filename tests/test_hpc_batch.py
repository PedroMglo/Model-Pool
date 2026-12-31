import json
import os
import sys
from contextlib import asynccontextmanager
from datetime import timedelta
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

from mcp import types

from model_pool_mcp.compute.account_evidence import AccountEvidence
from model_pool_mcp.compute.contracts import utcnow
from scripts import hpc_dashboard, hpc_mcp, modal_t4_pilot
from scripts.hpc_batch import Dispatch, Journal, worker_lock
from scripts.t4_vector_workload import VectorBatch
from test_colab_t4_pilot import CatalogueSession
import test_modal_t4_pilot as modal_fixtures

VECTORS = VectorBatch(vectors=((1.0, 0.0), (0.0, 1.0)))
VECTOR_RESULT = {
    "hardware": "Tesla T4",
    "computation_ms": 0.1,
    "pipeline_ms": 10,
    "similarities": [[1.0, 0.0], [0.0, 1.0]],
}


class ExhaustedColab(CatalogueSession):
    async def call_tool(self, name, args):
        allocated_once = any(call == "create_runtime" for call, _ in self.calls)
        if name == "create_runtime" and allocated_once:
            self.calls.append((name, args))
            return types.CallToolResult(
                content=[types.TextContent(type="text", text="RESOURCE_EXHAUSTED")],
                isError=True,
            )
        return await super().call_tool(name, args)

    def report(self):
        return VECTOR_RESULT


class BatchTests(IsolatedAsyncioTestCase):
    def set_environment(self):
        state = self.enterContext(TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "HPC_HOME": state,
                    "HPC_ENABLE_CLOUD": "1",
                    "HPC_COLAB_ACCOUNT": "a" * 32,
                    "HPC_COLAB_BILLING_DISABLED_PROJECT": "test-colab-project",
                    "HPC_COLAB_ACCESS_TOKEN": "fixture-oauth-token",
                    "HPC_COLAB_CREDENTIALS": "",
                    "HPC_MODAL_ACCOUNT": "b" * 32,
                    "HPC_MODAL_WORKSPACE": "test-workspace",
                },
            )
        )

    def set_clouds(self, colab, *, modal_usage=0):
        self.set_environment()
        self.enterContext(patch.object(hpc_mcp.hpc_accounts, "check_colab_approval"))

        @asynccontextmanager
        async def open_session(*args, **kwargs):
            yield colab

        tests = modal_fixtures.ModalPilotTest()
        tests.ledger = hpc_mcp._ledger()
        tests.alias = "b" * 32
        tests.billing(usage=modal_usage, workspace="test-workspace")
        modal, sandbox = tests.sdk()
        sandbox.exec.aio.return_value.stdout.read.aio.return_value = json.dumps(
            VECTOR_RESULT
        )
        self.enterContext(patch.object(hpc_mcp.provider_mcp, "_session", open_session))
        self.enterContext(patch.object(hpc_mcp, "find_spec", return_value=True))
        self.enterContext(
            patch.object(
                modal_t4_pilot, "workspace_name", return_value="test-workspace"
            )
        )
        self.enterContext(patch.dict(sys.modules, {"modal": modal}))
        return sandbox

    async def test_quota_failure_preserves_completed_video_block_and_moves_remaining_block(
        self,
    ):
        sandbox = self.set_clouds(ExhaustedColab())
        batch_id = uuid4()
        hpc_mcp.hpc_batch_submit(
            batch_id, (VECTORS, VECTORS), ("google-colab", "modal")
        )
        first = await hpc_mcp.hpc_batch_step(batch_id)
        self.assertEqual(first.completed_parts, 1)
        finished = await hpc_mcp.hpc_batch_step(batch_id, auto_failover=True)
        self.assertEqual(finished.state, "completed")
        self.assertEqual(finished.parts[0], first.parts[0])
        self.assertEqual(finished.parts[1].attempts[0].reason, "resource-exhausted")
        self.assertEqual(finished.parts[1].attempts[-1].provider, "modal")
        sandbox.terminate.aio.assert_awaited_once()
        self.assertEqual(await hpc_mcp.hpc_batch_step(batch_id, "modal"), finished)
        self.assertIn(batch_id, hpc_mcp.hpc_batches().batch_ids)
        usage = hpc_mcp.hpc_usage_report("modal")
        self.assertEqual(usage.measured_computation_jobs, 1)
        self.assertGreater(usage.confirmed_lease_hours, 0)
        self.assertGreater(usage.accounts[0].remaining_credit_cents, 0)

    async def test_another_provider_can_complete_work_and_keep_the_old_gpu_visible(
        self,
    ):
        sandbox = self.set_clouds(ExhaustedColab(confirmed=False))
        batch_id = uuid4()
        hpc_mcp.hpc_batch_submit(batch_id, (VECTORS,), ("google-colab", "modal"))
        orphan = await hpc_mcp.hpc_batch_step(batch_id, auto_failover=True)
        self.assertEqual(orphan.state, "reconciliation-required")
        sandbox.exec.aio.assert_not_called()
        blocked = await hpc_mcp.hpc_batch_step(batch_id, "google-colab", retry=True)
        self.assertEqual(blocked, orphan)
        finished = await hpc_mcp.hpc_batch_step(batch_id, "modal", retry=True)
        self.assertEqual(finished.state, "completed-with-recovery-pending")
        self.assertEqual(finished.completed_parts, 1)
        self.assertEqual(finished.reconciliation_jobs, orphan.reconciliation_jobs)
        self.assertEqual(
            hpc_mcp.hpc_usage_report("google-colab").unconfirmed_release_jobs,
            orphan.reconciliation_jobs,
        )
        self.assertIn(
            "Libertações por confirmar · Google Colab: 1",
            hpc_dashboard.render(hpc_mcp._ledger(), {}),
        )

    async def test_exhausted_starter_credit_refuses_before_creating_a_gpu(self):
        sandbox = self.set_clouds(ExhaustedColab(), modal_usage=2699)
        batch_id = uuid4()
        hpc_mcp.hpc_batch_submit(batch_id, (VECTORS,), ("modal", "google-colab"))
        finished = await hpc_mcp.hpc_batch_step(batch_id, "modal", auto_failover=True)
        self.assertEqual(finished.parts[0].attempts[0].reason, "credits-exhausted")
        self.assertEqual(
            hpc_mcp.hpc_usage_report("modal").accounts[0].remaining_credit_cents, 1
        )
        self.assertEqual(finished.state, "completed")
        self.assertEqual(finished.parts[0].attempts[-1].provider, "google-colab")
        sandbox.exec.aio.assert_not_called()

    async def test_auto_failover_cannot_use_an_unapproved_provider(self):
        sandbox = self.set_clouds(ExhaustedColab())
        batch_id = uuid4()
        hpc_mcp.hpc_batch_submit(batch_id, (VECTORS, VECTORS))
        await hpc_mcp.hpc_batch_step(batch_id)
        refused = await hpc_mcp.hpc_batch_step(batch_id, auto_failover=True)
        self.assertEqual(refused.state, "retryable")
        self.assertEqual(refused.parts[1].attempts[-1].reason, "resource-exhausted")
        sandbox.exec.aio.assert_not_called()

    async def test_released_timeout_can_resume_on_an_authorized_provider(self):
        class TimedOutColab(ExhaustedColab):
            async def call_tool(self, name, args):
                if name == "execute_code":
                    raise TimeoutError
                return await super().call_tool(name, args)

        self.set_clouds(TimedOutColab())
        batch_id = uuid4()
        hpc_mcp.hpc_batch_submit(batch_id, (VECTORS,), ("google-colab", "modal"))
        status = await hpc_mcp.hpc_batch_step(batch_id, auto_failover=True)
        first, second = status.parts[0].attempts
        self.assertEqual(
            (first.reason, first.release_status), ("tool-timeout", "confirmed")
        )
        self.assertEqual((second.provider, second.state), ("modal", "completed"))

    async def test_new_default_cannot_replace_the_pinned_colab_account(self):
        colab = ExhaustedColab()
        self.set_clouds(colab)
        batch_id = uuid4()
        hpc_mcp.hpc_batch_submit(batch_id, (VECTORS,))
        with patch.dict(os.environ, {"HPC_COLAB_ACCOUNT": "c" * 32}):
            result = await hpc_mcp.hpc_batch_step(batch_id)
        attempt = result.parts[0].attempts[-1]
        self.assertEqual(attempt.account, "a" * 32)
        self.assertEqual(attempt.reason, "account-profile-required")
        self.assertFalse(colab.calls)

    async def test_auto_failover_resumes_after_a_recorded_refusal_without_repeating_it(
        self,
    ):
        self.set_clouds(ExhaustedColab())
        batch_id = uuid4()
        hpc_mcp.hpc_batch_submit(
            batch_id, (VECTORS, VECTORS), ("google-colab", "modal")
        )
        await hpc_mcp.hpc_batch_step(batch_id)
        refused = await hpc_mcp.hpc_batch_step(batch_id)
        self.assertEqual(refused.parts[1].attempts[-1].reason, "resource-exhausted")
        resumed = await hpc_mcp.hpc_batch_step(batch_id, auto_failover=True)
        self.assertEqual(resumed.state, "completed")
        self.assertEqual(resumed.parts[0], refused.parts[0])
        self.assertEqual(
            [a.provider for a in resumed.parts[1].attempts], ["google-colab", "modal"]
        )

    async def test_checkpoint_without_a_provider_receipt_after_restart_is_retryable(
        self,
    ):
        self.set_environment()
        batch_id = uuid4()
        hpc_mcp.hpc_batch_submit(batch_id, (VECTORS,))
        journal = Journal(hpc_mcp._ledger(), batch_id)
        journal.save_history(
            [
                Dispatch(
                    job_id=uuid4(), part=0, provider="google-colab", started_at=utcnow()
                )
            ]
        )
        self.assertEqual(hpc_mcp.hpc_batch_status(batch_id).state, "retryable")
        self.assertEqual((await hpc_mcp.hpc_batch_step(batch_id)).state, "retryable")
        with self.assertRaisesRegex(ValueError, "outside the batch authorization"):
            await hpc_mcp.hpc_batch_step(batch_id, "modal", retry=True)

    def test_running_worker_past_the_deadline_is_visible(self):
        self.set_environment()
        batch_id = uuid4()
        hpc_mcp.hpc_batch_submit(batch_id, (VECTORS,))
        ledger = hpc_mcp._ledger()
        journal = Journal(ledger, batch_id)
        journal.save_history(
            [
                Dispatch(
                    job_id=uuid4(),
                    part=0,
                    provider="google-colab",
                    started_at=utcnow() - timedelta(minutes=6),
                )
            ]
        )
        with worker_lock(ledger, journal.lock_name, create=True):
            self.assertEqual(hpc_mcp.hpc_batch_status(batch_id).state, "overdue")

    def test_usage_does_not_invent_hours_for_missing_or_stale_quotas(self):
        self.set_environment()
        ledger = hpc_mcp._ledger()
        colab = hpc_mcp.hpc_usage_report("google-colab")
        self.assertEqual(colab.account_status, "not-reported")
        checked = utcnow()
        row = AccountEvidence(
            provider_id="kaggle",
            access="operator-existing-token",
            account_ref="f" * 32,
            observations=[
                {
                    "tool": "get_accelerator_quota",
                    "observed_at": checked - timedelta(minutes=16),
                    "status": "observed",
                    "facts": {"gpu-weekly": {"remaining_seconds": 3600}},
                }
            ],
        )
        ledger.record_account_evidence(row)
        quota = hpc_mcp.hpc_usage_report("kaggle").accounts[0]
        self.assertEqual(quota.status, "stale")
        self.assertIsNone(quota.available_gpu_hours)
        ledger.record_account_evidence(
            row.model_copy(
                update={
                    "observations": (
                        row.observations[0].model_copy(update={"observed_at": checked}),
                    )
                }
            )
        )
        self.assertEqual(
            hpc_mcp.hpc_usage_report("kaggle").accounts[0].available_gpu_hours, 1
        )
