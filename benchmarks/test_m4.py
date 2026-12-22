"""Reconcile the larger M4 partitions with no access to benchmark cases."""

import json
import unittest

from check import HERE, LOCK, digest
from m4_seasonal import naive2


class M4(unittest.TestCase):
    def test_reference(self):
        for p, h in ((4, 8), (12, 18)):
            self.assertEqual(naive2([4] * 80, p, h), [4] * h)
            self.assertEqual(naive2([1, 2, 3], p, h), [3] * h)
            cycle = list(range(4, p + 4))
            for shift in range(p):
                history = (cycle * 11)[: 10 * p + shift]
                forecast = naive2(history, p, h)
                for i, value in enumerate(forecast):
                    self.assertAlmostEqual(value, cycle[(shift + i) % p])

    def audit(self, frequency):
        source = HERE / "results" / f"q04-{frequency}.json"
        data = json.loads(source.read_text())
        spec = json.loads((HERE / "m4-files.json").read_text())["archives"][frequency]
        pin = data["receipt"]
        n = spec["count"]
        self.assertEqual(data["count"], n)
        self.assertEqual(data["points"], n * spec["horizon"])
        self.assertLessEqual(data["covered"], data["points"])
        self.assertEqual(data["parity"], n // 100)
        self.assertEqual(data["traces"], n + 4 * data["parity"])
        self.assertEqual(data["models_loaded"] + data["generative_calls"], 0)
        self.assertEqual(pin["lock"], LOCK)
        self.assertEqual(pin["inventory"], digest(HERE / "m4-files.json"))
        self.assertLess(data["seconds"]["total"]["max"], pin["case_seconds"])
        adapter = "m4_yearly.py" if frequency == "yearly" else "m4_seasonal.py"
        self.assertEqual(pin["adapter"], digest(HERE / adapter))
        for name, checksum in pin["helpers"].items():
            self.assertEqual(checksum, digest(HERE / name))
        base = data["metrics"]["last" if frequency == "yearly" else "naive2"]
        self.assertEqual(base["owa"], 1.0)
        for row in data["metrics"].values():
            self.assertEqual(
                row["cases"],
                row["rolling_mae_wins"] + row["rolling_mae_losses"] + row["ties"],
            )
            self.assertLessEqual(row["cases"], n)
            if row["cases"] == n:
                self.assertAlmostEqual(
                    row["owa"],
                    (row["smape"] / base["smape"] + row["mase"] / base["mase"]) / 2,
                )
        return data

    def test_yearly(self):
        data = self.audit("yearly")
        self.assertEqual(
            data["receipt"]["prior"], digest(HERE / "results/q04-daily.json")
        )
        self.assertEqual(sum(data["methods"].values()), 23000)
        self.assertEqual(data["metrics"]["recent_mean"]["cases"], 8906)

    def test_quarterly(self):
        self.audit("quarterly")

    def test_monthly(self):
        data = self.audit("monthly")
        self.assertEqual(data["metrics"]["seasonal_level"]["cases"], 47992)

    def test_reconciled_horizons(self):
        audit = json.loads((HERE / "results/q04-reconcile.json").read_text())
        self.assertEqual(audit["adapter"], digest(HERE / "m4_reconcile.py"))
        self.assertEqual(audit["inventory"], digest(HERE / "m4-files.json"))
        self.assertEqual(audit["protocol"], LOCK)
        groups = audit["groups"]
        self.assertEqual(sum(r["series"] for r in groups.values()), 99586)
        self.assertEqual(sum(r["points"] for r in groups.values()), 1257845)
        self.assertEqual(sum(r["verified_metrics"] for r in groups.values()), 58)
        for freq, group in groups.items():
            source = HERE / f"results/q04-{freq}.json"
            self.assertEqual(group["source"], digest(source))
            report = json.loads(source.read_text())
            n = report["count"]
            self.assertEqual(sum(group["over_naive2"].values()), n)
            self.assertEqual(len(report["metrics"]), group["verified_metrics"])
            self.assertEqual(
                group["partial_controls"],
                {
                    k: v["cases"]
                    for k, v in report["metrics"].items()
                    if v.get("cases", n) != n
                },
            )
            for mode, counts in group["bands"].items():
                expected = report["covered"]
                if isinstance(expected, dict):
                    expected = expected[mode]
                self.assertEqual(sum(c["covered"] for c in counts), expected)
                self.assertEqual(n * len(counts), group["points"])
                for i, row in enumerate(counts, 1):
                    self.assertEqual(row["lead"], i)
                    self.assertGreaterEqual(row["mean_scaled_width"], 0)
                    self.assertEqual(row["covered"] + row["below"] + row["above"], n)

    def test_inclusive_bands_and_error_units(self):
        from collections import Counter

        from m4_reconcile import add_band, errors

        row = Counter()
        for v in [1, 2, 4, 5]:
            add_band([row], 2, [v], [(2, 4)])
        self.assertEqual(row, {"below": 1, "covered": 2, "above": 1, "width": 4})
        self.assertEqual(errors([1, 2], [3, 2], 2), (50.0, 0.5))
