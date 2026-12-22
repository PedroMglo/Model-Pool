"""Regression checks for the optional consumer review and sealed R02 attribution."""

import json
import unittest
from unittest.mock import patch

import additional_records as records
import entity_gaps as gaps
from check import HERE, digest
from entity_validation_score import METHODS, evaluate, verify_row

from examples.entity_review import review, supported_terms


class EntityReview(unittest.TestCase):
    def test_validation_is_not_independent(self):
        data = json.loads((HERE / "results/entity-validation.json").read_text())
        self.assertEqual(data["all"]["sentences"], 2121)
        self.assertEqual(data["overlap"]["sentences"], 45)
        self.assertEqual(data["unseen"]["sentences"], 2076)
        self.assertEqual(data["cost"]["controls"], 18)
        self.assertEqual(data["cost"]["calls"], 28)
        rows = list(records.validation_entities())
        self.assertEqual(len(rows), 30)
        direct = [r for r in rows if r.scope.channel == "analyze"]
        self.assertEqual(sum(r.cases for r in direct), 2076)
        for r in rows:
            self.assertIn("no_independent_evaluation", r.blockers())
            self.assertEqual(r.scope.split, "dev")
        for r in direct:
            self.assertEqual(r.decisions.selection, 1)
            self.assertEqual(r.decisions.traced, r.cases)
            self.assertEqual(
                r.decisions.correct, data["domains"][r.scope.domain]["model"]["exact"]
            )
            self.assertLess(r.decisions.precision, 0.98)

    def test_missing_domain_answers_fail_closed(self):
        original = records.read

        def altered(path):
            d = original(path)
            if path.name == "entity-validation.json":
                d["domains"]["music"]["model"]["tp"] -= 1
            return d

        with (
            patch.object(records, "read", altered),
            self.assertRaisesRegex(ValueError, "Entity validation totals"),
        ):
            list(records.validation_entities())

    def test_exact_class_and_limits(self):
        primary = {
            (0, 3, "person"),
            (4, 9, "place"),
            (10, 14, "name"),
            (10, 14, "person"),
        }
        dictionary = [
            (0, 3, "person"),
            (4, 9, "org"),
            (10, 14, "name"),
            (15, 18, "name"),
        ]
        groups = review("Ana Porto Maia Lua", primary, dictionary, set())
        self.assertEqual(groups["agreement"], dictionary[:1])
        self.assertEqual(groups["conflict"], dictionary[1:3])
        self.assertEqual(groups["other_gap"], dictionary[3:])

    def test_source_repetitions_do_not_confirm_terms(self):
        entries = [(0, 3, "person")]
        row = ("Ana viu", entries, entries)
        other = ("Ana fez", entries, entries)
        self.assertFalse(supported_terms([row, row]))
        self.assertEqual(supported_terms([row, other]), {("Ana", "person")})
        for contrary in (("Ana lê", entries, []), ("Ana Ltd", [], [(0, 3, "org")])):
            self.assertFalse(supported_terms([row, other, contrary]))

    def test_gaps_preserve_model(self):
        item = (0, 3, "x")
        model = {item}
        proposed = {(0, 2, "x"), (3, 5, "x"), (6, 7, "y")}
        choices, _ = gaps.decisions("abcde f", model, proposed, {("de", "x")})
        self.assertEqual(choices["fill"], {item, (3, 5, "x"), (6, 7, "y")})
        self.assertEqual(choices["supported"], {item, (3, 5, "x")})
        self.assertFalse(choices["agreement"])
        self.assertEqual(model, {item})

    def test_malformed_intervals(self):
        for spans in (
            [(True, 2, "x")],
            [(0, 3, "x")],
            [(1, 1, "x")],
            [(0, 1, "")],
            [(0, 2, "x"), (1, 2, "y")],
        ):
            with self.assertRaises(ValueError):
                review("ab", [], spans, set())

    def test_no_credit_for_empty_and_no_silent_drift(self):
        empty = {k: [] for k in METHODS}
        empty["groups"] = review("ab", [], [], set())
        row = verify_row(empty, "ab", set(), {"x": "x"})
        summary = evaluate([{**row, "gold": set()}])
        for k in METHODS:
            self.assertEqual(summary[k]["exact"], 0)
            self.assertIsNone(summary[k]["precision"])
        empty["fill"] = [[0, 2, "y"]]
        with self.assertRaisesRegex(ValueError, "Decision drift"):
            verify_row(empty, "ab", set(), {"x": "x"})

    def test_replay_boundaries(self):
        data = json.loads((HERE / "results/entity-gaps.json").read_text())
        self.assertEqual(data["plan"], digest(gaps.PLAN))
        self.assertEqual(gaps.plan(), json.loads(gaps.PLAN.read_text()))
        self.assertFalse(data["promotion"])
        self.assertEqual(data["all"]["sentences"], 2506)
        self.assertEqual(data["unseen"]["sentences"], 2498)
        for r in [data["unseen"], *data["domains"].values()]:
            for k in METHODS:
                v = r[k]
                self.assertEqual(v["tp"] + v["fn"], r["targets"])
                self.assertEqual(v["tp"], r["model"]["tp"] + v["recovered"] - v["lost"])
                self.assertEqual(
                    v["fp"], r["model"]["fp"] + v["added_false"] - v["removed_false"]
                )
            self.assertEqual(r["fill"]["lost"], 0)
            self.assertEqual(r["fill"]["removed_false"], 0)
            self.assertEqual(r["agreement"]["fp"], r["proposals"]["agreement"]["wrong"])
