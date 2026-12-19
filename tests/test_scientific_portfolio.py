import csv
import io
import json
import unittest
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

from model_pool_mcp.compute.dashboard import _portfolio_page
from model_pool_mcp.compute.ledger import Ledger
from model_pool_mcp.compute.portfolio import export_portfolio_csv
from scripts.scientific_portfolio import STRATEGIES, TRACES, manifest, run


class ScientificPortfolio(unittest.TestCase):
    def test_seeded_replay_reconciles_every_strategy_and_never_invents_output(self):
        workload = manifest()
        self.assertEqual(workload, manifest())
        self.assertEqual(len({task.seed for task in workload}), 100)
        self.assertEqual(
            Counter(task.family for task in workload),
            {
                "monte-carlo": 25,
                "tensor": 25,
                "bayesian": 25,
                "rendering": 25,
            },
        )
        expected = {task.id for task in workload}
        with TemporaryDirectory() as home:
            root = Path(home)
            (root / "tensor-compute.json").write_text(
                json.dumps(
                    {
                        "validation_passed": True,
                        "median_compute_ms": 4,
                    }
                )
            )
            study = run(root, 5808, 17000)
            for trace, case in study["traces"].items():
                for strategy, result in case["strategies"].items():
                    with self.subTest(trace=trace, strategy=strategy):
                        self.assertEqual(set(result["tasks"]), expected)
                        self.assertIsNone(result["full_makespan_ms"])
                        self.assertEqual(result["scientifically_validated"], 0)
                        self.assertFalse(any(result["policy_violations"].values()))
                        if strategy.startswith(("colab-", "kaggle-")):
                            self.assertEqual(result["idle_remote_ms"], 0)
            study_id = uuid4().hex
            study["study_id"] = study_id
            Ledger(root).save_portfolio(study_id, study)
            reopened = Ledger(root)
            saved = reopened.portfolio(study_id)
            csv_rows = list(csv.DictReader(io.StringIO(export_portfolio_csv(saved))))
            self.assertEqual(len(csv_rows), 100 * len(TRACES) * len(STRATEGIES))
            self.assertTrue(all(row["study"] == study_id for row in csv_rows))
            html = _portfolio_page(
                reopened.portfolios(),
                saved,
                {"trace": "regular", "strategy": "automatic", "task": "tensor-01"},
            )
            self.assertIn("Cumulative simulated task completions", html)
            self.assertIn("synthetic-rectangular-chain-v1", html)
            self.assertIn("Scientific result", html)
            self.assertIn("unobserved", html)
