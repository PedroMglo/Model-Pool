"""An inaccessible live task must not be credited with generated observations."""

import json
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from unittest.mock import Mock

from activity_cut import CONTEXT, HORIZON, normalize, score
from activity_rehearsal import CUT, generate
from check import HERE, LOCK, digest


class Activity(unittest.TestCase):
    def test_calendar_boundary(self):
        history = list(generate(False))
        first = CUT - timedelta(days=CONTEXT - 1)
        values = normalize(history, first, CONTEXT)
        self.assertEqual(len(values), 5)
        self.assertEqual(values["1:pushes"], [0] * 512)
        self.assertEqual(values["3:prs_opened"].count(None), 1)
        for last in (
            history[0],
            next(generate(True)),
            {**history[-1], "y": -1},
            {**history[-1], "y": False},
            {**history[-1], "repo_id": 100},
        ):
            with self.assertRaises(ValueError):
                normalize([*history[:-1], last], first, CONTEXT)

    def test_tampering_blocks_target_access(self):
        with tempfile.TemporaryDirectory() as work:
            folder = Path(work)
            plan = folder / "plan.json"
            predictions = folder / "predictions.jsonl"
            sealed = folder / "sealed.json"
            plan.write_text("{}")
            predictions.write_text("[]")
            sealed.write_text(
                json.dumps({p.name: digest(p) for p in (plan, predictions)})
            )
            receipt = digest(sealed)
            predictions.write_text("[1]")
            future = Mock()
            with self.assertRaisesRegex(ValueError, "Seal"):
                score(folder, receipt, future)
            future.assert_not_called()

    def test_rehearsal(self):
        trial = json.loads((HERE / "results/activity-rehearsal.json").read_text())
        self.assertEqual(trial["pin"]["protocol"], LOCK)
        self.assertEqual(trial["pin"]["adapter"], digest(HERE / "activity_cut.py"))
        self.assertEqual(trial["rehearsal"], digest(HERE / "activity_rehearsal.py"))
        self.assertEqual(trial["invalid_receipt_reads"], 0)
        self.assertEqual(trial["pin"]["horizon"], HORIZON)
        self.assertEqual(trial["universe"], 5)
        for k in ("new_series", "history_gaps", "future_gaps"):
            self.assertEqual(trial[k], 1)
        self.assertEqual(trial["scored"], 3)
        self.assertEqual(trial["methods"]["zero"]["mae"], 2.25)
        # 512 % 7 = 1. Restarting the generated cycle at the boundary
        # shifts it by one day. Each nonconstant series has six unit
        # errors and one error of six. Repo 1 also has a zero-error series.
        self.assertAlmostEqual(trial["methods"]["week"]["mae"], (6 / 7 + 12 / 7) / 2)
        self.assertEqual(trial["methods"]["week"]["peak_mae"], 0)
        self.assertEqual(trial["methods"]["week"]["mae_repositories"], 2)
