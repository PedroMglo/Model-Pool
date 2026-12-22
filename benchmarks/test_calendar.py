"""Regression checks for the separation between long-history candidates and teams."""

import unittest
from random import Random

import calendar_audit as audit
import calendar_replay as replay
import calendar_switch as s
from additional_records import seasonal_pairs
from check import HERE, LOCK, digest


class CalendarAlternatives(unittest.TestCase):
    def test_calendar_skips_incomplete_year(self):
        for p in (4, 12):
            values = list(range(18 * p + p // 2))
            expected = [i + 9 * p for i in range(p // 2)]
            self.assertEqual(replay.paths(values, p)[replay.LONG], expected)
            values[: p // 2] = [1e8] * (p // 2)
            self.assertEqual(replay.paths(values, p)[replay.LONG], expected)

    def test_ties_keep_first(self):
        prefix = [1.0] * 216
        points, use = s.select(prefix, 12)
        self.assertFalse(use)
        self.assertEqual(points["pair"], points["switch"])
        self.assertEqual(
            replay.predict(prefix, 12)[1:], (("last", "last"), ("last", "last"))
        )
        with self.assertRaises(ValueError):
            s.select(prefix[1:], 12)

    def test_reconstruct_real_engine(self):
        rng = Random(55)
        for p in (4, 12):
            context = [rng.randrange(100) for _ in range(18 * p)]
            target = [rng.randrange(100) for _ in range(p // 2)]
            methods, used = s.select(context, p)
            for relative, name in ((True, "monthly"), (False, "rain-1922")):
                record = [
                    used,
                    *[s.loss(target, methods[k], relative) for k in s.METHODS],
                ]
                audit.audit_one((name, p, context, target, record))
                record[-1] += 0.5
                with self.assertRaises(ValueError):
                    audit.audit_one((name, p, context, target, record))

    def test_metrics_and_population(self):
        self.assertEqual(s.loss([0, 5], [0, 0], True), 100)
        self.assertEqual(s.loss([0, 5], [0, 0], False), 2.5)
        with self.assertRaises(ValueError):
            s.loss([1, 2], [1], True)
        rows = list(seasonal_pairs("climate"))
        self.assertEqual(len({x.key for x in rows}), 18 * 16)
        self.assertTrue(all(x.scope.split == "diagnostic" for x in rows))
        self.assertEqual(
            sum(r.cases for r in rows if r.scope.channel == "analyze"), 1440
        )

    def test_design(self):
        plan = replay.read(s.PLAN)
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(plan["prior"], digest(HERE / "results/calendar.json"))
        for k, sha in plan["helpers"].items():
            self.assertEqual(sha, digest(HERE / k))
        data = replay.read(audit.RESULT)
        self.assertEqual(data["receipt"]["plan"], digest(s.PLAN))
        self.assertEqual(len(data["cohorts"]), 8)
        self.assertFalse(data["promotion"])
        for name, group in data["cohorts"].items():
            counts = data["receipt"]["counts"][name]
            self.assertEqual(counts["all"] - counts["short"], group["series"])
            self.assertEqual(
                group["beats_both"],
                group["error"]["switch"]
                < min(group["error"][k] for k in ("pair", "single")),
            )

    def test_comparisons_follow_engine_counts(self):
        data = replay.read(audit.RESULT)
        report = replay.read(HERE / "results/calendar-audit.json")
        controls = replay.read(HERE / "results/calendar-controls.json")
        for doc, name in [(report, "calendar_audit"), (controls, "calendar_controls")]:
            self.assertEqual(doc["script"], digest(HERE / (name + ".py")))
            self.assertEqual(doc["study"], digest(audit.RESULT))
            self.assertFalse(doc["promotion"])
        for name, sha in controls["helpers"].items():
            self.assertEqual(sha, digest(HERE / name))
        for key, row in report["choices"].items():
            prior = data["cohorts"][key]
            self.assertEqual(row["issues"], prior["issues"])
            self.assertEqual(
                row["paired"], row["better"] + row["worse"] + row.get("tied", 0)
            )
            if key in s.PERIODS:
                group = controls["results"][key]
                self.assertEqual(set(group), {"rolling", "phase", "naive2", "single"})
                for result in group.values():
                    savings = result["pair_savings"]
                    self.assertEqual(savings["units"], row["issues"])
                    self.assertAlmostEqual(
                        result["smape"] - prior["error"]["pair"], savings["delta"]
                    )
                reference = group["single"]["pair_savings"]
                self.assertEqual(row["better"], reference["improved"])
                self.assertEqual(row["worse"], reference["worse"])
