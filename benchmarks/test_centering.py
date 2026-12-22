"""Cross-check the experimental implementation against the consumer calculation."""

import math
import unittest

import centering_trial as study
import numpy as np
from additional_records import centered_lines
from check import HERE, digest
from squad_context import read

from examples import centered_pairs
from model_pool_mcp.search import (
    _centered_links,
    _centering_limits,
    _cosines,
    _reciprocal,
    _residual_vectors,
)


class CenterTest(unittest.TestCase):
    def test_permutation_and_rotation(self):
        rows = np.eye(10).tolist()
        scores = centered_pairs.cosine(rows, rows[::-1], centered=True)
        proof = centered_pairs.evidence(scores, power=1)
        self.assertEqual(set(proof), {(i, 9 - i) for i in range(10)})
        for gap, support in proof.values():
            self.assertAlmostEqual(gap, 1)
            self.assertAlmostEqual(support, 1)

    def test_ties_and_degenerate(self):
        self.assertFalse(centered_pairs.evidence([[1, 1], [0.2, 0.2]], power=0.5))
        for rows in ([[0, 0], [1, 1]], [[1, 0], [1, 0]], [[1, 0], [math.nan, 0]]):
            with self.assertRaises(ValueError):
                centered_pairs.cosine(rows, rows, centered=True)
        with self.assertRaises(ValueError):
            centered_pairs.decide({}, floor=0, threshold=math.nan, bonus=1)

    def test_support_excludes_self(self):
        m = np.eye(10)
        m[0, 0] = 0.99
        m[1, 1] = 0.81
        for i in range(2, 10):
            m[i, i] = 0.6
        gaps = centered_pairs.evidence(m, power=1)
        self.assertAlmostEqual(gaps[0, 0][1], 0.705)
        self.assertAlmostEqual(gaps[3, 3][1], 0.9)

    def test_reference_parity(self):
        for size in (3, 7, 48, 80, 128):
            a = np.array(
                [[math.sin((i + 1) * (j + 1)) for j in range(17)] for i in range(size)]
            )
            a /= np.linalg.norm(a, axis=1)[:, None]
            b = a[::-1].copy()
            b[1] = b[0]
            mat = centered_pairs.cosine(a, b, centered=True)
            reference = centered_pairs.evidence(mat, power=1)
            expected = centered_pairs.decide(
                reference, floor=0.05, bonus=1.5, threshold=1.05
            )
            first, second = (
                _residual_vectors(v.tolist(), lambda: None) for v in (a, b)
            )
            native = [_cosines(row, second) for row in first]
            proof = _centered_links(
                native, _reciprocal(native), _centering_limits(size, size), lambda: None
            )
            self.assertEqual(set(proof), expected)
            for k, v in proof.items():
                self.assertAlmostEqual(v["separation"], reference[k][0])
                self.assertAlmostEqual(v["support"], reference[k][1])

    def test_split_without_second_encoder(self):
        plan = read(study.PLAN)
        a = np.eye(80)
        for label, name in (("e5", study.dev.A), ("mini", study.dev.B)):
            for initial, route in (
                ([], "sparse"),
                ([(i, i) for i in range(30)], "dense"),
            ):
                actual, edges = study.choose(
                    {name: (a, a)}, plan["rules"], label, initial
                )
                self.assertEqual(actual, route)
                self.assertEqual(len(edges), 80)
            with self.assertRaises(ValueError):
                study.choose(
                    {study.dev.A: (a, a), study.dev.B: (a, a)}, plan["rules"], label, []
                )

    def test_stress_is_separate(self):
        report = read(HERE / "results/centering.json")
        pin = read(study.PLAN)
        self.assertEqual(report["receipt"]["plan"], digest(study.PLAN))
        self.assertEqual(len(pin["singles"]), 16)
        for k, r in report["primary"].items():
            subset = {v: report["results"][k][v] for v in study.PRIMARY_VIEWS}
            self.assertEqual(study.judge(subset, pin["singles"]), r)

    def test_direct_evaluation_only(self):
        rows = list(centered_lines())
        self.assertEqual(len(rows), 60)
        self.assertEqual(len({r.key for r in rows}), 60)
        self.assertEqual(sum(r.scope.split == "evaluation" for r in rows), 12)
        self.assertTrue(all(r.cases == r.decisions.traced == 160 for r in rows))
        self.assertTrue(all(r.blockers() for r in rows))
