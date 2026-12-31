import asyncio
import hashlib
import json
import os
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from mcp import types

from model_pool_mcp.compute import provider_mcp
from model_pool_mcp.compute.account_evidence import RuntimeEligibility
from model_pool_mcp.compute.colab_headless import T4_KEY, TPU_V5E1_KEY, lifecycle_tools
from model_pool_mcp.compute.dashboard import render
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.phases import phases
from model_pool_mcp.compute.recovery import inspect, reconcile
from model_pool_mcp.compute.reports import report
from scripts import (
    colab_t4_pilot,
    colab_tensor_fixture,
    e5_pilot_fixture,
    hpc_mcp,
    hpc_accounts,
    t4_capacity_fixture,
    t4_capacity_probe,
    t4_pilot_fixture,
)
from scripts.e5_inputs import fixture_texts
from scripts.e5_pilot_workload import (
    DIMENSION,
    FIXTURE_ID,
    MODEL_REVISION,
    NUMPY_VERSION,
    OFFSETS,
    REPETITIONS,
    REPRESENTATION,
    ROLE,
    RUNTIME_VERSION,
    SIZE,
    TOKENIZERS_VERSION,
    input_digest,
)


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
                "runtimeSpec": args["runtime"]["runtimeSpec"],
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
            result = {
                "executionId": args["executionId"],
                "stdout": json.dumps(self.report()),
            }
        elif name == "delete_runtime":
            if args["name"] != self.runtime["name"]:
                raise AssertionError("Wrong deletion target")
            if self.confirmed:
                self.runtime = None
            result = {}
        else:
            raise AssertionError("Unexpected provider tool")
        return types.CallToolResult(content=[], structuredContent=result)

    def report(self):
        if self.runtime["runtimeSpec"] == T4_KEY:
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
            return report
        return self.tensor_report()

    def tensor_report(self):
        return {
            "fixture": "jax-fp32-matmul-v1",
            "backend": "tpu",
            "device": "TPU v5 lite",
            "backend_device_count": 1,
            "jax_version": "0.11.2",
            "jaxlib_version": "0.11.2",
            "numpy_version": "2.5.5",
            "precision": "fp32-highest",
            "seed": 18,
            "iterations": 64,
            "initialization_ms": 100,
            "cases_wall_ms": 400,
            "cases": [
                {
                    "size": 4096,
                    "input_sha256": colab_tensor_fixture.INPUT_SHA256,
                    "generation_ms": 30,
                    "input_staging_ms": 10,
                    "compilation_ms": 150,
                    "computation_ms": [2] * 64,
                    "result_staging_ms": 5,
                    "validated_cells": 17,
                    "max_absolute_error": 0.00001,
                }
            ],
        }


class CatalogueSession(FixtureSession):
    subscription = "FREE"

    async def initialize(self):
        return SimpleNamespace(protocolVersion="2025-03-26")

    async def list_tools(self, *, cursor=None):
        names = (*lifecycle_tools(), "get_subscription", "list_runtime_specs")
        return SimpleNamespace(
            tools=[SimpleNamespace(name=name, inputSchema={}) for name in names],
            nextCursor=None,
        )

    async def call_tool(self, name, args):
        if name == "get_subscription":
            payload = {"subscriptionTier": self.subscription}
        elif name == "list_runtime_specs":
            payload = {"runtimeSpecs": [{"key": T4_KEY, "eligible": True}]}
        else:
            return await super().call_tool(name, args)
        self.calls.append((name, args))
        return types.CallToolResult(content=[], structuredContent=payload)


class PilotTest(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.ledger = Ledger(Path(temp))
        self.describe_tools = provider_mcp.describe_tools
        self.account_evidence = provider_mcp.account_evidence
        self.enterContext(patch.dict(os.environ, {"HPC_COLAB_TPU_BUDGET_HOURS": "1"}))
        self.enterContext(patch.object(hpc_accounts, "check_colab_approval"))
        stamp = provider_mcp.utcnow().isoformat()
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
                    {"tool": "get_subscription", "status": "observed", "facts": "free",
                     "observed_at": stamp},
                    {
                        "tool": "list_runtime_specs",
                        "status": "observed",
                        "observed_at": stamp,
                        "facts": {"eligible_t4": [T4_KEY]},
                    },
                ],
            )
        )

    async def test_observations_expiring_after_lookup_never_submit_create(self):
        provider = FixtureSession()
        current = provider_mcp.utcnow()
        dispatch_id = uuid4().hex

        async def late_lookup(*args):
            provider_mcp.utcnow.return_value = current + timedelta(minutes=15)
            return None

        with (
            patch.object(provider_mcp, "utcnow", return_value=current),
            patch.object(colab_t4_pilot, "_lookup", side_effect=late_lookup),
            self.assertRaisesRegex(ValueError, "eligibility"),
        ):
            await colab_t4_pilot.run(
                provider, self.ledger, "a" * 32, dispatch_id=dispatch_id
            )
        receipt, recovery = self.ledger.attempt(dispatch_id)
        self.assertEqual((receipt.state, receipt.outcome), ("final", "refused"))
        self.assertIsNone(receipt.allocation_requested_at)
        self.assertIsNone(recovery)
        self.assertEqual(provider.calls, [])

    async def test_tpu_local_budget_is_separate_and_defaults_to_zero(self):
        self.tpu_evidence(True)
        provider = FixtureSession()
        with patch.dict(os.environ), self.assertRaisesRegex(ValueError, "budget"):
            del os.environ["HPC_COLAB_TPU_BUDGET_HOURS"]
            await colab_t4_pilot.run_tensor_probe(
                provider, self.ledger, "a" * 32, credential_scope="test"
            )
        self.assertEqual(provider.calls, [])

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

    async def test_mcp_call_timings_persist_phases_and_omit_rpc_payloads(self):
        provider = CatalogueSession()
        with (
            patch.object(provider_mcp, "describe_tools", self.describe_tools),
            patch.object(provider_mcp, "account_evidence", self.account_evidence),
        ):
            receipt = await colab_t4_pilot.run(provider, self.ledger, "a" * 32)
        stored, _ = self.ledger.attempt(receipt.attempt_id)
        self.assertEqual(stored, receipt)
        calls = receipt.colab_mcp_calls
        self.assertEqual(
            [(call.phase, call.operation) for call in calls],
            [
                ("preflight", "initialize"),
                ("preflight", "list_tools"),
                ("preflight", "get_subscription"),
                ("preflight", "list_runtime_specs"),
                ("preflight", "get_runtime"),
                ("allocation", "create_runtime"),
                ("session", "create_session"),
                ("execution", "execute_code"),
                ("release", "delete_runtime"),
                ("release", "get_runtime"),
            ],
        )
        self.assertEqual(calls[-1].outcome, "error-reply")
        self.assertEqual(receipt.release_status, "confirmed")
        self.assertNotIn("private-runtime-token", receipt.model_dump_json())
        self.assertEqual(
            set(calls[0].model_dump()),
            {"phase", "operation", "elapsed_ms", "outcome"},
        )
        self.assertEqual(
            phases(receipt)["colab_mcp_observed_ms_by_phase"]["execution"],
            calls[7].elapsed_ms,
        )
        self.assertIn("MCP phase", render(report(self.ledger, {}), "lifecycle", {}))

    async def test_unverified_preflight_records_timings_without_allocating(self):
        provider = CatalogueSession()
        provider.subscription = "PRO"
        with (
            patch.object(provider_mcp, "describe_tools", self.describe_tools),
            patch.object(provider_mcp, "account_evidence", self.account_evidence),
            self.assertRaisesRegex(ValueError, "eligibility"),
        ):
            await colab_t4_pilot.run(provider, self.ledger, "a" * 32)
        (row,) = report(self.ledger, {})["receipts"]
        self.assertEqual(row["outcome"], "refused")
        self.assertEqual(row["release_status"], "unassigned")
        self.assertIsNone(row["allocation_requested_at"])
        self.assertEqual(len(row["colab_mcp_calls"]), 4)
        self.assertEqual(
            [name for name, _ in provider.calls],
            ["get_subscription", "list_runtime_specs"],
        )

    def tpu_evidence(self, eligible):
        facts = provider_mcp._specs(
            {
                "runtimeSpecs": [
                    {"key": TPU_V5E1_KEY, "eligible": eligible},
                    {
                        "key": {**TPU_V5E1_KEY, "shape": "SHAPE_HIGHMEM"},
                        "eligible": True,
                    },
                ]
            }
        )
        RuntimeEligibility.model_validate(facts)
        provider_mcp.account_evidence.return_value[1]["facts"] = facts

    async def test_tpu_requires_exact_eligible_spec_before_allocation(self):
        self.tpu_evidence(False)
        provider = FixtureSession()
        with self.assertRaisesRegex(ValueError, "eligibility"):
            await colab_t4_pilot.run_tensor_probe(
                provider, self.ledger, "a" * 32, credential_scope="test"
            )
        self.assertEqual(provider.calls, [])

    async def test_tpu_receipt_preserves_measured_phases_and_release(self):
        self.tpu_evidence(True)
        provider = FixtureSession()
        receipt = await colab_t4_pilot.run_tensor_probe(
            provider, self.ledger, "a" * 32, credential_scope="test"
        )
        stored, _ = self.ledger.attempt(receipt.attempt_id)
        self.assertEqual(stored, receipt)
        self.assertEqual(receipt.outcome, "completed")
        self.assertEqual(receipt.release_status, "confirmed")
        self.assertEqual(receipt.target.resource_id, "tpu-v5e-1")
        self.assertIsNone(receipt.notebook_measurement)
        self.assertIsNone(receipt.active_device_seconds)
        self.assertEqual(receipt.worker_pipeline_ms, 500)
        times = phases(receipt)
        self.assertEqual(times["computation_ms"], 128)
        self.assertEqual(times["compilation_ms"], 150)
        self.assertEqual(times["transfer_ms"], 10)
        self.assertEqual(times["result_staging_ms"], 5)
        self.assertEqual(provider.calls[1][1]["runtime"]["runtimeSpec"], TPU_V5E1_KEY)
        code = provider.calls[3][1]["code"]
        compile(code, "<colab-tensor-fixture>", "exec")
        self.assertIn(
            'main(["--backend", "tpu", "--size", "4096", "--iterations", "64"])', code
        )
        self.assertEqual(
            [name for name, _ in provider.calls[-2:]], ["delete_runtime", "get_runtime"]
        )
        data = report(self.ledger, {})
        self.assertEqual(data["summary"]["provider-pilot"]["tensor_pilots"], 1)
        self.assertIn("Fixture compilation ms", render(data, "execution", {}))

    async def test_tpu_executes_after_timeout_only_with_exact_runtime_connection_evidence(
        self,
    ):
        class LateReadySession(FixtureSession):
            async def call_tool(self, name, args):
                if name == "get_runtime" and self.runtime:
                    self.runtime["connectionInfo"]["url"] = (
                        "https://runtime.example.test/"
                    )
                return await super().call_tool(name, args)

        self.tpu_evidence(True)
        provider = LateReadySession(lost_create=True)
        receipt = await colab_t4_pilot.run_tensor_probe(
            provider, self.ledger, "a" * 32, credential_scope="test"
        )
        self.assertEqual(receipt.outcome, "completed")
        self.assertEqual(receipt.release_status, "confirmed")
        operations = [name for name, _ in provider.calls]
        self.assertEqual(operations.count("create_runtime"), 1)
        self.assertEqual(
            operations[2:5], ["get_runtime", "create_session", "execute_code"]
        )
        self.assertNotIn("runtime.example.test", receipt.model_dump_json())

    async def test_tpu_wrong_data_fingerprint_still_verifies_release(self):
        class WrongInputSession(FixtureSession):
            def report(self):
                result = super().report()
                result["cases"][0]["input_sha256"] = "0" * 64
                return result

        self.tpu_evidence(True)
        provider = WrongInputSession()
        receipt = await colab_t4_pilot.run_tensor_probe(
            provider, self.ledger, "a" * 32, credential_scope="test"
        )
        self.assertEqual(receipt.outcome, "failed")
        self.assertEqual(receipt.release_status, "confirmed")
        self.assertIsNone(receipt.tensor_measurement)

    async def test_capacity_pilot_uses_the_same_pinned_source_and_free_t4(self):
        provider = FixtureSession()
        with (
            patch.object(
                t4_capacity_fixture, "reference", return_value=("a" * 64, "b" * 64)
            ),
            patch.object(colab_t4_pilot, "_run", new_callable=AsyncMock) as runner,
        ):
            await colab_t4_pilot.run_capacity(
                provider, self.ledger, "a" * 32, credential_scope="test"
            )
        runner.assert_awaited_once()
        session, ledger, decision, workload, source, credential_scope = (
            runner.await_args.args
        )
        self.assertIs(session, provider)
        self.assertIs(ledger, self.ledger)
        self.assertEqual(credential_scope, "test")
        self.assertEqual(runner.await_args.kwargs["profile"], "t4")
        target = decision.selection.target
        self.assertEqual(
            (target.provider_id, target.plan_id, target.resource_id),
            ("google-colab", "free", "nvidia-t4"),
        )
        self.assertEqual(workload.size, 54)
        self.assertEqual(
            hashlib.sha256(source.encode()).hexdigest(), t4_capacity_probe.SOURCE_SHA256
        )

    async def test_t4_tensor_pilot_uses_the_same_probe_and_owned_release(self):
        class TensorSession(FixtureSession):
            def report(self):
                return {
                    **self.tensor_report(),
                    "backend": "gpu",
                    "device": "Tesla T4",
                    "jax_version": "0.11.1",
                    "jaxlib_version": "0.11.1",
                    "numpy_version": "2.4.6",
                }

        provider = TensorSession()
        receipt = await colab_t4_pilot.run_tensor_probe(
            provider, self.ledger, "a" * 32, credential_scope="test", profile="t4"
        )
        self.assertEqual(receipt.outcome, "completed")
        self.assertEqual(receipt.release_status, "confirmed")
        self.assertEqual(receipt.target.resource_id, "nvidia-t4")
        self.assertEqual(receipt.tensor_measurement.jax_version, "0.11.1")
        self.assertEqual(
            receipt.tensor_measurement.input_sha256, colab_tensor_fixture.INPUT_SHA256
        )
        self.assertIsNone(receipt.notebook_measurement)
        self.assertEqual(provider.calls[1][1]["runtime"]["runtimeSpec"], T4_KEY)
        self.assertIn(
            'main(["--backend", "gpu", "--size", "4096", "--iterations", "64"])',
            provider.calls[3][1]["code"],
        )
        self.assertEqual(
            [name for name, _ in provider.calls[-2:]], ["delete_runtime", "get_runtime"]
        )

    async def test_e5_pilot_reuses_owned_colab_lifecycle_and_validates_cpu_reference(
        self,
    ):
        reference = {
            "token_counts": [499] * SIZE,
            "fingerprints": [[f"{index:064x}"] * len(OFFSETS) for index in range(SIZE)],
        }
        payload = {
            "fixture": FIXTURE_ID,
            "revision": MODEL_REVISION,
            "representation": REPRESENTATION,
            "input_sha256": input_digest(fixture_texts(SIZE, REPETITIONS)),
            "role": ROLE,
            "dimension": DIMENSION,
            "hardware": "Tesla T4",
            "runtime_version": RUNTIME_VERSION,
            "tokenizers_version": TOKENIZERS_VERSION,
            "numpy_version": NUMPY_VERSION,
            "cuda_operators": ["MatMul"],
            "dependency_ms": 10,
            "artifact_ms": 2000,
            "setup_ms": 150,
            "embedding_ms": 120,
            "pipeline_ms": 2400,
            "bootstrap_ms": 100,
            "memory": {
                "process_peak_rss_kib": 1228800,
                "device_total_mib": 14931,
                "device_used_mib": [18, 904, 1398],
            },
            **reference,
        }
        class E5Session(CatalogueSession):
            def __init__(self, report):
                super().__init__()
                self.fixture_report = report

            def report(self):
                return self.fixture_report

        for matched in (True, False):
            with self.subTest(matched=matched):
                result = (
                    payload
                    if matched
                    else {
                        **payload,
                        "fingerprints": list(reversed(reference["fingerprints"])),
                    }
                )

                provider = E5Session(result)

                @asynccontextmanager
                async def provider_session(*args, fixture=provider, **kwargs):
                    yield fixture

                job_id = uuid4()
                with (
                    patch.object(e5_pilot_fixture, "local_reference", return_value=reference),
                    patch.object(hpc_mcp.provider_mcp, "_session", provider_session),
                    patch.dict(os.environ, {
                        "HPC_ENABLE_CLOUD": "1",
                        "HPC_HOME": str(self.ledger.directory.parent),
                        "HPC_COLAB_ACCOUNT": "a" * 32,
                        "HPC_COLAB_ACCESS_TOKEN": "fixture-token",
                        "HPC_COLAB_CREDENTIALS": "",
                        "HPC_COLAB_BILLING_DISABLED_PROJECT": "fixture-project",
                        "HPC_COLAB_BUDGET_HOURS": "1",
                    }),
                ):
                    capabilities = hpc_mcp.hpc_capabilities().providers
                    self.assertIn(FIXTURE_ID, capabilities["google-colab"].workloads)
                    self.assertNotIn(FIXTURE_ID, capabilities["modal"].workloads)
                    refusal = await hpc_mcp.hpc_run(uuid4(), FIXTURE_ID, "modal")
                    self.assertEqual(refusal.error_code, "unsupported-provider")
                    job = await hpc_mcp.hpc_run(job_id, FIXTURE_ID)
                    self.assertEqual(hpc_mcp.hpc_status(job_id), job)
                    self.assertEqual(await hpc_mcp.hpc_run(job_id, FIXTURE_ID), job)
                self.assertEqual(job.status, "completed" if matched else "failed")
                receipt, _ = self.ledger.attempt(job_id.hex)
                self.assertEqual(receipt.release_status, "confirmed")
                created = [
                    args for name, args in provider.calls if name == "create_runtime"
                ]
                self.assertEqual(len(created), 1)
                self.assertEqual(created[0]["runtime"]["runtimeSpec"], T4_KEY)
                self.assertEqual(
                    [name for name, _ in provider.calls[-2:]],
                    ["delete_runtime", "get_runtime"],
                )
                code = next(
                    args["code"]
                    for name, args in provider.calls
                    if name == "execute_code"
                )
                compile(code, "<colab-e5-fixture>", "exec")
                timings = phases(receipt)
                if matched:
                    self.assertEqual(receipt.outcome, "completed")
                    self.assertEqual(
                        receipt.embedding_measurement.representation, REPRESENTATION
                    )
                    self.assertEqual(job.measurement, receipt.embedding_measurement)
                    self.assertEqual(job.measurement.bootstrap_ms, 100)
                    self.assertEqual(
                        job.measurement.memory.device_used_mib, (18, 904, 1398)
                    )
                    with self.ledger._open() as db:
                        (stored,) = db.execute(
                            "SELECT body FROM receipt WHERE id=?", (job_id.hex,)
                        ).fetchone()
                    portable = json.loads(stored)["embedding_measurement"]
                    self.assertNotIn("memory", portable)
                    self.assertNotIn("bootstrap_ms", portable)
                    self.assertEqual(timings["public_artifact_acquisition_ms"], 2000)
                    self.assertEqual(timings["embedding_pass_ms"], 120)
                    self.assertIsNone(timings["computation_ms"])
                    self.assertNotIn("fingerprints", receipt.model_dump_json())
                    self.assertIn(
                        "Public artifact acquisition ms",
                        render(report(self.ledger, {}), "execution", {}),
                    )
                else:
                    self.assertEqual(receipt.outcome, "failed")
                    self.assertIsNone(receipt.embedding_measurement)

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
        self.assertEqual(
            [
                call["operation"]
                for call in recovered["receipt"]["colab_mcp_calls"]
                if call["phase"] == "recovery"
            ],
            ["get_runtime", "delete_runtime", "get_runtime"],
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
