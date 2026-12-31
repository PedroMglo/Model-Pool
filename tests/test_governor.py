import os
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from model_pool_mcp.contracts import PoolError
from model_pool_mcp.governor import (
    CONTABO,
    FEDORA,
    HostSample,
    ProtectionState,
    WorkloadEnvelope,
    predict,
    reserve_worker,
)


class HostGovernorTest(TestCase):
    def setUp(self):
        self.sample = HostSample(10, 50, 1, 12000, 4350, 4350, (1, 2, 3), 50000)
        self.work = WorkloadEnvelope(15, 1000, 100)
        self.protection = ProtectionState(10, True, 0, 0, 0, 0, 0, 0)

    def evaluate(self, *, sample=None, workload=None, protection=None, now=11):
        return predict(
            CONTABO,
            sample or self.sample,
            workload or self.work,
            protection=protection or self.protection,
            now=now,
        )

    def test_projected_growth_and_activation_thresholds(self):
        self.assertTrue(self.evaluate().admitted)
        self.assertTrue(self.evaluate().warning)
        growth = replace(self.protection, rising_ram_mib=300)
        self.assertEqual(self.evaluate(protection=growth).reason, "host-ram-reserve")
        forecast = replace(self.protection, pending_cpu_pct=10, margin_cpu_pct=5)
        self.assertEqual(self.evaluate(protection=forecast).reason, "projected-cpu")
        self.assertEqual(
            self.evaluate(
                sample=replace(self.sample, effective_available_mib=900)
            ).reason,
            "cgroup-memory",
        )

    def test_ttl_pressure_and_operational_gates(self):
        for sample, reason in (
            (replace(self.sample, steal_pct=5), "cpu-steal"),
            (replace(self.sample, pressure_pct=(0, 0, 10)), "pressure"),
            (replace(self.sample, staging_available_mib=30 * 1024), "staging-space"),
            (replace(self.sample, sampled_at=12), "host-evidence-unavailable"),
        ):
            with self.subTest(reason=reason):
                self.assertEqual(self.evaluate(sample=sample).reason, reason)
        self.assertEqual(self.evaluate(now=20).reason, "host-evidence-unavailable")
        self.assertEqual(
            self.evaluate(protection=replace(self.protection, observed_at=1)).reason,
            "protection-evidence-unavailable",
        )
        self.assertEqual(
            self.evaluate(protection=replace(self.protection, healthy=False)).reason,
            "critical-services",
        )
        self.assertEqual(
            self.evaluate(
                protection=replace(self.protection, recovered_seconds=149)
            ).reason,
            "recovery-hysteresis",
        )
        self.assertTrue(
            self.evaluate(
                protection=replace(self.protection, recovered_seconds=150)
            ).admitted
        )
        self.assertEqual(
            predict(CONTABO, self.sample, None, now=11).reason, "workload-unprofiled"
        )

    def test_fedora_uses_available_capacity_with_independent_policy(self):
        sample = replace(
            self.sample,
            cpu_pct=79,
            host_available_mib=1700,
            effective_available_mib=1500,
            staging_available_mib=500,
        )
        self.assertTrue(predict(FEDORA, sample, self.work, now=11).admitted)
        self.assertEqual(self.evaluate(sample=sample).reason, "host-ram-reserve")

    def test_running_worker_keeps_host_reservation_after_parent_closes(self):
        with TemporaryDirectory() as folder:
            lock = Path(folder) / "host.lock"
            lock.touch(mode=0o600)

            def sample_now():
                return replace(self.sample, sampled_at=time.monotonic())

            with reserve_worker(lock, FEDORA, sample_now, self.work) as descriptor:
                # The child represents the executing worker. Its stdin keeps the
                # test deterministic and lets it stop without a signal.
                process = subprocess.Popen(
                    [sys.executable, "-c", "import sys; sys.stdin.read()"],
                    stdin=subprocess.PIPE,
                    pass_fds=(descriptor,),
                )
            try:
                with self.assertRaisesRegex(PoolError, "host reservation"):
                    with reserve_worker(lock, FEDORA, sample_now, self.work):
                        self.fail("admission overlapped worker lifetime")
            finally:
                process.communicate(timeout=5)
            with reserve_worker(lock, FEDORA, sample_now, self.work) as descriptor:
                self.assertEqual(os.fstat(descriptor).st_ino, lock.stat().st_ino)

    def test_invalid_lock_is_refused(self):
        with TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "real").touch(mode=0o600)
            (base / "alias").symlink_to(base / "real")
            with self.assertRaisesRegex(PoolError, "lock is unavailable"):
                with reserve_worker(
                    base / "alias", FEDORA, lambda: self.sample, self.work
                ):
                    self.fail("admitted using symlink")
