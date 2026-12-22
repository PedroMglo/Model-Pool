"""Confirm the role of each specialist in the new and historical visual rankings."""

import json
import unittest
from unittest.mock import patch

import image_contribution as contributions
import image_ties as study
from additional_records import image_ties
from check import HERE, digest


class ObjectFirst(unittest.TestCase):
    def test_example(self):
        from examples.offline_image_search import order

        q = ("a", [1, 0], {"red"})
        self.assertEqual(
            order([q, ("a", [1, 0], set()), ("a", [0, 1], {"red"})]), [2, 1]
        )
        for v in [
            ("b", [1, 0], set()),
            ("a", [1], set()),
            ("a", [float("nan"), 0], set()),
            ("a", [1, 1], set()),
        ]:
            with self.assertRaises(ValueError):
                order([q, v])
        info = json.loads((HERE / "results/image-example.json").read_text())
        self.assertEqual(info["adapter"], digest(HERE / "image_example.py"))
        self.assertEqual(
            info["consumer"], digest(HERE.parent / "examples/offline_image_search.py")
        )
        self.assertEqual(info["source"], digest(HERE / "results/image-ties.json"))
        self.assertEqual(info["revoked"], "abstain")
        self.assertEqual(info["replayed"], 256)
        self.assertEqual(info["empty_detections"] + info["evidence"], 10)
        self.assertEqual(sorted(info["ranking"]), list(range(1, 5)))

    def test_replay(self):
        data = json.loads((HERE / "results/image-ties-replay.json").read_text())
        self.assertEqual(data["design"], digest(study.PLAN))
        self.assertEqual(data["source"], digest(contributions.BASE))
        self.assertEqual(data["script"], digest(HERE / "image_ties_replay.py"))
        for k, r in data["scores"].items():
            for method, old in json.loads(contributions.BASE.read_text())["scores"][k][
                "methods"
            ].items():
                self.assertEqual(r["methods"][method]["ndcg10"], old["ndcg10"])

    def test_strict_precedence_and_zero_fallback(self):
        labels = [{"a", "b"}, {"a"}, {"b"}, {"a", "b"}, set()]
        r = study.ranks(0, labels, [[1, 0.5, 0.75, 0.1, 0.99]])
        self.assertEqual(r["ties_positive"], [3, 2, 1])
        self.assertEqual(r["ties"], [3, 2, 1, 4])
        self.assertEqual(r["clip"], [4, 2, 1, 3])
        self.assertEqual(r["labels"], [3, 1, 2])

    def test_unknown_vectors_and_missing_labels(self):
        labels = [{"a"}, {"a"}, {"a"}, set()]
        r = study.ranks(0, labels, [[None] * 4])
        self.assertEqual(r["ties"], [1, 2])
        r = study.ranks(3, labels, [[0.3, 0.5, 0.1, 1]] * 4)
        self.assertEqual(r["ties"], [1, 0, 2])
        self.assertFalse(r["ties_positive"])

    def test_gain_and_loss(self):
        original = study.original
        with patch.multiple(original, METHODS=study.METHODS, ranks=study.ranks):
            row = study.evaluate(
                [{"a"}] * 3,
                [[1, 0.1, 0.8], [0.1, 1, 0.4], [0.8, 0.4, 1]],
                [{"a"}, {"b"}, {"a"}],
            )
        self.assertEqual(row["no_relevant"], 1)
        self.assertEqual(row["methods"]["labels"]["gained_by_primary"], 1)
        self.assertEqual(row["methods"]["ties"]["overlap_hits"], 2)

    def test_disjoint(self):
        pin = json.loads(study.PLAN.read_text())
        self.assertEqual(study.trial.seal(study.population()), pin["partition"])
        self.assertTrue(set(study.population()).isdisjoint(study.OLD()))
        for name, value in pin["helpers"].items():
            self.assertEqual(digest(HERE / name), value)

    def test_exclusive(self):
        data = json.loads((HERE / "results/image-contribution.json").read_text())
        self.assertEqual(data["source"], digest(contributions.BASE))
        self.assertEqual(data["adapter"], digest(HERE / "image_contribution.py"))
        for track in data["results"].values():
            for row in track.values():
                for baseline in ("labels", "clip"):
                    self.assertEqual(
                        row["hit"],
                        row[baseline]
                        + row["gained_vs_" + baseline]
                        - row["lost_vs_" + baseline],
                    )
                self.assertEqual(
                    row["queries"],
                    row["hit"] + row["all_missed"] + row["failed_despite_solo"],
                )
                self.assertLessEqual(
                    row["added_vs_both_and_hash"], row["added_vs_both"]
                )

    def test_only_descriptors_credited(self):
        rows = list(image_ties())
        self.assertEqual(len(rows), 2)
        self.assertEqual({r.scope.capability for r in rows}, set(study.trial.MODELS))
        for r in rows:
            self.assertIn("no_independent_evaluation", r.blockers())
            self.assertIsNone(r.decisions.precision)
            self.assertTrue(r.resources.total_ms)
