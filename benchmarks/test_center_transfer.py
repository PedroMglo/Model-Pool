"""Cross-check the prospective centered comparison without private catalog text."""

import unittest
from collections import Counter

import center_audit as audit
import center_records as records
from check import HERE, digest
from squad_context import read


class CenterTransfer(unittest.TestCase):
    def test_outcome_and_conflicts(self):
        left = ["a", "b", "c", "d"]
        right = ["c", "b", "x", "a"]
        first = audit.outcome(left, right, [(0, 3), (1, 0), (3, 2)])
        second = audit.outcome(left, right, [(2, 0), (1, 3)])
        self.assertEqual(
            first,
            {"correct": {"a"}, "wrong": {"b", "d"}, "missing": {"d"}, "omitted": {"c"}},
        )
        self.assertEqual(
            audit.contrast(first, second),
            {
                "gained": 1,
                "lost": 1,
                "introduced": 1,
                "avoided": 0,
                "shared_wrong_sources": 1,
            },
        )
        for links in (
            [(0, 0), (0, 1)],
            [(0, 0), (1, 0)],
            [(-1, 0)],
            [(1, False)],
            [(0, 4)],
        ):
            with self.assertRaises(ValueError):
                audit.outcome(left, right, links)

    def test_sealed_comparison(self):
        plan = read(records.PLAN)
        report = read(records.OUTPUT)
        check = read(HERE / "results/center-audit.json")
        self.assertEqual(check["plan"], digest(records.PLAN))
        self.assertEqual(check["report"], digest(records.OUTPUT))
        self.assertEqual(check["adapter"], digest(HERE / "center_audit.py"))
        self.assertEqual(check["records_adapter"], digest(HERE / "center_records.py"))
        self.assertEqual(check["primary"], plan["primary"])
        self.assertEqual(plan["primary"], "e5-small-centered")
        self.assertEqual(
            plan["wheel"], read(HERE / "results/delivery-runtimecheck.json")["archive"]
        )
        self.assertFalse(check["promotion"])
        rows = records.records()
        self.assertEqual(check["records"], sorted(r.key for r in rows))
        self.assertEqual(
            Counter(r.scope.channel for r in rows), {"ask": 54, "reference": 6}
        )
        self.assertEqual(
            Counter(r.scope.split for r in rows), {"evaluation": 30, "diagnostic": 30}
        )
        self.assertEqual(report["counts"]["ask"], 108)
        self.assertEqual(report["counts"]["denials"], 324)
        self.assertEqual(report["counts"]["parity"], 24)
        self.assertEqual(set(check["applications"]), set(records.APPS))
        passed = True
        for app in records.APPS:
            for view in ("complete", "partial"):
                group = report["results"][app][view]
                cell = check["applications"][app][view]
                base = group["methods"][records.PRIMARY]
                blockers = group["gates"][records.PRIMARY].copy()
                if base["loss"] >= base["available"]:
                    blockers.append("defer")
                self.assertEqual(cell["blockers"], blockers)
                passed &= not blockers
                self.assertEqual(
                    set(cell["centered_vs"]), set(group["methods"]) - {records.PRIMARY}
                )
                for k, comparison in cell["centered_vs"].items():
                    other = group["methods"][k]
                    self.assertEqual(
                        comparison["gained"] - comparison["lost"],
                        base["correct"] - other["correct"],
                    )
                    self.assertEqual(
                        comparison["introduced"] - comparison["avoided"],
                        base["wrong"] - other["wrong"],
                    )
                    if k in cell["teams"]:
                        self.assertLessEqual(
                            cell["teams"][k]["exclusive_correct"], comparison["lost"]
                        )
                        self.assertEqual(
                            cell["teams"][k]["vs_centered"]["gained"],
                            comparison["lost"],
                        )
        self.assertEqual(check["passed"], passed)
