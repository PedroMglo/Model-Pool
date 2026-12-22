"""PT study checks without installing optional models or accessing the corpus."""

import json
import unittest

import multinerd_pt as corpus
import multinerd_trial as trial
from check import HERE, LOCK, digest
from crossner import dictionary
from multinerd_score import slices


class PortugueseEntities(unittest.TestCase):
    def test_offsets_and_bio(self):
        self.assertEqual(
            corpus.decode(["São", "Paulo", "e", "João", "II"], [5, 6, 0, 2, 2]),
            [(0, 9, "location"), (12, 19, "person")],
        )
        self.assertEqual(
            corpus.decode(["X", "Y"], [3, 6]),
            [(0, 1, "organization"), (2, 3, "location")],
        )
        for tags in ([], [31], [-1], [True]):
            with self.assertRaises(ValueError):
                corpus.decode(["A"], tags)

    def test_dictionary_parity(self):
        terms = {"A": "a", "A B": "b", "A B C": "c", "B C": "d", "C": "e", "Á A": "f"}
        search = corpus.Lexicon(terms)
        for text in ("A B C A Á A", "A B", "A", "Á", "á A B Á A", "B B C A C", "D E F"):
            self.assertEqual(search(text), dictionary(text, terms))

    def test_outcome_by_class(self):
        sentence = trial.combine(
            "O Rui", set(), corpus.Lexicon({"Rui": "person"}), set()
        )
        summary = slices([{**sentence, "gold": {(2, 5, "person")}}])
        self.assertEqual(summary["person"]["model"]["fn"], 1)
        self.assertEqual(summary["person"]["fill"]["tp"], 1)
        self.assertIsNone(summary["organization"]["fill"]["precision"])

    def test_seal(self):
        plan = json.loads(trial.PLAN.read_text())
        files = json.loads(corpus.SPEC.read_text())
        self.assertEqual(files["adapter"], digest(HERE / "multinerd_pt.py"))
        self.assertEqual(files["labels"], list(corpus.LABELS))
        self.assertEqual(plan["files"], digest(corpus.SPEC))
        self.assertEqual(plan["lock"], LOCK)
        self.assertEqual(plan["rules"], digest(HERE / "entity-gaps-plan.json"))
        for k, v in plan["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        self.assertEqual(files["splits"]["test"]["rows"], 17815)
        self.assertEqual(files["splits"]["test"]["previous"], 735)
        self.assertEqual(files["splits"]["test"]["above_limit"], 0)

    def test_scored_transfer(self):
        path = HERE / "results/multinerd-pt.json"
        report = json.loads(path.read_text())
        self.assertEqual(report["plan"], digest(trial.PLAN))
        self.assertEqual(report["scorer"], digest(HERE / "multinerd_score.py"))
        self.assertFalse(report["promotion"])
        self.assertEqual(report["all"]["sentences"], 17815)
        self.assertEqual(report["overlap"]["sentences"], 735)
        main = report["unseen"]
        self.assertEqual(main["sentences"], 17080)
        self.assertLessEqual(report["distinct_unseen"]["sentences"], 17080)
        self.assertEqual(set(report["labels"]), set(corpus.LABELS))
        for name in ("model", "dictionary", "fill", "supported"):
            for field in ("tp", "fp", "fn"):
                self.assertEqual(
                    sum(r[name][field] for r in report["labels"].values()),
                    main[name][field],
                )
        for key in ("all", "unseen", "distinct_unseen", "overlap"):
            group = report[key]
            for name in (
                "model",
                "dictionary",
                "fill",
                "supported",
                "joint",
                "agreement",
            ):
                result = group[name]
                self.assertEqual(result["tp"] + result["fn"], group["targets"])
                self.assertEqual(
                    result["exact"],
                    group["model"]["exact"]
                    + result["gained_exact"]
                    - result["lost_exact"],
                )
                self.assertLessEqual(result["unique"], result["exact"])
                self.assertLessEqual(result["exact"], result["delivered"])
                self.assertLessEqual(result["delivered"], group["sentences"])
        cost = report["cost"]
        self.assertEqual(
            (cost["calls"], cost["batches"], cost["controls"]), (140, 1114, 15)
        )
        self.assertLessEqual(cost["max"], 240)
        self.assertLessEqual(cost["case_max"], 1200)
        self.assertLessEqual(cost["peak_kib"], 5200 * 1024)

    def test_portuguese_queue(self):
        path = HERE / "results/multinerd-pt.json"
        main = json.loads(path.read_text())["unseen"]
        queue = json.loads((HERE / "results/entity-queue-pt.json").read_text())
        self.assertEqual(queue["plan"], digest(HERE / "entity-queue-plan.json"))
        self.assertEqual(queue["source"], digest(path))
        self.assertEqual(queue["language"], "pt")
        self.assertFalse(queue["promotion"])
        section = queue["sections"]["pt"]
        self.assertEqual(section["sentences"], main["sentences"])
        self.assertEqual(
            section["available"],
            main["fill"]["recovered"] + main["fill"]["added_false"],
        )
        self.assertEqual(set(queue["totals"]), {"5", "10", "20"})
        for rate, policies in section["budgets"].items():
            limit = min(section["available"], main["sentences"] * int(rate) // 100)
            self.assertEqual(set(policies), {"source", "supported", "spread"})
            for name, metrics in policies.items():
                self.assertEqual(metrics["proposed"], limit)
                self.assertEqual(metrics["correct"] + metrics["wrong"], limit)
                self.assertLessEqual(metrics["restored"], metrics["perfect_reviewer"])
                self.assertLessEqual(metrics["perfect_reviewer"], metrics["rows"])
                self.assertLessEqual(metrics["rows"], limit)
                self.assertEqual(
                    queue["totals"][rate][name],
                    {k: v for k, v in metrics.items() if k != "order"},
                )
