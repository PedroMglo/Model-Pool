"""Consumer properties and complete diagnostic cohort checks without model weights."""

import unittest
from copy import deepcopy

import numpy as np
from balance_records import RESULTS, audit_cell, read, records

from examples import balanced_pairs as match


class Assignment(unittest.TestCase):
    def test_capacity_symmetry_and_permutation(self):
        for shape in [(2, 8), (9, 9), (80, 65), (128, 128)]:
            s = np.random.default_rng(sum(shape)).uniform(-1, 1, shape)
            for balanced in (True, False):
                for null, temp in ((0.4, 0.06), (-1, 0.02), (1, 0.02)):

                    def allocation(scores, balanced=balanced, null=null, temp=temp):
                        return match.allocate(
                            scores, balanced=balanced, null=null, temperature=temp
                        )

                    mass = allocation(s)
                    self.assertTrue(np.all(np.isfinite(mass)) and np.all(mass >= 0))
                    for axis in (0, 1):
                        self.assertTrue(np.all(mass.sum(axis=axis) <= 1 + 1e-10))
                    np.testing.assert_allclose(mass, allocation(s.T).T, atol=1e-12)
                    np.testing.assert_allclose(
                        mass, allocation(s[::-1, ::-1])[::-1, ::-1], atol=1e-12
                    )
                    links = match.decide(mass, threshold=0.55, support=0)
                    for side in (0, 1):
                        self.assertEqual(len({p[side] for p in links}), len(links))

    def test_ties_outside_option_and_support(self):
        for balanced in (True, False):
            for value in (0, 1):
                mass = match.allocate(
                    np.full((4, 4), value),
                    null=0.3,
                    temperature=0.04,
                    balanced=balanced,
                )
                self.assertEqual(match.decide(mass, threshold=0.51, support=0), [])
            mass = match.allocate(
                np.diag([0.97, 0.1, 0.1, 0.1]),
                null=0.4,
                temperature=0.06,
                balanced=balanced,
            )
            self.assertEqual(match.decide(mass, threshold=0.55, support=0.25), [(0, 0)])
            self.assertEqual(match.decide(mass, threshold=0.55, support=0.3), [])

    def test_independent_spaces_and_proposals(self):
        a, b = np.eye(5), np.eye(5, 9)
        spaces = [(a, a[::-1]), (b, b[::-1])]
        proposals = match.propose(
            spaces,
            first_weight=0.75,
            threshold=0.55,
            support=0.3,
            balanced=True,
            null=0.4,
            temperature=0.06,
        )
        self.assertEqual(
            [(r["source"], r["target"]) for r in proposals],
            [(i, 4 - i) for i in range(5)],
        )
        self.assertTrue(
            all(0.55 <= r["weight"] <= 1 and r["similarity"] > 0.99 for r in proposals)
        )

    def test_invalid_inputs(self):
        for x in ([], [[0]], [[1, 2], [0, 0]], [[0, 0], [1, np.nan]], np.eye(129)):
            with self.assertRaises(ValueError):
                match.allocate(x, null=0.3, temperature=0.04, balanced=True)
        for arg in ({"balanced": 1}, {"temperature": 0}, {"null": np.nan}):
            with self.assertRaises(ValueError):
                match.allocate(
                    np.eye(3),
                    **({"null": 0.3, "temperature": 0.04, "balanced": False} | arg),
                )
        with self.assertRaises(ValueError):
            match.decide([[0.9, 0.8], [0, 0]], threshold=0.8, support=0)
        with self.assertRaises(ValueError):
            match.similarity(
                [(np.eye(4), np.eye(4)), (np.eye(5), np.eye(5))], first_weight=0.5
            )

    def test_population(self):
        rows = list(records())
        self.assertEqual(len(rows), 1164)
        self.assertEqual(len({r.key for r in rows}), 1164)
        self.assertEqual(len({r.scope.origin for r in rows}), 9)
        self.assertTrue(
            all(r.scope.split == "diagnostic" and r.blockers() for r in rows)
        )
        self.assertEqual(sum(r.scope.channel == "reference" for r in rows), 72)

    def test_ledger_corruption(self):
        for file in ("balance-pairs", "balance-repeat"):
            report = read(RESULTS / (file + ".json"))
            primary = report["primary"]
            for key, cell in report["cells"].items():
                if key.startswith("all/"):
                    continue
                methods = set(cell["methods"])
                row = cell["methods"][primary]
                for field in (
                    "correct",
                    "accepted",
                    "sources",
                    "on_missing",
                    "skipped",
                    "loss",
                    "precision",
                    "coverage",
                ):
                    bad = deepcopy(cell)
                    bad["methods"][primary][field] = (row[field] or 0) + 1
                    with self.assertRaises(ValueError):
                        audit_cell(
                            bad, row["sources"], row["available"], methods, primary
                        )
                bad = deepcopy(cell)
                bad["contrasts"]["defer"]["gained"] += 1
                with self.assertRaises(ValueError):
                    audit_cell(bad, row["sources"], row["available"], methods, primary)

    def test_equal_review_budgets(self):
        from balance_review import review

        from examples.pair_review_queue import queues

        x = np.eye(11)
        opts = queues(
            [(x, x), (x, x)],
            first_weight=0.75,
            threshold=0.55,
            support=0.3,
            balanced=False,
            null=0.4,
            temperature=0.06,
        )
        self.assertEqual(len(opts), 5)
        for order in opts.values():
            self.assertEqual(set(order), {(i, i) for i in range(11)})
        opts["first"] = [(0, 0), *(p for p in opts["first"] if p != (0, 0))]
        opts["second"] = opts["first"][::-1]
        scores = review(opts, {(0, 0)})
        self.assertEqual(scores["first/10"]["review"], 2)
        self.assertEqual(scores["first/10"]["caught"], 1)
        self.assertEqual(scores["second/10"]["residual"], 1)
        with self.assertRaises(ValueError):
            review(opts | {"first": []}, {(0, 0)})
