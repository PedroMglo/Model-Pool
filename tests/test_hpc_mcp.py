import asyncio
import logging
import os
from contextlib import asynccontextmanager
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase
from unittest.mock import patch
from uuid import uuid4

from model_pool_mcp.compute.recovery import colab_credential_scope
from scripts import hpc_batch, hpc_dashboard, hpc_mcp
from scripts.t4_vector_workload import VectorBatch
from test_colab_t4_pilot import CatalogueSession


class HPCProtocolTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        state = self.enterContext(TemporaryDirectory())
        self.enterContext(patch.object(hpc_mcp.hpc_accounts, "check_colab_approval"))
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
                },
            )
        )

    def use_provider(self, provider):
        @asynccontextmanager
        async def open_session(provider_id, headers, timeout):
            self.assertEqual(provider_id, "google-colab")
            self.assertEqual(headers["x-goog-user-project"], "test-colab-project")
            yield provider

        self.enterContext(patch.object(hpc_mcp.provider_mcp, "_session", open_session))

    async def test_publishes_structured_mcp_tool_contracts(self):
        tools = await hpc_mcp.mcp.list_tools()
        self.assertEqual(
            {tool.name for tool in tools},
            {
                "hpc_capabilities",
                "hpc_run",
                "hpc_status",
                "hpc_batch_submit",
                "hpc_batch_step",
                "hpc_batch_status",
                "hpc_batches",
                "hpc_usage_report",
                "hpc_refresh_limits",
                "hpc_reconcile",
            },
        )
        self.assertTrue(all(tool.outputSchema for tool in tools))

    def test_invalid_provider_notification_is_logged_without_its_payload(self):
        notice = logging.LogRecord(
            "root",
            logging.WARNING,
            "mcp/shared/session.py",
            1,
            "Failed to validate notification: %s",
            ("private test output",),
            None,
        )
        self.assertTrue(hpc_mcp._redact_sdk_notification(notice))
        self.assertEqual(
            notice.getMessage(), "The MCP provider sent a malformed notification"
        )

    def test_colab_reconciliation_scope_survives_access_token_renewal(self):
        project = "test-colab-project"
        first = colab_credential_scope(project, "access-1", refresh_grant="grant-1")
        self.assertEqual(
            first, colab_credential_scope(project, "access-2", refresh_grant="grant-1")
        )
        self.assertNotEqual(
            first, colab_credential_scope(project, "access-1", refresh_grant="grant-2")
        )
        self.assertNotEqual(first, colab_credential_scope(project, "access-1"))

    async def test_unconfigured_server_refuses_dispatch_before_opening_provider(self):
        with patch.dict(os.environ, {"HPC_ENABLE_CLOUD": "0"}):
            capabilities = hpc_mcp.hpc_capabilities()
            self.assertEqual(
                capabilities.providers["google-colab"].configuration, "disabled"
            )
            job_id = uuid4()
            result = await hpc_mcp.hpc_run(job_id, "t4-classifier-v1")
        self.assertEqual((result.status, result.error_code), ("refused", "disabled"))
        self.assertEqual(hpc_mcp.hpc_status(job_id).status, "not-found")

    async def test_e5_reference_failure_refuses_before_provider_authentication(self):
        workload = hpc_mcp.e5_pilot_fixture.FIXTURE_ID
        job_id = uuid4()
        with (
            patch.object(
                hpc_mcp.e5_pilot_fixture, "fixture_source", return_value="fixture"
            ),
            patch.object(
                hpc_mcp.e5_pilot_fixture, "local_reference", side_effect=ValueError
            ),
            patch.object(hpc_mcp, "_colab_auth") as authenticate,
            patch.object(hpc_mcp.provider_mcp, "_session") as session,
        ):
            result = await hpc_mcp.hpc_run(job_id, workload)
        self.assertEqual(
            (result.status, result.error_code), ("refused", "e5-reference-unavailable")
        )
        self.assertEqual(hpc_mcp.hpc_status(job_id).status, "not-found")
        authenticate.assert_not_called()
        session.assert_not_called()

    async def test_gpu_job_survives_retry_and_can_be_read_by_another_client(self):
        provider = CatalogueSession()
        self.use_provider(provider)
        job_id = uuid4()
        result = await hpc_mcp.hpc_run(job_id, "t4-classifier-v1")
        self.assertEqual(
            (result.status, result.release_status), ("completed", "confirmed")
        )
        self.assertEqual(result.measurement.computation_wall_ms, 500)
        self.assertIsNotNone(result.receipt_duration_ms)
        self.assertNotIn("private-runtime-token", result.model_dump_json())
        self.assertEqual(hpc_mcp.hpc_status(job_id), result)
        self.assertEqual(await hpc_mcp.hpc_run(job_id, "t4-classifier-v1"), result)
        conflict = await hpc_mcp.hpc_run(job_id, "t4-matrix-capacity-v1")
        self.assertEqual(conflict.error_code, "job-id-conflict")
        self.assertEqual(
            [name for name, _ in provider.calls].count("create_runtime"), 1
        )
        budget = hpc_mcp.hpc_usage_report().accounts[0].local_hours_budget
        self.assertEqual(budget.limit_hours, 30)
        self.assertLess(budget.estimated_remaining_hours, 30)
        dashboard = hpc_dashboard.render(hpc_mcp._ledger(), {})
        for value in (
            "Google Colab",
            "Modal",
            "Livre · estimativa",
            "Saldo desconhecido",
            "Tarefas lançadas",
            job_id.hex,
            "Concluída",
        ):
            self.assertIn(value, dashboard)
        self.assertNotIn("fixture-oauth-token", dashboard)

    async def test_local_hours_budget_refuses_before_creating_a_gpu(self):
        provider = CatalogueSession()
        self.use_provider(provider)
        with patch.dict(os.environ, {"HPC_COLAB_BUDGET_HOURS": "0"}):
            job = await hpc_mcp.hpc_run(uuid4(), "t4-classifier-v1")
        self.assertEqual(
            (job.status, job.error_code), ("refused", "local-hours-budget-exhausted")
        )
        self.assertNotIn("create_runtime", [name for name, _ in provider.calls])

    async def test_status_distinguishes_a_running_worker_from_a_lost_worker(self):
        provider = CatalogueSession()
        self.use_provider(provider)
        job_id = uuid4()
        self.assertEqual(
            (await hpc_mcp.hpc_run(job_id, "t4-classifier-v1")).status, "completed"
        )
        ledger = hpc_mcp._ledger()
        receipt, _ = ledger.attempt(job_id.hex)
        running = receipt.model_copy(
            update={
                "sequence": receipt.sequence + 1,
                "state": "running",
                "ended_at": None,
                "outcome": None,
                "released_at": None,
                "release_requested_at": None,
                "release_status": "pending",
                "notebook_measurement": None,
            }
        )
        self.assertTrue(ledger.save(running, previous=receipt.sequence))
        with hpc_batch.worker_lock(ledger, f"dispatch-{job_id.hex}", create=True):
            self.assertEqual(hpc_mcp.hpc_status(job_id).status, "pending")
        interrupted = hpc_mcp.hpc_status(job_id)
        self.assertEqual(interrupted.status, "reconciliation-required")
        self.assertEqual(interrupted.error_code, "dispatch-interrupted")

    async def test_second_call_while_allocation_is_pending_does_not_duplicate_it(self):
        started = asyncio.Event()
        proceed = asyncio.Event()

        class PendingProvider(CatalogueSession):
            async def call_tool(self, name, args):
                if name == "create_runtime":
                    started.set()
                    await proceed.wait()
                return await super().call_tool(name, args)

        provider = PendingProvider()
        self.use_provider(provider)
        job_id = uuid4()
        first = asyncio.create_task(hpc_mcp.hpc_run(job_id, "t4-classifier-v1"))
        try:
            await asyncio.wait_for(started.wait(), timeout=5)
            retry = await hpc_mcp.hpc_run(job_id, "t4-classifier-v1")
            self.assertEqual(retry.status, "pending")
        finally:
            proceed.set()
            result = await first
        self.assertEqual(result.status, "completed")
        self.assertEqual(
            [name for name, _ in provider.calls].count("create_runtime"), 1
        )

    async def test_missing_release_evidence_blocks_further_dispatch(self):
        provider = CatalogueSession(confirmed=False)
        self.use_provider(provider)
        job_id = uuid4()
        result = await hpc_mcp.hpc_run(job_id, "t4-classifier-v1")
        self.assertEqual(result.status, "reconciliation-required")
        self.assertIsNone(result.measurement)
        self.assertEqual(hpc_mcp.hpc_status(job_id), result)
        next_job = await hpc_mcp.hpc_run(uuid4(), "t4-classifier-v1")
        self.assertEqual(next_job.status, "refused")
        self.assertEqual(
            [name for name, _ in provider.calls].count("create_runtime"), 1
        )

    async def test_caller_vectors_are_checked_and_retry_is_bound_to_the_input(self):
        class VectorProvider(CatalogueSession):
            def report(self):
                return {
                    "hardware": "Tesla T4",
                    "computation_ms": 0.1,
                    "pipeline_ms": 10,
                    "similarities": [[1.0, 0.0], [0.0, 1.0]],
                }

        provider = VectorProvider()
        self.use_provider(provider)
        job_id = uuid4()
        workload = "t4-vector-similarity-v1"
        batch = VectorBatch(vectors=((1.0, 0.0), (0.0, 1.0)))
        result = await hpc_mcp.hpc_run(job_id, workload, batch=batch)
        self.assertEqual(
            (result.status, result.release_status), ("completed", "confirmed")
        )
        self.assertEqual(result.measurement.similarities, ((1.0, 0.0), (0.0, 1.0)))
        self.assertEqual(await hpc_mcp.hpc_run(job_id, workload, batch=batch), result)
        different = VectorBatch(vectors=((0.0, 1.0), (1.0, 0.0)))
        refused = await hpc_mcp.hpc_run(job_id, workload, batch=different)
        self.assertEqual(refused.error_code, "job-id-conflict")
        self.assertEqual(
            [name for name, _ in provider.calls].count("create_runtime"), 1
        )

    async def test_incorrect_vector_result_is_released_without_success(self):
        class IncorrectProvider(CatalogueSession):
            def report(self):
                return {
                    "hardware": "Tesla T4",
                    "computation_ms": 0.1,
                    "pipeline_ms": 10,
                    "similarities": [[1.0, 1.0], [1.0, 1.0]],
                }

        provider = IncorrectProvider()
        self.use_provider(provider)
        batch = VectorBatch(vectors=((1.0, 0.0), (0.0, 1.0)))
        result = await hpc_mcp.hpc_run(uuid4(), "t4-vector-similarity-v1", batch=batch)
        self.assertEqual(
            (result.status, result.release_status), ("failed", "confirmed")
        )
        self.assertIsNone(result.measurement)
