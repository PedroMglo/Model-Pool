import csv
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from pydantic import ValidationError

from model_pool_mcp.compute.contracts import (
    LOCAL_CPU,
    SLAB_CHECKPOINTS,
    SLAB_FIXTURE,
    Receipt,
    SlabMeasurement,
    Workload,
    utcnow,
)
from model_pool_mcp.compute.dashboard import render
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.reports import report
from model_pool_mcp.compute.scientific import export_slab, slab_result


def fixture(counts=(34, 353, 3778, 36651, 368546)):
    return SlabMeasurement(
        seed=18,
        numpy_version="2.5.5",
        checkpoints=[
            {"samples": samples, "transmitted": transmitted}
            for samples, transmitted in zip(SLAB_CHECKPOINTS, counts, strict=True)
        ],
        sample_compute_ms=10,
    )


def receipt_for(measurement):
    observed = utcnow()
    return Receipt(
        source="local-worker",
        request_id=uuid4().hex,
        job_id=uuid4().hex,
        attempt_id=uuid4().hex,
        operation_index=0,
        workload=Workload(
            capability="monte-carlo",
            workload_class=SLAB_FIXTURE,
            size=SLAB_CHECKPOINTS[-1],
            visibility="synthetic",
            unit="items",
        ),
        target=LOCAL_CPU,
        assignment_id=uuid4().hex,
        assigned_at=observed,
        owned=True,
        state="final",
        outcome="completed" if measurement.passed else "failed",
        created_at=observed,
        ended_at=observed,
        released_at=observed,
        release_status="confirmed",
        slab_measurement=measurement,
    )


class ScientificResults(unittest.TestCase):
    def test_persisted_counts_match_chart_json_and_csv_after_reopening(self):
        receipt = receipt_for(fixture())
        with TemporaryDirectory() as home:
            path = Path(home)
            self.assertTrue(Ledger(path).save(receipt))
            reopened = Ledger(path)
            attempt, _ = reopened.attempt(receipt.attempt_id)
            params = {"attempt": attempt.attempt_id, "source": "local-worker"}
            data = report(reopened, params)
            result = data["benchmark_results"][attempt.attempt_id]
            self.assertEqual(result, slab_result(attempt))
            self.assertEqual(result, json.loads(export_slab(attempt, "json")[0]))
            rows = list(csv.DictReader(io.StringIO(export_slab(attempt, "csv")[0])))
            html = render(data, "execution", params)
            exported_plot = export_slab(attempt, "svg")[0]
            self.assertIn(exported_plot, html)
            self.assertIn("368546/1000000", exported_plot)
            self.assertIn("0.367879441", exported_plot)
            for row, point in zip(rows, result["convergence"], strict=True):
                self.assertEqual(int(row["transmitted"]), point["transmitted"])
                self.assertEqual(float(row["lower"]), point["lower"])
                self.assertEqual(float(row["upper"]), point["upper"])
                self.assertIn(f"{point['estimate']:.9f}", html)
            self.assertLess(
                result["reference"]["value"], result["convergence"][2]["lower"]
            )
            self.assertTrue(result["validation"]["passed"])
            self.assertEqual(
                report(reopened, {"source": "synthetic"})["benchmark_results"], {}
            )

    def test_invalid_counts_and_misattributed_measurements_are_rejected(self):
        with self.assertRaises(ValidationError):
            fixture((34, 33, 1000, 10000, 100000))
        with self.assertRaises(ValidationError):
            Receipt.model_validate(
                {**receipt_for(fixture()).model_dump(), "source": "synthetic"}
            )

    def test_failed_validation_preserves_the_measured_output(self):
        receipt = receipt_for(fixture((0, 0, 0, 0, 0)))
        self.assertEqual(receipt.outcome, "failed")
        result = slab_result(receipt)
        self.assertFalse(result["validation"]["passed"])
        self.assertEqual(result["convergence"][-1]["transmitted"], 0)
        self.assertGreater(result["convergence"][-1]["upper"], 0)
