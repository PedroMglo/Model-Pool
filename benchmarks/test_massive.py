"""Protocol and open-set accounting without the raw corpus or local models."""

import json
import unittest

from check import HERE, LOCK, digest
from massive import LOCALES, OPTIONS, PLAN, SHA
from massive_score import best, proposals, summarize


class IntentAudit(unittest.TestCase):
    def test_population(self):
        plan = json.loads(PLAN.read_text())
        self.assertEqual(plan["lock"], LOCK)
        self.assertEqual(plan["sha256"], SHA)
        self.assertEqual(plan["locale"], LOCALES)
        self.assertEqual(plan["options"], [[k, v] for k, v in OPTIONS.items()])
        for name, sha in plan["helpers"].items():
            self.assertEqual(digest(HERE / name), sha)
        counts = plan["test"]
        self.assertEqual(sum(counts[k] for k in OPTIONS), 640)
        self.assertEqual(sum(counts.values()), 702)

    def test_abstain_and_disagreement(self):
        row = {"classify_intent": [0], "classify": [1]}
        self.assertIsNone(best([0.6, 0.6]))
        a = proposals(row, [1.0, 0.0], [0.0, 1.0])
        self.assertEqual(a["intent_e5"], 0)
        self.assertEqual(a["topic"], 1)
        for key in ("agree", "mean", "unanimous", "intent_mini"):
            self.assertIsNone(a[key])
        row["classify_intent"] = [None]
        b = proposals(row, [1.0, 0.0], [1.0, 0.0])
        self.assertEqual(b["agree"], 0)
        self.assertIsNone(b["unanimous"])
        self.assertIsNone(proposals(row, None, [1.0, 0.0])["mean"])

    def test_no_credit_for_rejecting_outside(self):
        metrics = summarize([(1, None, None), (1, 0, None)])
        self.assertIsNone(metrics["precision"])
        self.assertEqual(metrics["correct"], 0)
        metrics = summarize([(1, None, 2), (1, 0, 0), (1, 1, None)])
        self.assertEqual(metrics["outside_accepted"], 1)
        self.assertEqual(metrics["precision"], 0.5)
        self.assertEqual(metrics["in_scope_recall"], 0.5)
        self.assertEqual(metrics["coverage"], 2 / 3)
        self.assertIsNone(metrics["precision_interval"])

    def test_scored_intent(self):
        data = json.loads((HERE / "results/massive.json").read_text())
        self.assertEqual(data["receipt"], json.loads(PLAN.read_text()))
        for lang, direct, mean, both in [
            ("pt", (22, 40), 337, (18, 21)),
            ("en", (18, 26), 342, (17, 18)),
        ]:
            group = data["results"][lang]
            self.assertEqual(group["outside"], 62)
            self.assertLess(group["max_case"], data["receipt"]["case_seconds"])
            methods = group["methods"]
            self.assertEqual(len(methods), 9)
            for name, (correct, accepted) in [
                ("intent", direct),
                ("unanimous", both),
                ("mean", (mean, 702)),
            ]:
                row = methods[name]
                self.assertEqual(row["correct"], correct)
                self.assertEqual(row["accepted"], accepted)
                self.assertAlmostEqual(row["coverage"], accepted / 702)
                self.assertAlmostEqual(row["precision"], correct / accepted)
                self.assertAlmostEqual(row["in_scope_recall"], correct / 640)
            for cap, cost in group["costs"].items():
                n = 702 if cap in ("classify", "classify_intent") else 88
                self.assertEqual(cost["traced"], n)
                self.assertEqual(cost["selected"], n)
                self.assertEqual(cost["failures"], 0)
                if n == 702:
                    self.assertEqual(cost["ask"], 44)
                    self.assertEqual(cost["cli"], 44)
            for name, row in group["correct_per_case_delta"].items():
                first, second = name.split("-")
                self.assertEqual(
                    row["improved"] - row["worse"],
                    methods[first]["correct"] - methods[second]["correct"],
                )

    def test_examples_are_distinct_from_the_first_scenarios(self):
        from intent_examples import LABELS, choose

        self.assertTrue(LABELS.keys().isdisjoint(OPTIONS))
        pin = json.loads((HERE / "intent-examples-plan.json").read_text())
        for k, v in pin["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        self.assertEqual(pin["groups"]["pt"]["test"], pin["groups"]["en"]["test"])
        self.assertNotIn("news_query", LABELS)
        self.assertEqual(pin["groups"]["pt"]["cases"], 682)
        a = [0.6] * 16 + [0.59] * 16
        b = [0.1] * 16 + [0.9] * 16
        self.assertIsNone(choose(a, a, b)["both"])
        self.assertIsNone(choose(a, b, b)["three"])
        self.assertEqual(choose(a, a, a)["three"], 0)
        self.assertIsNone(choose(a, a, a)["margin"])
        self.assertEqual(choose(b, b, b)["margin"], 1)

    def test_examples_transfer(self):
        plan = json.loads((HERE / "intent-examples-plan.json").read_text())
        data = json.loads((HERE / "results/intent-examples.json").read_text())
        self.assertEqual(data["receipt"], plan)
        self.assertEqual(data["scorer"], digest(HERE / "intent_examples_score.py"))
        for lang, n, e5, mini, mean, margin in [
            ("pt", 678, 409, 388, 406, (53, 56, 0)),
            ("en", 682, 407, 424, 430, (120, 149, 21)),
        ]:
            group = data["results"][lang]
            self.assertEqual(group["excluded"], 682 - n)
            self.assertEqual(group["outside"], 124)
            methods = group["methods"]
            self.assertEqual(len(methods), 12)
            for name, count in (("e5", e5), ("mini", mini), ("mean", mean)):
                self.assertEqual(methods[name]["correct"], count)
                self.assertEqual(methods[name]["accepted"], n)
            row = methods["margin"]
            self.assertEqual(
                (row["correct"], row["accepted"], row["outside_accepted"]), margin
            )
            self.assertAlmostEqual(row["coverage"], margin[1] / n)
            self.assertAlmostEqual(row["precision"], margin[0] / margin[1])
            for name, delta in group["delta"].items():
                a, b = name.split("-")
                self.assertEqual(
                    delta["improved"] - delta["worse"],
                    methods[a]["correct"] - methods[b]["correct"],
                )
            for cost in group["costs"].values():
                self.assertEqual(cost["calls"] == 1, cost["steady_p50"] is None)
                self.assertEqual(cost["calls"], cost["traced"])
                self.assertEqual(cost["cli"], 1)

    def test_one_label_batch_has_no_warm_sample(self):
        from intent_examples_score import batch_costs

        row = {
            "seconds": 3.0,
            "status": "ok",
            "peak": 12,
            "selected": True,
            "traced": True,
            "loads": 1,
        }
        single = batch_costs([row])
        self.assertIsNone(single["steady_p50"])
        self.assertEqual(single["p95"], 3.0)
        self.assertEqual(batch_costs([row, {**row, "seconds": 2}])["steady_p50"], 2)
