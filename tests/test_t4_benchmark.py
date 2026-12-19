import contextlib
import io
import json
from unittest import TestCase
from unittest.mock import AsyncMock, patch

from scripts import t4_benchmark


def sample(digest="expected"):
    return {
        "outcome": "completed",
        "held_out_accuracy": 0.98,
        "data_digest": "input",
        "prediction_digest": digest,
        "phases": {"request_to_release_ms": 1000, "computation_ms": 100},
    }


class BenchmarkSweepTest(TestCase):
    def run_sweep(self, *, cpu_sample=None, provider_sample=None, error=None):
        argv = [
            "t4_benchmark",
            "--repeat",
            "1",
            "--live",
            "google-colab",
            "--account",
            "a" * 32,
        ]
        live = AsyncMock(side_effect=error)
        output = io.StringIO()
        with (
            patch("sys.argv", argv),
            patch.object(t4_benchmark, "Ledger") as ledger,
            patch.object(
                t4_benchmark,
                "local_sample",
                side_effect=lambda _: dict(cpu_sample or sample()),
            ),
            patch.object(t4_benchmark, "run_live", live),
            patch.object(t4_benchmark, "provider_sample", return_value=provider_sample),
            contextlib.redirect_stdout(output),
        ):
            ledger.return_value.read.return_value = ([], False)
            code = t4_benchmark.main()
        return code, live.await_count, json.loads(output.getvalue())["sizes"]

    def test_refusal_stops_all_later_sizes(self):
        code, allocations, sizes = self.run_sweep(error=ValueError("not eligible"))
        self.assertEqual((code, allocations), (1, 1))
        self.assertEqual(
            sizes["small"]["providers"]["google-colab"]["samples"][0]["outcome"],
            "refused",
        )
        self.assertEqual(
            sizes["medium"]["providers"]["google-colab"]["observed_samples"], 0
        )

    def test_mismatched_gpu_output_stops_all_later_sizes(self):
        code, allocations, sizes = self.run_sweep(provider_sample=sample("mismatch"))
        self.assertEqual((code, allocations), (1, 1))
        self.assertEqual(
            sizes["small"]["providers"]["google-colab"]["comparable_samples"], 0
        )

    def test_missing_cpu_reference_prevents_all_allocations(self):
        code, allocations, _ = self.run_sweep(cpu_sample={"outcome": "incomplete"})
        self.assertEqual((code, allocations), (1, 0))
