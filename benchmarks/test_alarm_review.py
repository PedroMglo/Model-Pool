import json
import unittest
from datetime import datetime, timedelta

from alarm_review import COST, PLAN, SOURCE, cost_seconds, pair, replay
from check import HERE, digest


class AlarmReview(unittest.TestCase):
    def setUp(self):
        self.times = [datetime(2026, 1, 1) + timedelta(minutes=i) for i in range(50)]

    def test_inclusive_clipped_and_repeated(self):
        t = self.times
        windows = [
            (t[0] - timedelta(days=1), t[12]),
            (t[20], t[21]),
            (t[48], t[49] + timedelta(days=1)),
        ]
        first, score = replay(t, windows, [0, 12, 24, 49], 11)
        self.assertEqual(first, [0, None, 60])
        self.assertEqual((score["fp"], score["repeats"]), (1, 1))

    def test_malformed_predictions(self):
        for indices in ([0, 11], [0, 0], [12, 0], [-1], [50], [False], [1.0]):
            with self.subTest(indices=indices), self.assertRaises(ValueError):
                replay(self.times, [], indices, 11)

    def test_pairing(self):
        result = pair([None, None, 5, 0, 5, 1], [None, 1, None, 1, 4, 1])
        self.assertEqual(
            result,
            {
                "both_missed": 1,
                "lost": 1,
                "gained": 1,
                "earlier": 1,
                "later": 1,
                "same": 1,
            },
        )
        with self.assertRaises(ValueError):
            pair([None], [])

    def test_cap_applies_to_each_event(self):
        first = [0, 1800, 7200, None]
        self.assertEqual(cost_seconds(first, 1, 10, 10, False), 36 * 3600)
        self.assertEqual(cost_seconds(first, 1, 10, 10, True), 26 * 3600)
        self.assertEqual(cost_seconds(first, 1, 10, 0, True), 11 * 3600)
        with self.assertRaises(ValueError):
            cost_seconds([-1], 0, 10, 10, True)

    def test_public_reconciliation(self):
        plan = json.loads(PLAN.read_text())
        data = json.loads((HERE / "results/alarm-review.json").read_text())
        self.assertEqual(plan["costs"], digest(COST))
        self.assertEqual(plan["report"], digest(SOURCE))
        self.assertEqual(data["plan"], digest(PLAN))
        self.assertEqual(data["adapter"], digest(HERE / "alarm_review.py"))
        self.assertFalse(data["promotion"])
        group = data["evaluation"]
        parts = list(data["by_directory"].values())
        self.assertEqual((group["series"], group["events"]), (23, 45))
        self.assertEqual(len(group["scenarios"]), 9)
        self.assertEqual(len(parts), 2)
        for k, r in group["online_vs"].items():
            self.assertEqual(sum(r.values()), 45)
            self.assertEqual(
                r["gained"] - r["lost"], group["missed"][k] - group["missed"]["online"]
            )
        for i, s in enumerate(group["scenarios"]):
            for view in ("original", "capped"):
                costs = s[view]["cost"]
                self.assertEqual(
                    s[view]["best"],
                    sorted(k for k, v in costs.items() if v == min(costs.values())),
                )
                for k, v in costs.items():
                    self.assertAlmostEqual(
                        v, sum(p["scenarios"][i][view]["cost"][k] for p in parts)
                    )
                    self.assertLessEqual(
                        s["capped"]["cost"][k], s["original"]["cost"][k]
                    )
                self.assertEqual(costs["silent"], 45 * s["per_missed"])
