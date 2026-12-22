"""Audit whole-list evidence, marginal changes and price sweeps without weights."""

import unittest
from copy import deepcopy

import field_costs
import whole_score as s
from check import HERE, LOCK, digest

b, t = s.b, s.t


class Whole(unittest.TestCase):
    def test_orders_do_not_change_evidence(self):
        keys = [list(range(52)), list(range(51))]
        orig = None
        for k in range(3):
            a, z = [
                t.order(3, "partial", side, len(ids), k)
                for side, ids in enumerate(keys)
            ]
            self.assertEqual(sorted(a), keys[0])
            self.assertEqual(sorted(z), keys[1])
            i, j = a.index(14), z.index(42)
            row = {
                "links": [[i, j]],
                "fields": [[4 * i + x, 4 * j + 3 - x] for x in range(4)],
            }
            mapped = s.undo(3, "partial", keys, k, row)
            if orig is None:
                orig = mapped
            self.assertEqual(mapped, orig)
            self.assertEqual(mapped[0], {(14, 42)})
            for broken in (
                {"fields": row["fields"][:-1]},
                {"links": [[52, 0]]},
                {"fields": row["fields"] * 2},
            ):
                with self.assertRaises(ValueError):
                    s.undo(3, "partial", keys, k, {**row, **broken})

    def test_marginal_change(self):
        diff = s.difference(
            {
                "s": ({"loss": 11}, {"a", "b"}, {("x", "y")}),
                "t": ({"loss": 12}, {"a", "c"}, {("x", "z")}),
            },
            "s",
            "t",
        )
        self.assertEqual(
            diff,
            {
                "saved": -1,
                "lost": 1,
                "recovered": 1,
                "prevented": 1,
                "introduced": 1,
                "shared_correct": 1,
                "shared_errors": 0,
            },
        )

    def test_receipt(self):
        plan = b.read(t.PLAN)
        report = b.read(HERE / "results/whole.json")
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(plan["adapter"], digest(HERE / "whole_trial.py"))
        self.assertEqual(plan["reference"], digest(t.OLD))
        self.assertEqual(plan["tasks"], [list(x) for x in t.TASKS])
        self.assertEqual(report["plan"], digest(t.PLAN))
        self.assertEqual(report["scorer"], digest(HERE / "whole_score.py"))
        for k, v in plan["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        for view, rows in report["blocks"].items():
            self.assertEqual(len(rows), b.BLOCKS)
            result = report["results"][view]
            self.assertEqual(s.summarize(rows), result)
            cost = result["observed"]
            self.assertEqual(cost["order_runs"], 16)
            self.assertEqual(cost["controls"], 88)
            self.assertEqual(cost["calls"], 56)
            self.assertEqual(cost["parity"], 3 if view == "partial" else 0)
            for info in result["methods"].values():
                self.assertEqual(info["sources"], 412)
                self.assertEqual(info["available"], 208 if view == "partial" else 0)
                self.assertEqual(info["accepted"], info["correct"] + info["wrong"])
                self.assertEqual(
                    info["available"],
                    info["missed"] + info["accepted"] - info["on_missing"],
                )
                self.assertEqual(info["loss"], 10 * info["wrong"] + info["missed"])
                self.assertLessEqual(info["max_steps"], plan["max_steps_per_method"])
            for name in s.SOLOS:
                m = result["methods"]
                d = result["deltas"][name]
                self.assertEqual(m[name]["loss"] - m[s.PRIMARY]["loss"], d["saved"])
                self.assertEqual(
                    m[name]["correct"] + d["recovered"] - d["lost"],
                    m[s.PRIMARY]["correct"],
                )
                self.assertEqual(
                    m[name]["wrong"] + d["introduced"] - d["prevented"],
                    m[s.PRIMARY]["wrong"],
                )
        self.assertEqual(report["gates"], s.gates(report["results"]))
        for key in ("changed_records", "changed_fields"):
            fake = deepcopy(report["results"])
            fake["disjoint"]["observed"][key] = 1
            self.assertFalse(s.gates(fake)["stable"])

    def test_prior_price_sensitivity(self):
        data = field_costs.score()
        self.assertEqual(data, b.read(HERE / "results/field-costs.json"))
        for row in data["results"]["disjoint"]:
            self.assertEqual(row["best"], ["defer"])
        costs = {row["price"]: row["loss"] for row in data["results"]["partial"]}
        self.assertEqual(costs[2.5]["solo/e5-small"], costs[2.5]["team/e5-small"])
        self.assertLess(costs[1]["solo/e5-small"], costs[1]["team/e5-small"])
        self.assertGreater(costs[10]["solo/e5-small"], costs[10]["team/e5-small"])
