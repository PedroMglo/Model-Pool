"""Audit only aggregate results and the integrity of the fixed question study."""

import json
import unittest

from additional_records import bilingual_questions
from belebele_score import block, classify, summarize
from check import HERE, LOCK, digest


def read(name):
    return json.loads((HERE / name).read_text())


class ParallelQuestions(unittest.TestCase):
    def test_loss_counts_actions_once(self):
        left = ["a", "b", "c", "d", "e"]
        right = ["a", "b", "c", "d", "x"]
        stats, correct, wrong = classify(left, right, [[0, 0], [1, 2], [4, 4]])
        self.assertEqual(correct, {"a"})
        self.assertEqual(wrong, {("b", "c"), ("e", "x")})
        self.assertEqual(stats["on_missing"], 1)
        self.assertEqual(stats["loss"], 22)
        self.assertEqual(stats["missed"], 2)
        self.assertEqual(classify(left, right, [])[0]["loss"], 4)
        self.assertEqual(classify(left, ["x", "y"], [])[0]["loss"], 0)
        for links in ([[0, 0], [1, 0]], [[1, 0], [1, 2]], [[-1, 0]], [[0, 5]]):
            with self.assertRaises(ValueError):
                classify(left, right, links)

    def test_guards_cannot_add_links(self):
        records = {
            k: {"links": [], "seconds": 0} for k in read("belebele-plan.json")["arms"]
        }
        for added in ([[0, 0]], [[0, 1]]):
            records["margin"]["links"] = added
            with self.assertRaisesRegex(ValueError, "introduced links"):
                block(["a", "b"], ["a", "b"], records)

    def test_grouped_transfer(self):
        plan = read("belebele-plan.json")
        data = read("results/belebele.json")
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(plan["adapter"], digest(HERE / "belebele.py"))
        self.assertEqual(data["plan"], digest(HERE / "belebele-plan.json"))
        for k, v in plan["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        self.assertEqual((plan["groups"], plan["questions"]), (488, 900))
        self.assertEqual(
            plan["isolation"],
            {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
        )
        self.assertEqual(len(plan["arms"]), 10)
        self.assertEqual(len(data["elapsed"]), 8)
        self.assertTrue(all(0 < s < plan["case_seconds"] for s in data["elapsed"]))
        for view, (sources, available) in {
            "complete": (900, 900),
            "partial": (412, 208),
            "disjoint": (412, 0),
        }.items():
            result = data["results"][view]
            self.assertEqual(summarize(result["blocks"]), result)
            methods = result["methods"]
            self.assertEqual(sorted(methods), sorted(plan["arms"]))
            for arm, r in methods.items():
                self.assertEqual((r["sources"], r["available"]), (sources, available))
                self.assertEqual(
                    r["missed"], available - r["accepted"] + r["on_missing"]
                )
                self.assertEqual(r["loss"], 10 * r["wrong"] + r["missed"])
                self.assertEqual(r["wrong"] + r["correct"], r["accepted"])
                self.assertEqual(r["coverage"], r["accepted"] / sources)
                self.assertEqual(
                    r["precision"],
                    r["correct"] / r["accepted"] if r["accepted"] else None,
                )
                if view == "disjoint":
                    self.assertIsNone(r["recall"])
                    self.assertEqual(r["on_missing"], r["accepted"])
                if arm == "lexical":
                    self.assertEqual(
                        r["steps"] + r["loads"] + r["controls"] + r["parity"], 0
                    )
                    continue
                self.assertEqual(r["controls"], 32 if arm == "margin" else 8)
                self.assertEqual(
                    r["parity"], 3 if view == "complete" or arm == "margin" else 0
                )
                self.assertEqual(r["mismatch"], 0)
                self.assertEqual(r["failed"], 0)
                cfg = plan["configurations"][arm]["policy"]
                self.assertLessEqual(r["peak"], cfg["max_mib"] * 1024)
                self.assertLessEqual(r["p95"], cfg["max_seconds"])
                for b in result["blocks"]:
                    z = b["methods"][arm]
                    self.assertIn(z["loads"], [2, 4])
                    self.assertEqual(
                        z["steps"], z["loads"] * ((z["sources"] + 15) // 16) + 1
                    )
                    self.assertLessEqual(z["steps"], cfg["max_steps"])
            for arm, c in result["margin_vs"].items():
                m = methods["margin"]
                r = methods[arm]
                self.assertEqual(c["saved"], r["loss"] - m["loss"])
                self.assertEqual(c["gained"] - c["lost"], m["correct"] - r["correct"])
                self.assertEqual(
                    c["added_errors"] - c["removed_errors"], m["wrong"] - r["wrong"]
                )
                self.assertEqual(c["common_errors"] + c["added_errors"], m["wrong"])
                if arm in ("guarded", "adaptive"):
                    self.assertEqual(c["gained"] + c["added_errors"], 0)
        self.assertEqual(
            sum(
                r["cold"]
                for group in data["results"].values()
                for r in group["methods"].values()
            ),
            plan["jobs"],
        )

    def test_ledger_keeps_views_dependent(self):
        rows = list(bilingual_questions())
        self.assertEqual(len(rows), 30)
        self.assertEqual(len({r.key for r in rows}), 30)
        self.assertEqual(len({r.scope.dataset for r in rows}), 1)
        self.assertEqual(len({r.scope.partition for r in rows}), 3)
        primary = [r for r in rows if r.scope.split == "evaluation"]
        self.assertEqual(len(primary), 10)
        self.assertEqual({r.scope.eligible for r in primary}, {412})
        for row in rows:
            self.assertTrue(row.blockers())
            if row.scope.channel == "analyze":
                self.assertIsNone(row.decisions.leaks)
                self.assertIsNone(row.decisions.selection)
                self.assertEqual(row.decisions.traced, row.cases)
            else:
                self.assertEqual(row.configuration, "lexical")
                self.assertIsNone(row.decisions)

    def test_sensitivity_to_unrelated_lists(self):
        import alignment_shift as shift

        data = read("results/alignment-shift.json")
        self.assertEqual(data, shift.report())
        for campaign, origins in data["groups"].items():
            self.assertEqual(len(origins), 1 if campaign == "belebele" else 3)
            for results in origins.values():
                for stats in results.values():
                    if stats.get("error"):
                        continue
                    p, d = stats["partial"], stats["disjoint"]
                    self.assertEqual(d["available"], 0)
                    self.assertEqual(d["accepted"], d["errors"])
                    for percent, s in stats["scenarios"].items():
                        q = int(percent)
                        self.assertFalse(s["both"] and q == 100)
                        if q == 100:
                            self.assertEqual(
                                s["precision"], 0 if d["accepted"] else None
                            )
                            continue
                        accepted = True
                        for metric in ("precision_boundary", "saving_boundary"):
                            limit = stats[metric]
                            if limit is None:
                                accepted = False
                                continue
                            left = q * limit["denominator"]
                            right = 100 * limit["numerator"]
                            passed = (
                                left <= right if limit["inclusive"] else left < right
                            )
                            accepted &= passed
                        self.assertEqual(s["both"], accepted)
                        self.assertEqual(
                            s["both"],
                            bool(
                                s["precision"]
                                and s["precision"] >= 0.98
                                and s["saving_per_source"] > 0
                            ),
                        )
                        if not q:
                            self.assertEqual(s["coverage"], p["accepted"] / p["n"])

    def test_unequal_list_sizes_and_exact_precision_boundary(self):
        from alignment_shift import evaluate

        p = {
            "sources": 200,
            "available": 120,
            "accepted": 100,
            "correct": 98,
            "wrong": 2,
            "on_missing": 1,
            "failed": 0,
            "loss": 41,
        }
        d = {
            "sources": 10,
            "available": 0,
            "accepted": 1,
            "correct": 0,
            "wrong": 1,
            "on_missing": 1,
            "failed": 0,
            "loss": 10,
        }
        result = evaluate(p, d)
        self.assertEqual(result["precision_boundary"]["numerator"], 0)
        self.assertTrue(result["scenarios"]["0"]["both"])
        self.assertFalse(result["scenarios"]["1"]["both"])
        self.assertAlmostEqual(result["scenarios"]["50"]["precision"], 98 / 120)
        self.assertAlmostEqual(result["scenarios"]["50"]["coverage"], 0.3)
        self.assertFalse(result["saving_boundary"]["inclusive"])
        self.assertEqual(evaluate({**p, "failed": 1}, d), {"error": "incomplete"})
        with self.assertRaises(ValueError):
            evaluate({**p, "loss": 42}, d)
        with self.assertRaises(ValueError):
            evaluate(p, p)
