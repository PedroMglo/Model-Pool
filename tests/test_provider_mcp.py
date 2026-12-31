"""Official preflight transport boundaries without using network or credentials."""

from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase, TestCase
from unittest.mock import patch

from httpx import ConnectError, HTTPStatusError, Request, Response
from mcp import types

from model_pool_mcp.compute import provider_mcp, provider_oauth


class ResultTest(TestCase):
    def test_quota_units_scope_and_unknown_value(self):
        quota = provider_mcp._kaggle_quota(
            {
                "gpu": {
                    "limitSeconds": 108000,
                    "usedSeconds": 45,
                    "privateAccountId": 2287,
                },
                "tpu": {"remainingSeconds": 72000, "limitSeconds": 72000},
            }
        )
        self.assertEqual(
            quota,
            {
                "gpu-weekly": {"limit_seconds": 108000, "used_seconds": 45},
                "tpu-weekly": {"remaining_seconds": 72000, "limit_seconds": 72000},
            },
        )
        ambiguous = provider_mcp._kaggle_quota(
            {
                "quotas": [
                    {"scope": "gpu", "remainingSeconds": 3600, "limitSeconds": 2000},
                    {"scope": "tpu", "remainingSeconds": 0},
                ]
            }
        )
        self.assertEqual(ambiguous, {"tpu-weekly": {"remaining_seconds": 0}})

    def test_structured_classification_and_transport(self):
        self.assertEqual(
            provider_mcp._provider_error("Unauthenticated user private@example.com"),
            "authentication-required",
        )
        self.assertEqual(
            provider_mcp._failure(ConnectError("private endpoint"))["stage"],
            "transport",
        )
        request = Request("GET", "https://www.kaggle.com/mcp")
        error = HTTPStatusError("private body", request=request, response=Response(403))
        self.assertEqual(
            provider_mcp._failure(error), {"stage": "http", "status_code": 403}
        )

    def test_scope_challenge_is_distinct_from_network_error(self):
        request = Request("POST", "https://colaboratory.googleapis.com/mcp")
        response = Response(
            403,
            headers={
                "WWW-Authenticate": 'Bearer error="insufficient_scope", private="secret"'
            },
        )
        result = provider_mcp._failure(
            HTTPStatusError("redacted", request=request, response=response)
        )
        self.assertEqual(
            result,
            {"stage": "http", "status_code": 403, "reason": "insufficient-oauth-scope"},
        )

    def test_colab_data_excludes_connection_information(self):
        data = {
            "runtimeSpecs": [
                {"eligible": True, "connectionInfo": {"token": "private"}},
                {"eligible": False},
                {"eligible": "unknown"},
            ]
        }
        self.assertEqual(
            provider_mcp._specs(data),
            {"catalogued": 3, "eligible": 1, "ineligible": 1, "eligible_t4": []},
        )
        self.assertEqual(
            provider_mcp._subscription({"tier": "FREE", "name": "private"}), "free"
        )

    def test_colab_readiness_uses_exact_eligible_spec_and_never_activates(self):
        names = {
            name: {}
            for name in (
                "create_runtime",
                "create_session",
                "execute_code",
                "get_runtime",
                "delete_runtime",
            )
        }
        self.assertEqual(
            provider_mcp.colab_remote_readiness({"tools": names})["status"],
            "account-evidence-unverified",
        )
        key = {"variant": "VARIANT_GPU", "accelerator": "T4", "shape": "SHAPE_STANDARD"}
        facts = provider_mcp._specs(
            {
                "runtimeSpecs": [
                    {"key": key, "eligible": True},
                    {"key": {**key, "shape": "SHAPE_HIGHMEM"}, "eligible": False},
                    {"key": {**key, "accelerator": "H100"}, "eligible": True},
                ]
            }
        )
        now = provider_mcp.utcnow()
        report = provider_mcp.colab_remote_readiness(
            {
                "tools": names,
                "observations": [
                    {
                        "tool": "get_subscription",
                        "status": "observed",
                        "facts": "free",
                        "observed_at": now.isoformat(),
                    },
                    {
                        "tool": "list_runtime_specs",
                        "status": "observed",
                        "facts": facts,
                        "observed_at": now.isoformat(),
                    },
                ],
            },
            as_of=now,
        )
        self.assertEqual(report["standard_t4_spec"], key)
        self.assertFalse(report["headless_dispatch_enabled"])
        self.assertIsNone(report["official_remaining_free_quota"])


class CredentialFlowTest(IsolatedAsyncioTestCase):
    async def test_colab_quota_project_is_explicit_and_never_reported(self):
        requests = []

        @asynccontextmanager
        async def connect(provider, headers=None):
            self.assertEqual(provider, "google-colab")
            requests.append(headers)
            yield object()

        async def describe(session, provider):
            return {"tools": {}}

        with (
            patch.dict("os.environ", {"MODEL_POOL_COLAB_ACCESS_TOKEN": "fixture-token"}),
            patch.object(provider_mcp, "_session", connect),
            patch.object(provider_mcp, "describe_tools", describe),
        ):
            await provider_mcp.discover("google-colab", credential="existing")
            report = await provider_mcp.discover(
                "google-colab", credential="existing", quota_project="fixture-project"
            )
            for provider, credential, project in (
                ("kaggle", "existing", "fixture-project"),
                ("google-colab", "public", "fixture-project"),
                ("google-colab", "existing", "fixture\r\nproject"),
            ):
                with self.assertRaises(ValueError):
                    await provider_mcp.discover(
                        provider, credential=credential, quota_project=project
                    )

        self.assertEqual(
            requests,
            [
                {"Authorization": "Bearer fixture-token"},
                {
                    "Authorization": "Bearer fixture-token",
                    "x-goog-user-project": "fixture-project",
                },
            ],
        )
        self.assertNotIn("fixture-project", str(report))
        self.assertNotIn("fixture-token", str(report))

    async def test_oauth_uses_one_bootstrap_then_authenticated_initialization(self):
        calls = []
        storage = SimpleNamespace(tokens=None)
        opaque_token = object()

        @asynccontextmanager
        async def consent(_):
            calls.append("one-consent")
            yield opaque_token, storage

        @asynccontextmanager
        async def connect(provider, headers=None, auth=None, timeout=20):
            self.assertEqual(provider, "kaggle")
            if auth is opaque_token:
                self.assertIsNone(headers)
                calls.append("bootstrap")
                yield "anonymous-mcp-session"
                calls.append("close-bootstrap")
            else:
                self.assertEqual(headers, {"Authorization": "Bearer test-only"})
                calls.append("authenticated-handshake")
                yield "authenticated-mcp-session"

        async def describe(session, _):
            names = (
                ("authorize",)
                if session == "anonymous-mcp-session"
                else ("get_accelerator_quota",)
            )
            return {"tools": dict.fromkeys(names)}

        async def provider_call(session, name):
            calls.append((session, name))
            if name == "authorize":
                storage.tokens = SimpleNamespace(access_token="test-only")
                return provider_mcp.KaggleReadResult()
            return provider_mcp.KaggleReadResult(
                structuredContent={"gpu": {"remainingSeconds": 120}}
            )

        with (
            patch.object(provider_oauth, "kaggle_oauth", consent),
            patch.object(provider_mcp, "_session", connect),
            patch.object(provider_mcp, "describe_tools", describe),
            patch.object(provider_mcp, "_kaggle_call", provider_call),
        ):
            result = await provider_mcp.discover(credential="kaggle-oauth")

        self.assertEqual(
            calls,
            [
                "one-consent",
                "bootstrap",
                ("anonymous-mcp-session", "authorize"),
                "close-bootstrap",
                "authenticated-handshake",
                ("authenticated-mcp-session", "get_accelerator_quota"),
            ],
        )
        self.assertEqual(
            result["observations"][0]["facts"],
            {"gpu-weekly": {"remaining_seconds": 120}},
        )
        self.assertNotIn("test-only", str(result))

    async def test_colab_read_allowlist_ignores_credential_and_mutation_tools(self):
        called = []

        class Fake:
            async def call_tool(self, name, args):
                called.append((name, args))
                return types.CallToolResult(
                    content=[], structuredContent={"tier": "FREE"}
                )

        await provider_mcp.account_evidence(
            Fake(),
            "google-colab",
            [
                "get_subscription",
                "get_runtime",
                "create_runtime",
                "delete_runtime",
            ],
        )
        self.assertEqual(called, [("get_subscription", {})])


class BridgeTest(IsolatedAsyncioTestCase):
    async def test_notebook_tools_are_refreshed_without_executing_them(self):
        import asyncio

        from model_pool_mcp.compute import colab_bridge

        changed = asyncio.Event()
        requested = []

        class Fake:
            async def initialize(self):
                return SimpleNamespace(
                    protocolVersion="2025-11-25",
                    serverInfo=SimpleNamespace(version="fixture"),
                )

            async def list_tools(self):
                names = {colab_bridge.BOOTSTRAP} | (
                    colab_bridge.EDIT_TOOLS | {"run_code_cell", "get_cells"}
                    if changed.is_set()
                    else set()
                )
                return SimpleNamespace(
                    tools=[SimpleNamespace(name=name) for name in names]
                )

            async def call_tool(self, name, args):
                requested.append(name)
                changed.set()
                return types.CallToolResult(content=[])

        before = await colab_bridge.inspect_bridge(Fake(), changed)
        self.assertEqual(before["initial_tools"], [colab_bridge.BOOTSTRAP])
        self.assertEqual(requested, [])
        after = await colab_bridge.inspect_bridge(Fake(), changed, connect=True)
        self.assertTrue(after["tool_change_observed"])
        self.assertEqual(after["status"], "notebook-tools-ready")
        self.assertEqual(after["execution_tools_advertised"], ["run_code_cell"])
        self.assertEqual(requested, [colab_bridge.BOOTSTRAP])


class AccountEvidenceTest(TestCase):
    def test_modal_workspace_amounts_remain_separate_from_hardware_quota(self):
        from datetime import timedelta
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from model_pool_mcp.compute.account_evidence import AccountEvidence
        from model_pool_mcp.compute.contracts import utcnow
        from model_pool_mcp.compute.dashboard import render
        from model_pool_mcp.compute.ledger import Ledger
        from model_pool_mcp.compute.reports import report

        now = utcnow()
        evidence = AccountEvidence(
            provider_id="modal",
            source="official-workspace-ui",
            access="operator-supervised-ui",
            account_ref="a" * 32,
            observations=[{
                "tool": "usage-and-billing", "observed_at": now, "status": "observed",
                "facts": {
                    "plan": "starter", "currency": "USD",
                    "cycle_start": "2026-12-01", "cycle_end_inclusive": "2026-12-31",
                    "displayed_credits_cents": 3000, "usage_cents": 0,
                    "usage_limit_cents": 3000, "net_spend_limit_cents": 0,
                },
            }],
        )
        with TemporaryDirectory() as directory:
            ledger = Ledger(Path(directory))
            self.assertTrue(ledger.record_account_evidence(evidence))
            data = report(ledger, {"provider": "modal"})
            self.assertEqual(data["account_quota"], [])
            self.assertIn("30.00", render(data, "capacity", {"provider": "modal"}))
            observations, quotas = evidence.report(now + timedelta(minutes=15))
            self.assertIsNone(observations[0]["facts"])
            self.assertEqual(quotas, [])

    def test_quota_snapshots_are_private_fresh_and_never_derive_availability(self):
        from datetime import timedelta
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from model_pool_mcp.compute.account_evidence import AccountEvidence
        from model_pool_mcp.compute.contracts import utcnow
        from model_pool_mcp.compute.dashboard import render
        from model_pool_mcp.compute.ledger import Ledger
        from model_pool_mcp.compute.reports import report

        now = utcnow()
        account = "f" * 32

        def check(stamp, status="observed"):
            row = {
                "tool": "get_accelerator_quota",
                "observed_at": stamp,
                "status": status,
            }
            if status == "observed":
                row["facts"] = {
                    "gpu-weekly": {"limit_seconds": 108000, "used_seconds": 3600},
                    "tpu-weekly": {"remaining_seconds": 7200},
                }
            else:
                row.update(stage="provider-tool", reason="authentication-required")
            return AccountEvidence(
                provider_id="kaggle",
                access="operator-oauth",
                account_ref=account,
                observations=[row],
            )

        with TemporaryDirectory() as directory:
            ledger = Ledger(Path(directory))
            stale = check(now - timedelta(hours=1))
            self.assertTrue(ledger.record_account_evidence(stale))
            self.assertTrue(
                all(
                    row["official_remaining_hours"] is None
                    for row in report(ledger, {})["account_quota"]
                )
            )
            self.assertTrue(ledger.record_account_evidence(check(now)))
            self.assertFalse(ledger.record_account_evidence(stale))
            state = report(ledger, {"account": account})
            quotas = {entry["scope"]: entry for entry in state["account_quota"]}
            self.assertIsNone(quotas["gpu-weekly"]["official_remaining_hours"])
            self.assertEqual(quotas["tpu-weekly"]["official_remaining_hours"], 2)
            self.assertTrue(
                all(row["status"] != "available" for row in state["inventory"])
            )
            self.assertIn("gpu-weekly", render(state, "capacity", {"account": account}))
            self.assertTrue(
                ledger.record_account_evidence(check(utcnow(), status="failed"))
            )
            latest = report(ledger, {})
            self.assertFalse(latest["account_quota"])
            self.assertIn("authentication-required", render(latest, "capacity", {}))


class NotebookAccountingTest(TestCase):
    def test_ui_lifecycle_and_gpu_stream_remain_independent_of_metered_time(self):
        from datetime import timedelta
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from uuid import uuid4

        from model_pool_mcp.compute.contracts import (
            NotebookMeasurement,
            Receipt,
            Target,
            Workload,
            utcnow,
        )
        from model_pool_mcp.compute.ledger import Ledger
        from model_pool_mcp.compute.phases import phases
        from model_pool_mcp.compute.reports import report

        start = utcnow() - timedelta(minutes=5)
        measurement = NotebookMeasurement(
            fixture_id="synthetic-t4-study",
            engine_version="2.14.1-cu130",
            precision="fp32",
            confirmation_source="colab-notebook-ui",
            held_out_accuracy=0.984375,
            training_samples=2048,
            held_out_samples=512,
            setup_ms=7406,
            computation_wall_ms=323.26,
            device_stream_elapsed_ms=322.99,
            peak_tensor_bytes=17274880,
            free_device_bytes_before=15527116800,
            total_device_bytes=15637086208,
            allocation_request_to_assignment_observation_ms=19600,
            observed_assignment_to_release_ms=83160,
            allocation_request_to_release_observation_ms=102760,
        )
        receipt = Receipt(
            source="provider-pilot",
            request_id=uuid4().hex,
            job_id=uuid4().hex,
            attempt_id=uuid4().hex,
            operation_index=0,
            workload=Workload(
                capability="hpc-t4-qualification",
                workload_class="synthetic",
                size=2560,
                unit="items",
                visibility="synthetic",
            ),
            target=Target(
                provider_id="google-colab",
                plan_id="free",
                resource_id="nvidia-t4",
                device_kind="gpu",
                hardware="tesla-t4",
                account_ref=uuid4().hex,
            ),
            assignment_id=uuid4().hex,
            device_refs=(uuid4().hex,),
            owned=True,
            state="final",
            outcome="completed",
            created_at=start,
            allocation_requested_at=start,
            assigned_at=start + timedelta(seconds=19.6),
            execution_started_at=start + timedelta(seconds=35),
            ended_at=start + timedelta(seconds=63),
            released_at=start + timedelta(seconds=102.76),
            release_status="confirmed",
            elapsed_ms=28000,
            notebook_measurement=measurement,
        )
        with TemporaryDirectory() as directory:
            ledger = Ledger(Path(directory))
            self.assertTrue(ledger.save(receipt))
            data = report(ledger, {})
            self.assertEqual(data["summary"]["provider-pilot"]["notebook_pilots"], 1)
            self.assertIsNone(
                data["resource_usage"][0]["confirmed_allocated_accelerator_hours"]
            )
            self.assertIsNone(
                data["resource_usage"][0]["measured_active_accelerator_hours"]
            )
            self.assertEqual(
                data["receipts"][0]["notebook_measurement"]["computation_wall_ms"],
                323.26,
            )
            self.assertIsNone(data["account_quota"][0]["official_remaining_hours"])
            self.assertIsNone(
                data["receipt_phases"][receipt.attempt_id]["execution_call_ms"]
            )

        measured_call = receipt.model_copy(
            update={
                "created_at": start - timedelta(seconds=2),
                "notebook_measurement": measurement.model_copy(
                    update={"confirmation_source": "colab-remote-mcp"}
                ),
                "worker_pipeline_ms": 8000,
            }
        )
        observed = phases(measured_call)
        self.assertEqual(observed["preflight_observation_ms"], 2000)
        self.assertEqual(observed["post_assignment_observation_ms"], 15400)
        self.assertEqual(observed["execution_call_ms"], 28000)
        self.assertEqual(observed["execution_unattributed_ms"], 20000)


class HeadlessPlanTest(TestCase):
    def test_request_identity_reused_and_only_exact_owned_runtime_can_be_released(self):
        from model_pool_mcp.compute.colab_headless import T4_KEY, ColabT4Plan

        with self.assertRaises(ValueError):
            ColabT4Plan.from_readiness({"status": "account-evidence-unverified"})
        plan = ColabT4Plan.from_readiness(
            {"status": "eligible-t4-observed", "standard_t4_spec": T4_KEY}
        )
        self.assertEqual(plan.create_arguments(), plan.create_arguments())
        self.assertEqual(
            ColabT4Plan.model_validate(plan.model_dump(exclude={"profile"})),
            plan,
        )
        self.assertEqual(plan.create_arguments()["runtime"]["runtimeSpec"], T4_KEY)
        with self.assertRaises(ValueError):
            plan.owned_assignment({"name": "runtimes/unrelated", "runtimeSpec": T4_KEY})
        owned = plan.owned_assignment(
            {
                "name": plan.runtime_name,
                "runtimeSpec": T4_KEY,
                "connectionInfo": {"token": "private"},
            }
        )
        self.assertNotIn("private", owned.model_dump_json())
        self.assertEqual(
            owned.delete_arguments(), {"name": plan.runtime_name, "allowMissing": True}
        )
        expected_session = f"{plan.runtime_name}/sessions/model-pool-{plan.request_id.hex}"
        self.assertEqual(
            owned.execution_identity({"name": expected_session})["session"],
            expected_session,
        )
        with self.assertRaises(ValueError):
            owned.execution_identity({"name": "runtimes/unrelated/sessions/other"})
        with self.assertRaises(ValueError):
            owned.release_confirmation("runtimes/unrelated", "not-found")
        self.assertFalse(owned.release_confirmation(plan.runtime_name, "unknown"))
        self.assertFalse(owned.release_confirmation(plan.runtime_name, "present"))
        self.assertTrue(owned.release_confirmation(plan.runtime_name, "not-found"))
