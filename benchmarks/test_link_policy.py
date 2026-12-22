"""Audit conditional model calls, impostor targets, and robust price comparisons."""

import asyncio
import unittest
from unittest.mock import AsyncMock

import link_records as records
import link_score as score
import numpy as np
import price_windows
from check import HERE, digest

from examples.selective_links import selective


class SelectiveLinks(unittest.TestCase):
    def test_exact_threshold_skips_second_worker(self):
        for size in (36, 48):
            first = np.eye(48, size)
            first[36:] = 0
            encode = AsyncMock(side_effect=[first])
            out = asyncio.run(selective(encode, float("inf")))
            encode.assert_awaited_once_with("embed_code")
            self.assertFalse(out["escalated"])
            self.assertEqual(len(out["links"]), 36)
            self.assertEqual(out["review"], list(range(36, 48)))

    def test_conflict_requires_abstention(self):
        primary = np.eye(48)
        primary[35:] = 0
        secondary = np.eye(48)
        secondary[[2, 5]] = secondary[[5, 2]]
        encode = AsyncMock(side_effect=[primary, secondary])
        out = asyncio.run(selective(encode, float("inf")))
        self.assertTrue(out["escalated"])
        self.assertEqual(out["primary"], 35)
        self.assertEqual(out["conflicts"], [2, 5])
        self.assertEqual(len(out["links"]), 33)
        self.assertEqual(
            [x.args[0] for x in encode.await_args_list], ["embed_code", "embed"]
        )

    def test_deadline_and_failure_never_return_first_result(self):
        expired = AsyncMock()
        with self.assertRaises(TimeoutError):
            asyncio.run(selective(expired, 0))
        expired.assert_not_awaited()
        encode = AsyncMock(side_effect=[np.zeros((48, 36)), RuntimeError()])
        with self.assertRaises(RuntimeError):
            asyncio.run(selective(encode, float("inf")))
        self.assertEqual(encode.await_count, 2)
        with self.assertRaises(ValueError):
            asyncio.run(selective(AsyncMock(return_value=np.eye(47)), float("inf")))

    def test_impostor_and_ordinary_error(self):
        key = [None] * 12 + list(range(36))
        data = score.evaluate(key, 48, [(0, 47), (12, 0), (13, 2)])
        self.assertEqual(data[3]["correct"], 1)
        self.assertEqual(data[3]["wrong_on_missing"], 1)
        self.assertEqual(data[3]["utility"], -19)
        for link in ([(-1, 5)], [(0, 1), (3, 1)], [(True, 2)], [(1, 48)]):
            with self.assertRaises(ValueError):
                score.evaluate(key, 48, link)

    def test_scoped_diagnostic(self):
        rows = list(records.records())
        self.assertEqual(len(rows), 90)
        self.assertEqual(len({r.scope.dataset for r in rows}), 6)
        self.assertEqual(len({r.scope.partition for r in rows}), 18)
        self.assertEqual(sum(r.scope.channel == "joint" for r in rows), 72)
        for r in rows:
            self.assertTrue(
                {"no_independent_evaluation", "not_mcp"} <= set(r.blockers())
            )
            self.assertEqual(r.cases, 48)

    def test_reject_changed_receipt(self):
        pin = records.read(records.PLAN)
        for mutation in (
            lambda g: g["runs"]["adaptive"]["encoders"]["embed_code"].update(calls=5),
            lambda g: g["runs"]["adaptive"].update(wall=400),
            lambda g: g["quality"]["adaptive"].update(accepted=49),
            lambda g: g["against"]["consensus"].update(avoided=-1),
            lambda g: g.update(escalated=not g["escalated"]),
        ):
            data = records.read(records.REPORT)
            mutation(data["tracks"]["decoys"]["groups"]["docx"])
            with self.assertRaises(ValueError):
                records.audit(data, pin)
        data = records.read(records.REPORT)
        data["lock"]["events"]["worker"] += 1
        with self.assertRaises(ValueError):
            records.audit(data, pin)

    def test_price_cli_on_all_conditions(self):
        data = price_windows.load("price-adaptive.json")
        self.assertEqual(data["selection"], records.SHA)
        self.assertEqual(data["adapter"], digest(HERE / "price_windows.py"))
        self.assertFalse(data["promotion"])
        self.assertEqual(set(data["views"]), {"complete", "missing", "decoys"})
        rows = list(records.records())
        for track, report in data["views"].items():
            scope = [
                r
                for r in rows
                if r.scope.channel == "joint"
                and r.scope.domain == "conditional-" + track
            ]
            self.assertEqual(len(scope), 24)
            price_windows.check(report, scope, "adaptive")
            with self.assertRaises(ValueError):
                price_windows.check(
                    {**report, "strictly_better": {"minimum": -1, "maximum": 12}},
                    scope,
                    "adaptive",
                )

    def test_cascade_stress_is_separate(self):
        data = price_windows.load("price-cascade.json")
        self.assertEqual(data["adapter"], digest(HERE / "price_windows.py"))
        self.assertEqual(data["selection"], price_windows.COHORT)
        self.assertEqual(data["wheel"], price_windows.SHA)
        for name, weak, strong in (("complete", 3, 3), ("stress", 2, 1)):
            view = data["views"][name]
            self.assertEqual(len(view["origins"]), 3)
            self.assertEqual(view["no_worse"], {"minimum": 0, "maximum": weak})
            self.assertEqual(view["strictly_better"], {"minimum": 0, "maximum": strong})
            self.assertTrue(
                all(len(item["controls"]) == 5 for item in view["origins"].values())
            )
        self.assertEqual(
            sum(
                "precision" in v["blockers"]
                for v in data["views"]["stress"]["origins"].values()
            ),
            2,
        )
