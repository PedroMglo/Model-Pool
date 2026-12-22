"""Distinguish observed transitions from the range allowed by marginal counts."""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from itertools import product
from pathlib import Path
from unittest.mock import patch

from test_qualification import pair

from model_pool_mcp.cli import main
from model_pool_mcp.marginal import OUTCOMES, Transitions, marginal, marginal_report
from model_pool_mcp.qualification import seal


def record(row, outcomes):
    decisions = row.decisions.model_copy(
        update={
            "correct": outcomes.count("correct"),
            "accepted": len(outcomes) - outcomes.count("withheld"),
            "verified": len(outcomes) - outcomes.count("withheld"),
            "unambiguous": len(outcomes),
            "selected_correctly": len(outcomes),
            "traced": len(outcomes),
        }
    )
    return row.model_copy(
        update={
            "scope": row.scope.model_copy(update={"eligible": len(outcomes)}),
            "cases": len(outcomes),
            "decisions": decisions,
        }
    )


def inputs(before, after):
    control, candidate = pair("trial")
    return (
        record(control, before),
        record(candidate, after),
        [
            (seal(str(i)), a, b)
            for i, (a, b) in enumerate(zip(before, after, strict=True))
        ],
    )


class Marginal(unittest.TestCase):
    def setUp(self):
        self.control, self.candidate, self.rows = inputs(
            ["wrong", "correct", "withheld", "withheld", "correct"],
            ["correct", "wrong", "correct", "wrong", "correct"],
        )
        self.table = Transitions.aggregate(self.control, self.candidate, self.rows)

    def test_equal_totals_do_not_imply_equal_decisions(self):
        a, b, rows = inputs(["correct", "wrong"], ["wrong", "correct"])
        unexplained = marginal(a, b, 10)
        self.assertIsNone(unexplained["transitions"])
        self.assertEqual(unexplained["movements"]["correct"]["possible_gained"], [0, 1])
        self.assertIsNone(unexplained["movements"]["correct"]["gained"])
        exact = marginal(a, b, 10, Transitions.aggregate(a, b, rows))
        self.assertEqual(exact["movements"]["correct"]["gained"], 1)
        self.assertEqual(exact["movements"]["correct"]["lost"], 1)
        self.assertEqual(exact["cost"]["savings"], 0)
        self.assertIsNone(exact["cost"]["break_even"])

    def test_transition_order_and_loss(self):
        a, b = self.control, self.candidate
        self.assertEqual(self.table, Transitions.aggregate(a, b, reversed(self.rows)))
        d = marginal(a, b, 10, self.table)
        self.assertEqual(d["cost"]["savings"], -8)
        self.assertEqual(
            d["cost"]["break_even"],
            {"numerator": 2, "denominator": 1, "candidate_cheaper": "below"},
        )
        self.assertEqual(
            marginal(b, a, 10)["cost"]["break_even"]["candidate_cheaper"], "above"
        )
        self.assertEqual(marginal(a, b, 2)["cost"]["savings"], 0)
        self.assertEqual(d["movements"]["correct"]["gained"], 2)
        self.assertEqual(d["movements"]["wrong"]["gained"], 2)
        self.assertEqual(d["movements"]["wrong"]["lost"], 1)
        self.assertNotIn(self.rows[0][0], json.dumps(d))

    def test_bounds_cover_every_two_case_table(self):
        for before in product(OUTCOMES, repeat=2):
            for after in product(OUTCOMES, repeat=2):
                a, b, rows = inputs(before, after)
                d = marginal(a, b, 1, Transitions.aggregate(a, b, rows))
                for outcome in OUTCOMES:
                    movement = d["movements"][outcome]
                    for name in ("gained", "lost"):
                        low, high = movement["possible_" + name]
                        self.assertTrue(low <= movement[name] <= high)
                    self.assertEqual(
                        movement["net"], movement["gained"] - movement["lost"]
                    )

    def test_invalid_pairs_and_unmeasured_cases(self):
        a, b = self.control, self.candidate
        for bad in (
            self.rows[:-1],
            self.rows + [self.rows[0]],
            [*self.rows[:4], self.rows[0]],
            [("not a digest", "wrong", "wrong"), *self.rows[1:]],
            [(seal("x"), "unknown", "wrong"), *self.rows[1:]],
        ):
            with self.assertRaises(ValueError):
                Transitions.aggregate(a, b, bad)
        for obj in (
            b.model_copy(update={"decisions": None}),
            b.model_copy(update={"cases": 4}),
            b.model_copy(
                update={"decisions": b.decisions.model_copy(update={"failures": 1})}
            ),
        ):
            with self.assertRaises(ValueError):
                marginal(a, obj, 10)
        for price in (-1, True, 0.5):
            with self.assertRaises(ValueError):
                marginal(a, b, price)

    def test_receipt_must_match_both_margins_and_orientation(self):
        a, b = self.control, self.candidate
        with self.assertRaises(ValueError):
            marginal(b, a, 10, self.table)
        for counts in (
            ((1, 1, 0), (1, 0, 0), (0, 2, 0)),
            ((2, 1, 0), (1, 0, 0), (0, 1, 0)),
        ):
            with self.assertRaises(ValueError):
                marginal(a, b, 10, self.table.model_copy(update={"counts": counts}))

    def test_offline_cli_and_invalid_table_do_not_disclose_cases(self):
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for row in (self.control, self.candidate, self.table):
                path = Path(folder) / (row.key + ".json")
                path.write_text(row.model_dump_json())
                paths.append(path)
            args = ["model-pool", "qualification", "--marginal", "10", *map(str, paths)]
            with (
                patch.object(sys, "argv", args),
                contextlib.redirect_stdout(io.StringIO()) as out,
            ):
                self.assertEqual(main(), 0)
                data = json.loads(out.getvalue())
                self.assertEqual(data["cost"]["savings"], -8)
                self.assertEqual(data["transitions"]["receipt"], self.table.key)
                self.assertNotIn("ready_for_review", data)
            self.assertIsNone(marginal_report(paths[:2], 1)["transitions"])
            for content in (
                self.table.model_copy(
                    update={"pairing": seal("other")}
                ).model_dump_json(),
                '{"private":"sensitive"}',
                "x" * 4097,
            ):
                paths[-1].write_text(content)
                with (
                    patch.object(sys, "argv", args),
                    contextlib.redirect_stderr(io.StringIO()) as err,
                ):
                    self.assertEqual(main(), 1)
                    self.assertNotIn("sensitive", err.getvalue())
                    self.assertNotIn(folder, err.getvalue())

    def test_selective_policies_match_direct_replay(self):
        from model_pool_mcp.marginal import DecisionPairs, escalation

        # Distinct correct answers are permitted. Two mistakes need not agree.
        choices = [
            ("correct", seal(1)),
            ("correct", seal(2)),
            ("wrong", seal(3)),
            ("wrong", seal(4)),
            ("withheld", None),
        ]
        observations = list(product(choices, repeat=2))
        for batch in (
            observations,
            observations[:5],
            observations[-5:],
            observations[-1:],
        ):
            a, b, rows = inputs([x[0] for x, y in batch], [y[0] for x, y in batch])
            full = [(*r, x[1], y[1]) for r, (x, y) in zip(rows, batch, strict=True)]
            receipt = DecisionPairs.aggregate(a, b, iter(full))
            self.assertEqual(receipt, DecisionPairs.aggregate(a, b, reversed(full)))
            plain = escalation(a, b, 10, receipt.transitions)
            self.assertIsNone(plain["require_agreement"])
            result = escalation(a, b, 10, receipt)
            for name in (
                "fallback_on_withheld",
                "replace_on_accept",
                "require_agreement",
            ):
                after = []
                for x, y in batch:
                    if name == "fallback_on_withheld":
                        after.append(x[0] if x[1] else y[0])
                    elif name == "replace_on_accept":
                        after.append(y[0] if x[1] else "withheld")
                    else:
                        after.append(x[0] if x[1] == y[1] else "withheld")
                p = result[name]
                expected = sum(
                    (x[1] is None) == (name == "fallback_on_withheld") for x, y in batch
                )
                self.assertEqual(p["candidate_cases"], expected)
                for key in OUTCOMES:
                    self.assertEqual(p[key], after.count(key))
                self.assertEqual(
                    p["loss"], 10 * after.count("wrong") + after.count("withheld")
                )
                self.assertEqual(
                    p["correct_gained"] - p["correct_lost"],
                    p["correct"] - a.decisions.correct,
                )
                self.assertEqual(p["accepted"], len(batch) - p["withheld"])
                self.assertEqual(
                    p["precision"],
                    p["correct"] / p["accepted"] if p["accepted"] else None,
                )
                if name != "require_agreement":
                    self.assertEqual(p, plain[name])

    def test_agreement_must_be_observed(self):
        from model_pool_mcp.marginal import DecisionPairs, escalation

        a, b, rows = inputs(["wrong", "withheld"], ["correct", "withheld"])
        key, x, y = rows[0]
        silent = (*rows[1], None, None)
        for values in [
            (None, seal(1)),
            (seal(1), None),
            (seal(1), seal(1)),
            ("sensitive", seal(1)),
        ]:
            with self.assertRaises(ValueError):
                DecisionPairs.aggregate(a, b, [(key, x, y, *values), silent])
        first = (key, x, y, seal(1), seal(2))
        with self.assertRaises(ValueError):
            DecisionPairs.aggregate(a, b, [first, (*rows[1], seal(1), None)])
        pairs = DecisionPairs.aggregate(a, b, [first, silent])
        for bad in ({"matching_wrong": 1}, {"matching_correct": 1}):
            with self.assertRaises(ValueError):
                escalation(a, b, 10, pairs.model_copy(update=bad))
        with self.assertRaises(ValueError):
            escalation(b, a, 10, pairs)
        for price in (-1, True, 0.5):
            with self.assertRaises(ValueError):
                escalation(a, b, price, pairs)

    def test_escalation_cli_needs_oriented_receipt(self):
        from model_pool_mcp.marginal import DecisionPairs

        a, b = self.control, self.candidate
        full = DecisionPairs.aggregate(
            a,
            b,
            [
                (k, x, y, seal(x) if x != "withheld" else None, seal(y))
                for k, x, y in self.rows
            ],
        )
        with tempfile.TemporaryDirectory() as folder:
            paths = []
            for row in (a, b, full):
                path = Path(folder) / (row.key + ".json")
                path.write_text(row.model_dump_json())
                paths.append(path)
            args = [
                "model-pool",
                "qualification",
                "--escalation",
                "10",
                *map(str, paths),
            ]
            with (
                patch.object(sys, "argv", args),
                contextlib.redirect_stdout(io.StringIO()) as out,
            ):
                self.assertEqual(main(), 0)
                data = json.loads(out.getvalue())
                self.assertEqual(data["require_agreement"]["correct"], 1)
                self.assertEqual(data["mode"], "offline_only")
                self.assertNotIn("ready_for_review", data)
                self.assertNotIn(self.rows[0][0], out.getvalue())
            for wrong in (paths[:2], [paths[1], paths[0], paths[2]]):
                with self.assertRaises(ValueError):
                    marginal_report(wrong, 10, replay=True)
            paths[2].write_text(self.table.model_dump_json())
            with self.assertRaises(ValueError):
                marginal_report(paths, 10, replay=True)


class ErrorCostRange(unittest.TestCase):
    def setUp(self):
        from model_pool_mcp.marginal import error_cost_range

        self.evaluate = error_cost_range
        # A saves two mistakes but withholds five more. B saves seven
        # omissions at the cost of two additional mistakes.
        a, b = pair("alpha")
        x, y = pair("beta")
        self.rows = [
            record(a, ["wrong"] * 2 + ["correct"] * 6),
            record(b, ["withheld"] * 5 + ["correct"] * 3),
            record(x, ["withheld"] * 7 + ["correct"]),
            record(y, ["wrong"] * 2 + ["correct"] * 6),
        ]

    def test_integer_bounds_and_order(self):
        result = self.evaluate(self.rows, "candidate")
        self.assertEqual(result, self.evaluate(reversed(self.rows), "candidate"))
        self.assertEqual(result["no_worse"], {"minimum": 3, "maximum": 3})
        self.assertEqual(result["strictly_better"], result["no_worse"])
        self.assertIn("precision", result["origins"]["beta"]["blockers"])
        self.assertIsNone(self.evaluate(self.rows, "control")["no_worse"])
        self.assertIsNone(
            self.evaluate(self.rows[:2], "candidate")["no_worse"]["maximum"]
        )

    def test_tied_control_and_empty_strict_range(self):
        rows = list(self.rows)
        for r in self.rows[1::2]:
            rows.append(
                r.model_copy(
                    update={
                        "configuration": "equal",
                        "configuration_sha256": seal("equal"),
                    }
                )
            )
        result = self.evaluate(rows, "candidate")
        self.assertIsNone(result["strictly_better"])
        self.assertEqual(result["no_worse"], {"minimum": 3, "maximum": 3})
        self.assertEqual(
            set(result["origins"]["beta"]["controls"]), {"control", "equal"}
        )

    def test_exhaustive_small_intersections(self):
        from model_pool_mcp.marginal import _price_interval

        for saved, extra, other, delta in product(range(-3, 4), repeat=4):
            changes = [(saved, extra), (other, delta)]
            for threshold in (0, 1):
                bounds = _price_interval(changes, threshold)
                for price in range(7):
                    expected = all(a - price * b >= threshold for a, b in changes)
                    self.assertEqual(
                        expected,
                        bounds is not None
                        and bounds["minimum"] <= price
                        and (bounds["maximum"] is None or price <= bounds["maximum"]),
                    )
        n = 10**30
        self.assertEqual(
            _price_interval([(-n - 1, -1), (n + 1, 1)], 0),
            {"minimum": n + 1, "maximum": n + 1},
        )

    def test_reject_incomplete_failed_or_unpaired(self):
        for rows, name in (
            ([], "candidate"),
            (self.rows, "unknown"),
            (self.rows[:-1], "candidate"),
            (self.rows * 2, "candidate"),
        ):
            with self.assertRaises(ValueError):
                self.evaluate(rows, name)
        for change in (
            {"decisions": None},
            {"decisions": self.rows[1].decisions.model_copy(update={"failures": 1})},
            {"cases": 7},
        ):
            with self.assertRaises(ValueError):
                self.evaluate(
                    [self.rows[0], self.rows[1].model_copy(update=change)], "candidate"
                )
        different = [
            r.model_copy(update={"scope": r.scope.model_copy(update={"split": "dev"})})
            for r in self.rows[2:]
        ]
        with self.assertRaises(ValueError):
            self.evaluate(self.rows[:2] + different, "candidate")

    def test_cli_is_descriptive(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = ["model-pool", "qualification", "--error-cost-range", "candidate"]
            for row in self.rows:
                path = Path(tmp) / (row.key + ".json")
                path.write_text(row.model_dump_json())
                args.append(str(path))
            with (
                patch.object(sys, "argv", args),
                contextlib.redirect_stdout(io.StringIO()) as out,
            ):
                self.assertEqual(main(), 0)
                data = json.loads(out.getvalue())
            self.assertEqual(data, self.evaluate(self.rows, "candidate"))
            self.assertNotIn("ready_for_review", data)
            self.assertNotIn("choice", data)
