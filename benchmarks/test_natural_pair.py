"""Audit public aggregates without opening the private data or starting models."""

import unittest
from collections import Counter
from unittest.mock import patch

import natural_records as study
from additional_records import RESULTS, read
from check import HERE, LOCK, digest
from readiness import bilingual_audits

from examples.integer_review import plain_value, review


class NaturalRequests(unittest.TestCase):
    def test_audit_pairs_require_the_same_study(self):
        source = next(study.experiments("ner-pair", *study.load("ner-pair")))

        def variant(**kwargs):
            return source.model_copy(
                update={"scope": source.scope.model_copy(update=kwargs)}
            )

        translated = variant(language="pt-PT")
        self.assertEqual(bilingual_audits([source, translated]), {})
        with patch.object(study.Experiment, "blockers", return_value=[]):
            for other in (
                variant(language="en-pt"),
                variant(language="pt", channel="analyze"),
                variant(language="pt", origin="other"),
                translated.model_copy(update={"engine": "0" * 64}),
            ):
                self.assertEqual(bilingual_audits([source, other]), {})
            self.assertEqual(
                bilingual_audits([source, translated, translated]),
                {"extract_entities": {"crossner"}},
            )

    def test_population(self):
        rows = list(study.records())
        self.assertEqual(len({r.key for r in rows}), 80)
        self.assertEqual(
            Counter((r.scope.capability, r.scope.language) for r in rows),
            {
                (cap, lang): n
                for cap, n in [("align", 24), ("extract_entities", 16)]
                for lang in ("pt", "en")
            },
        )
        self.assertEqual(sum(r.decisions.unambiguous for r in rows), 84)
        for r in rows:
            self.assertEqual(r.decisions.traced, r.cases)
            self.assertEqual(r.decisions.selection, 1)
            self.assertIn("no_independent_evaluation", r.blockers())
            if r.scope.capability == "extract_entities":
                self.assertIsNone(r.decisions.precision)

    def test_repeated_inputs_and_results(self):
        for kind in ("ner", "line"):
            before, a = study.load(kind + "-pair")
            after, b = study.load(kind + "-replay")
            for k in (
                "policy",
                "case_seconds",
                "sample",
                "prompts",
                "models",
                "hardware",
            ):
                self.assertEqual(before[k], after[k])
            self.assertNotEqual(before["wheel"], after["wheel"])
            for left, right in zip(a["groups"], b["groups"], strict=True):
                self.assertEqual(left["key"], right["key"])
                self.assertEqual(left["quality"], right["quality"])
                for x, y in zip(
                    left.get("runs", [left]), right.get("runs", [right]), strict=True
                ):
                    self.assertEqual(x["structured"], y["structured"])
                    self.assertTrue(y["language"])
                    if kind == "ner":
                        self.assertEqual(y["visible_offsets"], y["mentions"])
                    else:
                        self.assertTrue(y["announced"])

    def test_reject_incomplete_or_duplicate_groups(self):
        pin, data = study.load("ner-pair")
        groups = data["groups"]
        for wrong in (groups[:-1], groups + [groups[0]]):
            with self.assertRaises(ValueError):
                list(study.experiments("ner-pair", pin, {**data, "groups": wrong}))

    def test_reject_wrong_denominator_and_trace(self):
        for name in ("line-pair", "ner-pair"):
            pin, data = study.load(name)
            group = data["groups"][0]
            group["quality"]["targets"] += 1
            with self.assertRaises(ValueError):
                list(study.experiments(name, pin, data))
            group["quality"]["targets"] -= 1
            group.get("runs", [group])[0]["trace"] = ""
            with self.assertRaises(ValueError):
                list(study.experiments(name, pin, data))

    def test_changed_targets(self):
        _, data = study.load("line-replay")
        totals = Counter()
        for g in data["groups"]:
            _, track, arm, language = g["key"]
            if track == "changed" and language == "pt":
                self.assertEqual(g["quality"]["correct"], g["filtered"]["correct"])
                self.assertEqual(g["filtered"]["accepted"], g["filtered"]["correct"])
                totals[arm] += g["quality"]["wrong_on_missing"]
        self.assertEqual(
            totals, {"e5-small": 15, "paraphrase-minilm": 15, "consensus": 13}
        )


class NumberReview(unittest.TestCase):
    def test_ambiguous_values(self):
        self.assertEqual(plain_value("Quantidade 50."), 50)
        for value in (
            "1,5",
            "5.5",
            "-3",
            "12/05",
            "10 ou 12",
            "001",
            "B52",
            "12km",
            "dez",
        ):
            self.assertIsNone(plain_value(value))

    def test_partial_review_and_distinct_pairs(self):
        left, right = ["20 a", "three", "6"], ["3", "19", "6"]
        self.assertEqual(
            review(left, right, [(0, 1), (1, 0), (2, 2)]),
            {"kept": [[1, 0], [2, 2]], "conflicts": [[0, 1]], "checked": 2},
        )
        for links in (
            [(0, 1), (0, 2)],
            [(1, 0), (2, 0)],
            [(False, 1)],
            [(1, -1)],
            [(3, 1)],
        ):
            with self.assertRaises(ValueError):
                review(left, right, links)

    def test_no_transfer(self):
        plan = HERE / "integer-transfer-plan.json"
        report = RESULTS / "integer-transfer.json"
        self.assertEqual(
            digest(plan),
            "4ac78d2f6fae3a161072ab2223a6e67abe0624a024048a4569c898330527110a",
        )
        self.assertEqual(
            digest(report),
            "7b11413e2a01864feb8083715c8e6f156b13ea145773917446e01eb55f574767",
        )
        pin, data = read(plan), read(report)
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["adapter"], digest(HERE / "integer_transfer.py"))
        self.assertEqual(
            pin["helper"], digest(HERE.parent / "examples/integer_review.py")
        )
        self.assertEqual(pin["first_plan"], study.PINS["line-pair"][0])
        self.assertEqual(pin["baseline"], digest(RESULTS / "eac.json"))
        self.assertEqual(data["plan"], digest(plan))
        self.assertIs(data["promotion"], False)
        losses = set()
        for source, methods in data["groups"].items():
            for method, r in methods.items():
                self.assertEqual(r["avoided"], 0)
                self.assertEqual(
                    r["before"]["correct"] - r["after"]["correct"], r["lost"]
                )
                if r["lost"]:
                    losses.add((source, method))
        self.assertEqual(
            losses, {("forms", "dual_cosine"), ("forms", "paraphrase-minilm")}
        )
