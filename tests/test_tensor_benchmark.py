from datetime import timedelta
from unittest import TestCase
from uuid import uuid4

from model_pool_mcp.compute.contracts import (
    Receipt,
    Target,
    TensorProbeMeasurement,
    utcnow,
)
from scripts.colab_tensor_fixture import (
    FIXTURE_ID,
    INPUT_SHA256,
    ITERATIONS,
    SIZE,
    WORKLOAD,
)
from scripts.tensor_benchmark import compare

CPU = Target(provider_id="local", plan_id="host", resource_id="cpu", device_kind="cpu")
GPU = Target(
    provider_id="local",
    plan_id="host",
    resource_id="cuda",
    device_kind="gpu",
    hardware="nvidia-geforce-rtx-4060-laptop-gpu",
)
TPU = Target(
    provider_id="google-colab",
    plan_id="free",
    resource_id="tpu-v5e-1",
    device_kind="tpu",
    account_ref="a" * 32,
)


def receipt(target, wall_ms, *, release="confirmed", numpy_version="2.5.5"):
    started = utcnow()
    ended = started + timedelta(milliseconds=wall_ms)
    return Receipt(
        source="provider-pilot" if target.external else "local-worker",
        request_id=uuid4().hex,
        job_id=uuid4().hex,
        attempt_id=uuid4().hex,
        operation_index=0,
        workload=WORKLOAD,
        created_at=started,
        assigned_at=started,
        ended_at=ended,
        released_at=ended if release == "confirmed" else None,
        target=target,
        assignment_id=uuid4().hex,
        owned=True,
        release_status=release,
        state="final",
        outcome="completed",
        elapsed_ms=wall_ms,
        tensor_measurement=TensorProbeMeasurement(
            fixture_id=FIXTURE_ID,
            jax_version="0.11.2",
            jaxlib_version="0.11.2",
            numpy_version=numpy_version,
            precision="fp32-highest",
            input_sha256=INPUT_SHA256,
            size=SIZE,
            initialization_ms=11,
            generation_ms=1,
            input_staging_ms=2,
            compilation_ms=3,
            computation_ms=(1,) * ITERATIONS,
            result_staging_ms=4,
            cases_wall_ms=75,
            validated_cells=17,
            max_absolute_error=0,
        ),
    )


class CompareTensorTest(TestCase):
    def test_p95_compares_fastest_qualified_local_target(self):
        rows = [receipt(CPU, 1000) for _ in range(20)] + [
            receipt(GPU, 500) for _ in range(20)
        ]
        for remote_ms, expected in ((550, False), (400, True)):
            with self.subTest(remote_ms=remote_ms):
                tpu = compare(rows + [receipt(TPU, remote_ms) for _ in range(20)])[-1]
                self.assertEqual(tpu["p95_baseline"], GPU)
                self.assertEqual(tpu["p95_end_to_end_ms"], remote_ms)
                self.assertEqual(tpu["clears_p95_gain_threshold"], expected)

    def test_small_local_arm_or_unconfirmed_release_cannot_qualify(self):
        cpu = [receipt(CPU, 1000) for _ in range(20)]
        remote = [receipt(TPU, 400) for _ in range(19)]
        tpu = compare(cpu + remote + [receipt(TPU, 400, release="unknown")])[-1]
        self.assertEqual(tpu["comparable_samples"], 19)
        self.assertIsNone(tpu["p95_end_to_end_ms"])
        tpu = compare(cpu + [receipt(GPU, 500)] + remote + [receipt(TPU, 400)])[-1]
        self.assertEqual(tpu["screen_baseline"], GPU)
        self.assertIsNone(tpu["p95_baseline"])
        self.assertIsNone(tpu["clears_p95_gain_threshold"])
        tpu = compare(
            cpu
            + [receipt(GPU, 500, numpy_version="2.4.0")]
            + remote
            + [receipt(TPU, 400)]
        )[-1]
        self.assertEqual(tpu["screen_baseline"], CPU)
        self.assertIsNone(tpu["p95_baseline"])

    def test_mixed_versions_and_duplicate_receipts_are_rejected_for_comparison(self):
        row = receipt(TPU, 400)
        with self.assertRaisesRegex(ValueError, "only once"):
            compare([row, row])
        (summary,) = compare([row, receipt(TPU, 400, numpy_version="2.4.0")])
        self.assertIsNone(summary["median_end_to_end_ms"])
        self.assertEqual(summary["comparable_samples"], 0)
