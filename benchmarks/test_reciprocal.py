"""Contract tests for the two consumer trials. No weights or local records."""

import math
import unittest

import reciprocal_dev as dev
import reciprocal_score as score
import reciprocal_trial as trial
from check import HERE, digest
from squad_context import read

from examples import reciprocal_match as matching


def diagonal(size):
    return [[0.95 if i == j else 0.6 for j in range(size)] for i in range(size)]


class ReciprocalTest(unittest.TestCase):
    def test_isolated_single_encoder(self):
        for name, share in zip(trial.MODELS, (100, 0), strict=True):
            self.assertEqual(
                matching.match(
                    {name: diagonal(4)},
                    share=share,
                    temperature=0.01,
                    null=0,
                    cutoff=0.9,
                ),
                {(i, i) for i in range(4)},
            )

    def test_invalid_space(self):
        for grid in (
            [],
            [[1]],
            [[1, 1], [0]],
            [[1, 2], [0, 0]],
            [[0, math.nan], [0, 1]],
            [[0, False], [0, 1]],
            diagonal(129),
        ):
            with self.assertRaises(ValueError):
                matching.combine({trial.MODELS[0]: grid}, 100)
        with self.assertRaises(ValueError):
            matching.combine(
                dict(zip(trial.MODELS, (diagonal(3), diagonal(4)), strict=True)), 50
            )

    def test_bidirectional_and_ties(self):
        scores = [[0.9, 0.9, 0.01], [0.8, 0.2, 0.3], [0.2, 0.1, 0.7]]
        hits = matching.strengths(scores, 0.01, 0)
        self.assertEqual(set(hits), {(2, 2)})
        self.assertEqual(matching.strengths(scores, 0.01, 0.7), {})

    def test_null_mass(self):
        scores = [[1, 0], [0, 1]]
        hits = matching.strengths(scores, 1, 0)
        self.assertAlmostEqual(hits[0, 0], (1 + 2 / math.e) ** -2)
        for temp in (0, -1, math.inf):
            with self.assertRaises(ValueError):
                matching.strengths(scores, temp, 0)

    def test_list_support_after_cutoff(self):
        links = {(i, i): 0.75 for i in range(10)}
        self.assertEqual(matching.select(links, 80, 0.75), set(links))
        self.assertFalse(matching.select(links, 81, 0.75))
        links[1, 1] = 0.749
        self.assertFalse(matching.select(links, 80, 0.75))

    def test_missing_and_cost(self):
        y = [0, 1, None, 3, None]
        pairs = [(0, 0), (1, 2), (2, 1)]
        actions = score.actions(list("abcde"), list("abfdg"), pairs)
        self.assertEqual(actions, ["ok", "error", "absent_error", "skip", "absent"])
        self.assertEqual(score.measure(actions)["loss"], 21)
        for k, v in dev.counts(y, pairs).items():
            self.assertEqual(
                score.measure(actions)["sources" if k == "eligible" else k], v
            )
        self.assertIsNone(score.measure(["skip", "absent"])["precision"])

    def test_no_reuse(self):
        for edges in (
            [(0, 1), (1, 1)],
            [(0, 0), (0, 1)],
            [(True, 1)],
            [(0, -1)],
            [(2, 0)],
        ):
            with self.assertRaises(ValueError):
                score.actions("ab", "ba", edges)

    def test_pairs_by_application(self):
        rows = {"one": dict.fromkeys(map(str, range(480)))}
        seen = set()
        for _, _, view, left, right in trial.groups(rows):
            self.assertEqual(len(set(left) & set(right)), trial.VIEWS[view])
            if view == "disjoint":
                self.assertFalse((set(left) | set(right)) & seen)
                seen.update(left + right)
        self.assertEqual(len(seen), 480)

    def test_reject_empty_and_pooled_only(self):
        def fake(actions):
            return {
                "methods": {
                    score.TEAM: score.measure(actions),
                    **{
                        k: score.measure(["skip"] * 100)
                        for k in (*score.SINGLES, "lexical", "defer")
                    },
                }
            }

        views = {
            "complete": fake(["ok"] * 49 + ["error"] + ["skip"] * 50),
            "partial": fake(["ok"] * 100),
            "disjoint": fake(["absent"] * 100),
        }
        self.assertEqual(score.blockers(views), [])
        views["complete"] = fake(["skip"] * 100)
        self.assertEqual(
            score.blockers(views), ["complete_precision", "complete_coverage"]
        )

    def test_sealed_controls(self):
        pin = read(trial.PLAN)
        self.assertEqual(pin["adapter"], digest(HERE / "reciprocal_trial.py"))
        self.assertEqual(pin["development"], digest(trial.DEV))
        self.assertEqual(pin["inputs"], digest(trial.build.PLAN))
        report = read(HERE / "results/reciprocal.json")
        self.assertEqual(report["plan"], digest(trial.PLAN))
        self.assertTrue(
            all("partial_coverage" in b for b in report["blockers"].values())
        )
        self.assertEqual(
            report["results"]["pooled"]["partial"]["methods"][score.TEAM]["correct"],
            292,
        )

    def test_equivalent_calculation_at_support_boundary(self):
        from reciprocal_audit import confirm

        pin = read(trial.PLAN)["arms"]["team-cost"]
        for n in (29, 30, 31, 80):
            grid = diagonal(80)
            grid[n:] = [[0.6] * 80 for _ in range(80 - n)]
            matrices = dict.fromkeys(trial.MODELS, grid)
            links = matching.match(matrices, **pin)
            independent = confirm(matching.combine(matrices, 75))
            self.assertEqual(independent, links)
            self.assertEqual(len(links), n if n >= 30 else 0)

    def test_repeat_identity(self):
        import reciprocal_repeat as repeat

        original = read(trial.PLAN)
        pin = read(repeat.PLAN)
        for key in ("arms", "controls", "views", "development", "adapter", "design"):
            self.assertEqual(original[key], pin[key])
        self.assertNotEqual(original["partition"], pin["partition"])
        rep = read(repeat.INDEX)["replication"]
        self.assertEqual(rep["study"], digest(trial.PLAN))
        self.assertEqual(rep["report"], digest(repeat.FIRST_REPORT))
        self.assertEqual(rep["decision"], pin["decision"])
        with repeat.study():
            self.assertEqual(score.TEAM, "team-cost")
        self.assertEqual(score.TEAM, "team-best")
