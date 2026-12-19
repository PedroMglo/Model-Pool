import unittest
from asyncio import CancelledError
from datetime import timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

from test_compute import MockProvider, fixture

from model_pool_mcp.compute import lifecycle
from model_pool_mcp.compute.contracts import utcnow
from model_pool_mcp.compute.dashboard import render
from model_pool_mcp.compute.leases import LeaseJob, LeasePolicy, choose_reuse
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.reports import report
from model_pool_mcp.compute.routing import decide


class LeaseStudyTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.ledger = Ledger(Path(directory.name))
        self.now = utcnow()
        self.workload, cpu, gpu, placement = fixture(self.now)
        gpu = gpu.model_copy(
            update={
                "implementation": gpu.implementation.model_copy(
                    update={"revision": "v1"}
                ),
                "observation": gpu.observation.model_copy(
                    update={"observed_at": self.now - timedelta(seconds=1)}
                ),
            }
        )
        self.decision = decide(self.workload, (cpu, gpu), placement)
        self.option = self.decision.selection
        self.policy = LeasePolicy(
            target=self.option.target,
            implementation=self.option.implementation,
            observed_at=self.now - timedelta(seconds=1),
            valid_until=self.now + timedelta(seconds=15),
            max_lease_ms=8000,
            cleanup_ms=500,
            batch=True,
            remaining_covered_microusd=0,
            max_microusd_per_second=0,
        )

    def job(self, **updates):
        return LeaseJob(
            **{
                "job_id": uuid4().hex,
                "workload": self.workload,
                "option": self.option,
                "ready_at": self.now,
                "deadline": self.now + timedelta(seconds=6),
                "warm_ms": 100,
                **updates,
            }
        )

    def choose(self, jobs=(), policy=None, **updates):
        return choose_reuse(
            policy or self.policy,
            **{
                "assigned_at": self.now - timedelta(seconds=2),
                "completed_at": self.now,
                "now": self.now,
                "jobs": jobs,
                **updates,
            },
        )

    def exercise(self, provider, ready=(), persist=lambda _: None):
        return lifecycle.exercise(
            self.ledger,
            self.decision,
            self.workload,
            provider,
            persist,
            lease_policy=self.policy,
            ready=ready,
        )

    def test_decision_selects_ready_admitted_exact_tuple(self):
        early = self.job(deadline=self.now + timedelta(seconds=1))
        late = self.job()
        self.assertEqual(self.choose((late, early)).successor_job_id, early.job_id)
        different = self.option.implementation.model_copy(update={"revision": "v2"})
        for option in (
            self.option.model_copy(update={"implementation": different}),
            self.option.model_copy(update={"reasons": ("insufficient-headroom",)}),
            self.option.model_copy(
                update={
                    "target": self.option.target.model_copy(
                        update={"account_ref": "b" * 32}
                    )
                }
            ),
        ):
            job = self.job(option=option)
            self.assertEqual(self.choose((job,)).reason, "successor-incompatible")
        self.assertEqual(self.choose().mode, "ephemeral")
        future = self.job(ready_at=self.now + timedelta(seconds=1))
        self.assertEqual(self.choose((future,)).mode, "ephemeral")
        self.assertEqual(
            self.choose((self.job(warm_ms=600),)).reason, "reuse-no-latency-benefit"
        )
        too_late = self.job(deadline=self.now + timedelta(milliseconds=50))
        self.assertEqual(self.choose((too_late,)).reason, "successor-deadline-or-quota")
        without_quota = self.option.model_copy(
            update={"fixture_quota_remaining_seconds": None}
        )
        self.assertEqual(
            self.choose((self.job(option=without_quota),)).reason,
            "external-lease-evidence-missing",
        )
        for blocker in (
            "unresolved-release",
            "device-suspended",
            "device-contended",
            "cancelled",
        ):
            self.assertEqual(self.choose((early,), blockers=(blocker,)).reason, blocker)

    def test_idle_uses_fixed_expiry_and_covered_budget(self):
        with self.assertRaises(ValueError):
            LeasePolicy.model_validate({**self.policy.model_dump(), "max_idle_ms": 500})
        modal = self.option.target.model_copy(
            update={"provider_id": "modal", "plan_id": "starter"}
        )
        policy = LeasePolicy.model_validate(
            {
                **self.policy.model_dump(),
                "target": modal,
                "max_idle_ms": 500,
                "max_microusd_per_second": 10,
                "remaining_covered_microusd": 10,
            }
        )
        option = self.option.model_copy(update={"target": modal})
        forecast = self.job(
            option=option, ready_at=self.now + timedelta(milliseconds=200)
        )
        hold = self.choose(policy=policy, warm_candidate=forecast)
        self.assertEqual(
            (hold.mode, hold.idle_until), ("adaptive-warm", forecast.ready_at)
        )
        self.assertEqual(
            (hold.estimated_saved_ms, hold.estimated_reserve_microusd), (200, 8)
        )
        too_expensive = policy.model_copy(update={"remaining_covered_microusd": 7})
        self.assertEqual(
            self.choose(policy=too_expensive, warm_candidate=forecast).reason,
            "covered-budget-insufficient",
        )
        unknown = policy.model_copy(update={"remaining_covered_microusd": None})
        self.assertEqual(self.choose(policy=unknown).reason, "unknown-lease-cost")
        stale = policy.model_copy(update={"valid_until": self.now})
        self.assertEqual(self.choose(policy=stale).reason, "stale-lease-evidence")
        arrived = self.job(option=option)
        self.assertEqual(
            self.choose(
                (arrived,),
                policy,
                now=self.now + timedelta(milliseconds=200),
                after_idle=True,
            ).successor_job_id,
            arrived.job_id,
        )
        self.assertEqual(
            self.choose(
                policy=policy,
                now=self.now + timedelta(milliseconds=500),
                after_idle=True,
            ).reason,
            "idle-expired",
        )

    def test_ready_batch_records_separate_tasks_and_one_allocation(self):
        provider = MockProvider()
        results = []
        first = lifecycle.BatchTask(self.job(), uuid4().hex, 0, results.append)
        second = lifecycle.BatchTask(self.job(), first.request_id, 1, results.append)
        row = self.exercise(provider, (first, second), results.append)
        self.assertEqual(
            provider.calls, ["allocate", "execute", "execute", "execute", "release"]
        )
        self.assertEqual(len(results), 3)
        self.assertEqual(row.release_status, "confirmed")
        self.assertFalse(self.ledger.save(row))
        child = row.lease_tasks[0]
        data = report(self.ledger, {"job": child.job_id})
        self.assertEqual(data["matched"], 1)
        summary = data["resource_usage"][0]
        self.assertEqual(
            [
                summary[key]
                for key in ("requests", "operations", "attempts", "allocation_requests")
            ],
            [2, 3, 3, 1],
        )
        self.assertAlmostEqual(
            summary["confirmed_allocated_accelerator_hours"],
            (row.released_at - row.assigned_at).total_seconds() / 3600,
        )
        html = render(data, "lifecycle", {"job": child.job_id})
        self.assertIn("ready-successor-benefit", html)
        self.assertIn("no-eligible-ready-work", html)
        self.assertIn(child.attempt_id, html)

    def test_failed_successor_releases_and_skips_rest(self):
        for exception, outcome in (
            (OSError(), "failed"),
            (CancelledError(), "cancelled"),
            (TimeoutError(), "timeout"),
        ):
            with self.subTest(outcome=outcome):
                provider = MockProvider()

                def stop(_, exception=exception):
                    raise exception

                first = lifecycle.BatchTask(
                    self.job(deadline=self.now + timedelta(seconds=3)),
                    uuid4().hex,
                    0,
                    stop,
                )
                second = lifecycle.BatchTask(self.job(), uuid4().hex, 0, self.fail)
                row = self.exercise(provider, (first, second))
                self.assertEqual(
                    (row.outcome, row.release_status), ("completed", "confirmed")
                )
                self.assertEqual([task.outcome for task in row.lease_tasks], [outcome])
                self.assertEqual(
                    provider.calls, ["allocate", "execute", "execute", "release"]
                )

    def test_restart_reconciles_pending_batch_without_repeating_work(self):
        class SimulatedProcessLoss(BaseException):
            pass

        provider = MockProvider()
        task = lifecycle.BatchTask(self.job(), uuid4().hex, 0, lambda _: None)
        save = self.ledger.save

        def save_until_second_submission(row, **kwargs):
            if (
                row.lease_tasks
                and row.lease_tasks[0].outcome is None
                and row.state == "running"
            ):
                save(row, **kwargs)
                raise SimulatedProcessLoss
            if row.lease_tasks:
                raise SimulatedProcessLoss
            return save(row, **kwargs)

        with (
            patch.object(self.ledger, "save", side_effect=save_until_second_submission),
            patch.object(lifecycle, "_release", side_effect=SimulatedProcessLoss),
            self.assertRaises(SimulatedProcessLoss),
        ):
            self.exercise(provider, (task,))
        self.assertEqual(provider.calls, ["allocate", "execute"])
        restarted = Ledger(self.ledger.directory.parent)
        with self.assertRaises(RuntimeError):
            lifecycle.exercise(
                restarted, self.decision, self.workload, provider, lambda _: None
            )
        (recovered,) = lifecycle.reconcile(restarted, self.option.target, provider)
        self.assertEqual(
            (recovered.outcome, recovered.release_status), ("completed", "confirmed")
        )
        self.assertEqual(recovered.lease_tasks[0].outcome, "interrupted")
        self.assertEqual(
            lifecycle.reconcile(restarted, self.option.target, provider), []
        )
        self.assertEqual(provider.calls, ["allocate", "execute", "release"])

    def test_interruption_persists_successor_status_and_release(self):
        class FixtureStopped(BaseException):
            pass

        def stop(_):
            raise FixtureStopped

        provider = MockProvider()
        task = lifecycle.BatchTask(self.job(), uuid4().hex, 0, stop)
        with self.assertRaises(FixtureStopped):
            self.exercise(provider, (task,))
        (row,) = report(self.ledger, {})["receipts"]
        self.assertEqual(row["lease_tasks"][0]["outcome"], "interrupted")
        self.assertEqual(row["lease_decisions"][-1]["reason"], "successor-interrupted")
        self.assertEqual(row["release_status"], "confirmed")
        self.assertEqual(provider.calls, ["allocate", "execute", "execute", "release"])


if __name__ == "__main__":
    unittest.main()
