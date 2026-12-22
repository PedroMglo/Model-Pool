"""Audit the request-coverage regression without reading individual receipts."""

import unittest

import compound_trial as trial
from check import HERE, digest
from squad_context import read


class Coverage(unittest.TestCase):
    def setUp(self):
        self.report = read(HERE / "results/compound-review.json")
        self.runs = self.report["runs"]

    def test_receipt_identity(self):
        self.assertEqual(read(trial.PLAN), trial.plan())
        self.assertEqual(self.report["plan"], digest(trial.PLAN))
        self.assertFalse(self.report["promotion"])
        self.assertNotEqual(self.runs["before"]["wheel"], self.runs["after"]["wheel"])
        for side, release in trial.RELEASES.items():
            r = read(HERE / f"results/offline-{release}.json")
            self.assertEqual(
                self.runs[side]["wheel"], r["installation"]["candidate"]["wheel"]
            )
            self.assertEqual(
                r["installation"]["baseline"], r["installation"]["rollback"]
            )
        info = r["cache_seed"]
        self.assertEqual(
            info["receipt"], digest(HERE / "results/offline-rankbound.json")
        )
        self.assertEqual(info["adapter"], digest(HERE / "offline_warm.py"))

    def test_independent_results_and_skips(self):
        self.assertTrue(self.report["passed"])
        for label, run in self.runs.items():
            self.assertEqual(set(run["cases"]), set(trial.CASES))
            self.assertEqual(
                run["passed"], sum(c["passed"] for c in run["cases"].values())
            )
            for name, c in run["cases"].items():
                self.assertEqual(sum(c["status"].values()), c["n"])
                self.assertEqual(c["n"], len(trial.FILES) * 2)
                if label == "after" or name in {"data", "complete", "no_search"}:
                    for key in ("exact", "parity", "preview", "passed"):
                        self.assertEqual(c[key], c["n"])
                    partial = name in trial.PENDING or name == "budget"
                    self.assertEqual(
                        c["status"], {"partial" if partial else "ok": c["n"]}
                    )
                    self.assertEqual(
                        c["strict"], c["n"] if name in trial.PENDING else 0
                    )

    def test_omission_is_not_a_complete_answer(self):
        result = {
            "status": "ok",
            "result": {"words": 1, "lines": 1, "characters": 3},
            "result_evidence": {"count": ["e1"]},
            "evidence": [{"id": "e1", "capability": "count"}],
            "execution": {"models_loaded": 0, "generative_calls": 0, "steps_used": 1},
        }
        self.assertTrue(trial.correct(result, "no_search", "red", "en"))
        self.assertFalse(trial.correct(result, "missing", "red", "en"))
        result.update(
            status="partial", issues=[{"component": "literal", "code": "query"}]
        )
        self.assertTrue(trial.correct(result, "missing", "red", "en"))
        result["evidence"][0]["capability"] = "literal"
        self.assertFalse(trial.correct(result, "missing", "red", "en"))


class IntroductoryClauses(unittest.TestCase):
    def test_pins_and_before_after(self):
        import intro_search as intro

        report = read(HERE / "results/introsearch-review.json")
        self.assertEqual(report["plan"], digest(intro.PLAN))
        self.assertTrue(report["passed"])
        self.assertFalse(report["promotion"])
        self.assertEqual(
            read(HERE / "results/compound-review.json")["runs"]["after"]["wheel"],
            report["runs"]["before"]["wheel"],
        )
        with intro.settings():
            self.assertEqual(intro.plan(), read(intro.PLAN))
            self.assertEqual(trial.expected_goals("list"), ["count"])
        self.assertNotIn("list", trial.CASES)
        self.assertEqual(
            read(HERE / "results/offline-introsearch.json")["installation"][
                "candidate"
            ]["wheel"],
            report["runs"]["after"]["wheel"],
        )

    def test_exclusions_and_active_terms(self):
        import intro_search as intro

        runs = read(HERE / "results/introsearch-review.json")["runs"]
        for side, run in runs.items():
            self.assertEqual(set(run["cases"]), set(intro.CASES))
            self.assertEqual(
                run["passed"], sum(c["passed"] for c in run["cases"].values())
            )
            for name, c in run["cases"].items():
                self.assertEqual(c["n"], len(trial.FILES) * 2)
                if side == "after" or name in trial.CASES or name == "list":
                    self.assertEqual(c["passed"], c["n"])
                if side == "after" and name not in trial.CASES:
                    self.assertEqual(c["status"], {"ok": c["n"]})
        self.assertLess(runs["before"]["passed"], runs["after"]["passed"])
