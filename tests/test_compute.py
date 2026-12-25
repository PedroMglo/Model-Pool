"""Local and synthetic acceptance for issue #18. No provider clients are used."""

from datetime import datetime, timedelta, timezone
from importlib.util import find_spec
from pathlib import Path
from unittest import TestCase, skipUnless
from unittest.mock import patch
from urllib.request import build_opener, ProxyHandler, Request as HTTPRequest
from urllib.error import HTTPError
from contextlib import contextmanager
from html import escape
import json
import os
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
from uuid import uuid4

from model_pool_mcp.compute import capacity, dashboard, lifecycle, placement
from model_pool_mcp.compute.contracts import (
    Implementation,
    Receipt,
    Target,
    TimingEstimate,
    Workload,
    utcnow,
)
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.local import target
from model_pool_mcp.compute.reports import report
from model_pool_mcp.compute.routing import (
    Account,
    Candidate,
    Observation,
    PlacementPolicy,
    decide,
    fallback,
)
from model_pool_mcp.contracts import Request
from model_pool_mcp.service import execute

FIXED = datetime(2026, 12, 19, 12, tzinfo=timezone.utc)
ROOT = Path(__file__).resolve().parents[1]


def fixture(now=FIXED):
    account = Account(
        account_ref="a" * 32,
        provider_id="google-colab",
        plan_id="free",
        approved_resources={"nvidia-t4"},
        permitted_capabilities={"forecast"},
        interactive_approved=True,
    )
    t4 = Target(
        provider_id=account.provider_id,
        plan_id=account.plan_id,
        account_ref=account.account_ref,
        resource_id="nvidia-t4",
        device_kind="gpu",
        hardware="t4",
    )
    workload = Workload(
        capability="forecast",
        workload_class="series",
        size=64,
        unit="items",
        visibility="synthetic",
        semantics="trend-v1",
        precision="fp64",
    )
    local = Implementation(
        implementation_id="sklearn.forecast",
        capability="forecast",
        engine="sklearn",
        semantics="trend-v1",
        precision="fp64",
    )
    synthetic_gpu = local.model_copy(
        update={"implementation_id": "fixture.forecast", "device_kind": "gpu"}
    )
    estimate = TimingEstimate(
        source="synthetic",
        p50_ms=1000,
        p95_ms=1100,
        samples=20,
        observed_from=now - timedelta(hours=2),
        observed_until=now - timedelta(hours=1),
    )
    observation = Observation(
        target=t4,
        observed_at=now - timedelta(minutes=1),
        eligibility="eligible",
        availability="requestable",
        host_memory_free_bytes=4096,
        device_memory_total_bytes=4096,
        device_memory_free_bytes=3000,
        price_eur_per_hour=0,
        remaining_seconds=60,
    )
    cpu = Candidate(
        implementation=local,
        target=target(),
        qualified=True,
        estimate=estimate,
        estimate_workload=workload,
    )
    gpu = Candidate(
        implementation=synthetic_gpu,
        target=t4,
        account=account,
        observation=observation,
        qualified=True,
        estimate_workload=workload,
        host_required_bytes=1024,
        device_required_bytes=2048,
        estimate=estimate.model_copy(update={"p50_ms": 400, "p95_ms": 500}),
    )
    policy = PlacementPolicy(
        as_of=now, experimental_account=account.account_ref, allow_local_fallback=True
    )
    return workload, cpu, gpu, policy


class MockProvider:
    def __init__(self, failure=None):
        self.failure = failure
        self.calls = []
        self.freed = set()

    def allocate(self, resource, attempt, _):
        self.calls.append("allocate")
        if self.failure == "refused":
            raise lifecycle.Refused
        if self.failure == "lost-allocation":
            raise TimeoutError
        return lifecycle.Lease(
            attempt_id=attempt,
            assignment_id=uuid4().hex,
            target=resource,
            device_refs=(uuid4().hex,),
            created_for_attempt=self.failure != "unowned",
        )

    def execute(self, lease, workload, deadline):
        self.calls.append("execute")
        if self.failure == "timeout":
            raise TimeoutError
        if self.failure == "cancelled":
            raise KeyboardInterrupt
        if self.failure == "exception":
            raise ValueError("private test error")
        return {"fixture": True}

    def release(self, lease, deadline):
        self.calls.append("release")
        if self.failure == "unresolved":
            raise ConnectionError
        self.freed.add(lease.assignment_id)
        if self.failure == "lost-ack":
            raise ConnectionError

    def released(self, lease, deadline):
        return lease.assignment_id in self.freed


class ComputeTest(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.base = Path(directory.name)
        self.ledger = Ledger(self.base)

    def test_external_capacity_can_win_when_cpu_memory_is_insufficient(self):
        workload, cpu, gpu, policy = fixture()
        observed = Observation(
            target=cpu.target,
            observed_at=policy.as_of,
            source="local-device-probe",
            eligibility="eligible",
            availability="available",
            host_memory_free_bytes=4096,
        )
        roomy = cpu.model_copy(
            update={"host_required_bytes": 2048, "observation": observed}
        )
        tight = roomy.model_copy(update={"host_required_bytes": 8192})
        stale = tight.model_copy(update={"observation": None})
        slower = gpu.model_copy(
            update={"estimate": gpu.estimate.model_copy(update={"p95_ms": 2000})}
        )
        self.assertEqual(
            decide(workload, (roomy, slower), policy).selection.target, cpu.target
        )
        decision = decide(workload, (tight, slower), policy)
        self.assertEqual(
            decision.alternatives[0].reasons, ("host-memory-insufficient",)
        )
        self.assertEqual(decision.selection.target, gpu.target)
        self.assertIsNone(fallback(decision, policy))
        self.assertIn(
            "host-memory-unknown",
            decide(workload, (stale,), policy).alternatives[0].reasons,
        )

    def test_pr19_contract_and_projection(self):
        if find_spec("jsonschema") is None:
            self.skipTest("JSON Schema development validation")
        from jsonschema import Draft202012Validator, FormatChecker

        docs = ROOT / "docs" / "compute-contracts"
        profile = json.loads(
            (ROOT / "src/model_pool_mcp/compute/google-colab-free.json").read_text()
        )
        profile_schema = json.loads((docs / "provider.schema.json").read_text())
        observation_schema = json.loads((docs / "observation.schema.json").read_text())
        for schema in (profile_schema, observation_schema):
            Draft202012Validator.check_schema(schema)
        Draft202012Validator(profile_schema, format_checker=FormatChecker()).validate(
            profile
        )
        source_ids = {source["id"] for source in profile["sources"]}
        self.assertEqual(len(source_ids), len(profile["sources"]))
        for resource in profile["resources"]:
            self.assertLessEqual(
                set(
                    resource["source_ids"] + resource["initial_evidence"]["source_ids"]
                ),
                source_ids,
            )
        _, _, gpu, _ = fixture()
        raw = {
            "schema_version": "1.0.0",
            "provider_id": gpu.target.provider_id,
            "plan_id": gpu.target.plan_id,
            "resource_id": gpu.target.resource_id,
            "observed_at": FIXED.isoformat(),
            "valid_until": None,
            "source": "local_ledger",
            "eligibility": "unknown",
            "availability": "unknown",
            "assignment_id": None,
            "actual_hardware": None,
            "actual_device_count": None,
            "device_memory_total_bytes": None,
            "device_memory_free_bytes": None,
            "host_memory_free_bytes": None,
            "quota": {
                name: None
                for name in observation_schema["properties"]["quota"]["required"]
            },
            "execution": None,
            "benchmark": None,
        }
        Draft202012Validator(
            observation_schema, format_checker=FormatChecker()
        ).validate(raw)
        projected = Observation.from_fixture(profile, gpu.account, raw)
        self.assertIsNone(projected.remaining_seconds)
        self.assertEqual(projected.availability, "unknown")
        with self.assertRaises(ValueError):
            Observation.from_fixture(
                profile, gpu.account, {**raw, "resource_id": "excluded"}
            )

    def test_gate_and_routing(self):
        workload, cpu, gpu, policy = fixture()
        decision = decide(workload, (cpu, gpu), policy)
        self.assertEqual(decision.selection.target, gpu.target)
        self.assertEqual(fallback(decision, policy).target, cpu.target)
        default = PlacementPolicy(as_of=FIXED)
        self.assertEqual(
            decide(workload, (cpu, gpu), default).selection.target, cpu.target
        )
        self.assertEqual(decide(workload, (cpu, cpu), policy).selected_index, 0)
        self.assertIsNone(fallback(decision, default))
        self.assertEqual(
            decide(
                workload, (cpu, gpu), policy.model_copy(update={"deadline_ms": 550})
            ).selected_index,
            1,
        )
        self.assertIsNone(
            decide(
                workload, (cpu, gpu), policy.model_copy(update={"deadline_ms": 100})
            ).selection
        )
        cases = [
            (workload.model_copy(update={"visibility": "private"}), {}, "private-data"),
            (workload, {"account": None}, "account-not-approved"),
            (workload, {"unresolved_release": True}, "unresolved-release"),
            (workload, {"qualified": False}, "implementation-unqualified"),
            (
                workload,
                {
                    "implementation": gpu.implementation.model_copy(
                        update={"device_kind": "cpu"}
                    )
                },
                "device-incompatible",
            ),
            (
                workload,
                {
                    "implementation": gpu.implementation.model_copy(
                        update={"semantics": "approx"}
                    )
                },
                "semantics-mismatch",
            ),
            (
                workload.model_copy(update={"representation": "rep-v2"}),
                {},
                "representation-mismatch",
            ),
        ]
        for change, reason in [
            ({"observed_at": FIXED - timedelta(hours=1)}, "stale-observation"),
            ({"availability": "refused"}, "availability-refused"),
            ({"eligibility": "unknown"}, "entitlement-unknown"),
            ({"price_eur_per_hour": None}, "price-unknown"),
            ({"price_eur_per_hour": 1}, "budget-exceeded"),
            ({"remaining_seconds": None}, "quota-unknown"),
            ({"remaining_seconds": 0}, "quota-exhausted"),
            ({"device_memory_free_bytes": 100}, "device-memory-insufficient"),
        ]:
            cases.append(
                (
                    workload,
                    {"observation": gpu.observation.model_copy(update=change)},
                    reason,
                )
            )
        for payload, changes, reason in cases:
            with self.subTest(reason=reason):
                rejected = decide(payload, (gpu.model_copy(update=changes),), policy)
                self.assertIsNone(rejected.selection)
                self.assertIn(reason, rejected.alternatives[0].reasons)

    def test_real_cpu_receipt_has_no_payload_and_preserves_output(self):
        request = Request(
            capabilities=["inspect_python", "solve_linear"],
            inputs={
                "code": "private_sentinel_value = 42",
                "matrix": [[2, 1], [1, -1]],
                "values": [7, 2],
            },
        )
        with patch.dict(os.environ, {"MODEL_POOL_HOME": str(self.base)}):
            result = execute(request)
        self.assertEqual(result["status"], "ok" if find_spec("sympy") else "error")
        self.assertNotIn("receipt", result)
        data = report(self.ledger, {})
        self.assertNotIn("private_sentinel_value", json.dumps(data))
        observed = data["summary"]["local-worker"]
        self.assertEqual(
            (observed["requests"], observed["operations"], observed["started"]),
            (1, 2, 2),
        )
        self.assertEqual(observed["cpu_measurement_samples"], 2)
        self.assertTrue(
            all(row["release_status"] == "confirmed" for row in data["receipts"])
        )
        self.assertEqual(self.ledger.directory.stat().st_mode & 0o777, 0o700)
        self.assertEqual(self.ledger.path.stat().st_mode & 0o777, 0o600)
        impl = "python-ast.inspect_python"
        filtered = report(self.ledger, {"implementation": impl})
        self.assertEqual(filtered["matched"], 1)

    def test_timeout_reaps_local_worker(self):
        worker = "from time import sleep; sleep(30)"
        bootstrap = subprocess.Popen
        request = Request(capabilities=["inspect_python"], inputs={"code": "pass"})
        launched = []

        def start(_, **kwargs):
            proc = bootstrap([os.sys.executable, "-c", worker], **kwargs)
            launched.append(proc)
            return proc

        with (
            patch.dict(
                os.environ,
                {"MODEL_POOL_HOME": str(self.base), "MODEL_POOL_TIMEOUT_SECONDS": "1"},
            ),
            patch("model_pool_mcp.service.subprocess.Popen", side_effect=start),
        ):
            self.assertEqual(execute(request)["error"]["code"], "timeout")
        self.assertIsNotNone(launched[0].poll())
        row = report(self.ledger, {})["receipts"][0]
        self.assertEqual(
            (row["outcome"], row["release_status"]), ("timeout", "confirmed")
        )

    def test_synthetic_lifecycle_release_on_all_paths(self):
        workload, cpu, gpu, policy = fixture()
        decision = decide(workload, (cpu, gpu), policy)

        def persist(_):
            raise OSError("private path")

        for mode, expected in (
            (None, "completed"),
            ("persist-failed", "failed"),
            ("timeout", "timeout"),
            ("cancelled", "cancelled"),
            ("exception", "failed"),
            ("lost-ack", "completed"),
            ("refused", "refused"),
            ("unowned", "failed"),
        ):
            with self.subTest(mode=mode):
                provider = MockProvider(mode)
                row = lifecycle.exercise(
                    self.ledger,
                    decision,
                    workload,
                    provider,
                    persist if mode == "persist-failed" else lambda result: None,
                )
                self.assertEqual(row.outcome, expected)
                self.assertEqual(provider.calls.count("allocate"), 1)
                if mode in ("refused", "unowned"):
                    self.assertEqual(provider.calls, ["allocate"])
                    self.assertEqual(row.release_status, "unassigned")
                else:
                    self.assertEqual(provider.calls, ["allocate", "execute", "release"])
                    self.assertEqual(row.release_status, "confirmed")
        self.assertEqual(report(self.ledger, {})["account_quota"][0]["refusals"], 1)

    def test_restart_reconciles_only_owned_and_blocks_allocation(self):
        workload, cpu, gpu, policy = fixture()
        decision = decide(workload, (cpu, gpu), policy)
        disconnected = MockProvider("unresolved")
        row = lifecycle.exercise(
            self.ledger, decision, workload, disconnected, lambda result: None
        )
        self.assertEqual(row.release_status, "unknown")
        self.assertEqual(disconnected.calls.count("release"), 2)
        restarted = Ledger(self.base)
        provider = MockProvider()
        with self.assertRaises(RuntimeError):
            lifecycle.exercise(
                restarted, decision, workload, provider, lambda result: None
            )
        self.assertEqual(provider.calls, [])
        self.assertEqual(
            lifecycle.reconcile(restarted, gpu.target, provider)[0].release_status,
            "confirmed",
        )
        self.assertEqual(lifecycle.reconcile(restarted, gpu.target, provider), [])
        self.assertEqual(provider.calls, ["release"])

    def test_lost_allocation_acknowledgement_is_visible_and_blocks(self):
        workload, cpu, gpu, policy = fixture()
        decision = decide(workload, (cpu, gpu), policy)
        provider = MockProvider("lost-allocation")
        row = lifecycle.exercise(
            self.ledger, decision, workload, provider, lambda _: None
        )
        self.assertTrue(row.allocation_unknown)
        self.assertEqual(row.outcome, "timeout")
        self.assertEqual(lifecycle.reconcile(self.ledger, gpu.target, provider), [])
        with self.assertRaises(RuntimeError):
            lifecycle.exercise(
                self.ledger, decision, workload, provider, lambda _: None
            )
        self.assertEqual(provider.calls, ["allocate"])
        self.assertEqual(report(self.ledger, {})["unknown_allocations"], 1)

    def test_scope_units_intervals_and_duplicate(self):
        workload, _, gpu, _ = fixture()
        hour = timedelta(hours=1)
        device1, device2 = uuid4().hex, uuid4().hex
        for device in (device1, device1, device2):
            row = Receipt(
                source="synthetic",
                request_id="1" * 32,
                job_id="2" * 32,
                attempt_id=uuid4().hex,
                operation_index=0,
                workload=workload,
                target=gpu.target,
                assignment_id=uuid4().hex,
                device_refs=(device,),
                owned=True,
                created_at=FIXED,
                assigned_at=FIXED,
                ended_at=FIXED + hour,
                released_at=FIXED + hour,
                release_status="confirmed",
                state="final",
                outcome="completed",
                elapsed_ms=3600000,
            )
            self.assertTrue(self.ledger.save(row))
            self.assertFalse(self.ledger.save(row))
        data = report(
            self.ledger,
            {"start": "2026-12-19T13:00:00+01:00", "end": "2026-12-19T14:00:00Z"},
        )
        usage = data["resource_usage"][0]
        self.assertEqual(usage["confirmed_worker_or_lease_wall_hours"], 1)
        self.assertEqual(usage["confirmed_allocated_accelerator_hours"], 2)
        self.assertIsNone(usage["measured_active_accelerator_hours"])
        self.assertEqual((usage["jobs"], usage["attempts"]), (1, 3))
        self.assertIsNone(data["account_quota"][0]["official_remaining_hours"])

    def test_known_capacity_and_conditional_projection(self):
        hr = timedelta(hours=1)
        available = {"device": [(FIXED, FIXED + 8 * hr)]}
        occupied = {"device": [(FIXED, FIXED + 2 * hr), (FIXED + hr, FIXED + 3 * hr)]}
        result = capacity.known_capacity(FIXED, FIXED + 8 * hr, available, occupied)
        self.assertEqual(
            result, {"ceiling_device_hours": 8, "schedulable_device_hours": 5}
        )
        self.assertIsNone(
            capacity.known_capacity(FIXED, FIXED + 8 * hr, available, None)[
                "schedulable_device_hours"
            ]
        )
        evidence = [(FIXED - i * hr, FIXED - (i - 1) * hr, 0.5) for i in range(1, 9)]
        self.assertIsNone(
            capacity.projected_hours(evidence, FIXED, FIXED + 8 * hr, as_of=FIXED)
        )
        forecast = capacity.projected_hours(
            evidence, FIXED, FIXED + 8 * hr, as_of=FIXED, representative=True
        )
        self.assertEqual((forecast["hours"], forecast["sample_count"]), (4, 8))

    def test_capacity_evidence_is_visible_and_staleness_is_explicit(self):
        now = utcnow()
        hr = timedelta(hours=1)
        _, _, gpu, _ = fixture(now)
        evidence = capacity.CapacityEvidence(
            evidence_id=uuid4().hex,
            source="synthetic",
            target=gpu.target,
            recorded_at=now - hr,
            valid_until=now + hr,
            user_budget_hours=2,
            horizon=capacity.Interval(start=now + hr, end=now + 9 * hr),
            history=tuple(
                capacity.AvailabilitySample(
                    window=capacity.Interval(
                        start=now - (i + 1) * hr, end=now - i * hr
                    ),
                    available_hours=0.5,
                )
                for i in range(8)
            ),
            representative=True,
        )
        self.assertTrue(self.ledger.save_capacity(evidence))
        self.assertFalse(self.ledger.save_capacity(evidence))
        view = report(self.ledger, {})["capacity_evidence"][0]
        self.assertEqual(view["projected_hours"]["hours"], 4)
        self.assertEqual(view["source"], "synthetic")
        self.assertEqual(view["user_budget_hours"], 2)
        self.assertIsNone(evidence.summarize(now + 2 * hr)["projected_hours"])

    @skipUnless(find_spec("ortools"), "math extra")
    def test_small_solver_improves_greedy_with_shared_quota(self):
        slots = [
            placement.Slot("gpu-a", "one-account", 0, 10, 1024),
            placement.Slot("gpu-b", "one-account", 0, 10, 512),
        ]
        jobs = [
            placement.Job("slow", 1, 10, 1024, {"gpu-a": 8, "gpu-b": 1}),
            placement.Job("priority", 9, 6, 512, {"gpu-b": 3}),
            placement.Job("dependent", 5, 10, 512, {"gpu-b": 2}, ("priority",)),
        ]
        result = placement.compare(jobs, slots, {"one-account": 8})
        self.assertEqual(result["solver_status"], "OPTIMAL")
        self.assertEqual(set(result["selected"]), {"priority", "dependent"})
        self.assertEqual(result["greedy"].keys(), {"slow"})
        self.assertLessEqual(
            result["selected"]["priority"]["end"],
            result["selected"]["dependent"]["start"],
        )

    @contextmanager
    def _server(self):
        with dashboard.make_server(self.ledger, 0) as server:
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                yield "http://127.0.0.1:" + str(server.server_port)
            finally:
                server.shutdown()
                thread.join()

    def test_dashboard_views_share_records_and_refuse_mutation(self):
        workload, cpu, gpu, policy = fixture()
        row = lifecycle.exercise(
            self.ledger,
            decide(workload, (cpu, gpu), policy),
            workload,
            MockProvider("unresolved"),
            lambda result: None,
        )
        self.assertEqual(report(self.ledger, {})["unresolved"], 1)
        opener = build_opener(ProxyHandler({}))
        with self._server() as url:
            for view, title in dashboard.VIEWS:
                with self.subTest(view=view), opener.open(url + "/" + view) as response:
                    html = response.read().decode()
                    self.assertIn(escape(title), html)
                    self.assertIn("1 owned assignments", html)
                    self.assertIn(
                        "default-src 'none'",
                        response.headers["Content-Security-Policy"],
                    )
            with opener.open(url + "/routing?request=" + row.request_id) as response:
                self.assertIn("synthetic-external-placement", response.read().decode())
            for request, status in (
                (HTTPRequest(url, headers={"Host": "example.org"}), 403),
                (HTTPRequest(url, headers={"Origin": "https://example.org"}), 403),
                (HTTPRequest(url, data=b""), 501),
                (HTTPRequest(url + "/execution?start=%3Cscript%3E"), 400),
            ):
                with self.assertRaises(HTTPError) as failure:
                    opener.open(request)
                self.assertEqual(failure.exception.code, status)
