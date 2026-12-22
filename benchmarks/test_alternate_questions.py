"""Check population separation and the decision made before the second run."""

import unittest

import alternate_questions as experiment
from check import HERE, LOCK, digest


class Alternate(unittest.TestCase):
    def test_reverse_preserves_omissions(self):
        groups = [{"partial": ([1, 3], [1, 4]), "disjoint": ([1, 3], [2, 4])}]
        siblings = {1: 2, 2: 1, 3: 4, 4: 3}
        group = experiment.reverse(groups, siblings)[0]
        self.assertEqual(list(map(set, group["partial"])), [{2, 4}, {2, 3}])
        self.assertEqual(list(map(set, group["disjoint"])), [{2, 4}, {1, 3}])
        with self.assertRaises(ValueError):
            experiment.reverse(groups, {**siblings, 4: 4})

    def test_results(self):
        plan = experiment.b.read(experiment.PLAN)
        report = experiment.b.read(HERE / "results/alternate.json")
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(plan["reference"], digest(experiment.CONTROL))
        self.assertEqual(plan["decision"], experiment.b.read(experiment.replay.DESIGN))
        self.assertEqual(plan["primary"], experiment.replay.PRIMARY)
        self.assertEqual(report["plan"], digest(experiment.PLAN))
        for name, expected in plan["helpers"].items():
            self.assertEqual(digest(HERE / name), expected)
        self.assertEqual(experiment.replay.gates(report["results"]), report["gates"])
        for view, blocks in report["blocks"].items():
            self.assertEqual(len(blocks), 8)
            result = report["results"][view]
            self.assertEqual(experiment.replay.summarize(blocks), result)
            for k, info in result["methods"].items():
                self.assertEqual(info["sources"], 412)
                self.assertEqual(info["available"], 208 if view == "partial" else 0)
                self.assertEqual(info["accepted"], info["correct"] + info["wrong"])
                self.assertEqual(
                    info["missed"] + info["accepted"] - info["on_missing"],
                    info["available"],
                )
                self.assertEqual(info["loss"], 10 * info["wrong"] + info["missed"])
                self.assertLessEqual(info["max_steps"], 64)
                if k != experiment.replay.PRIMARY:
                    delta = result["changes"][k]
                    primary = result["methods"][experiment.replay.PRIMARY]
                    self.assertEqual(delta["saved"], info["loss"] - primary["loss"])
                    self.assertEqual(
                        delta["introduced"] - delta["prevented"],
                        primary["wrong"] - info["wrong"],
                    )
                    self.assertEqual(
                        delta["recovered"] - delta["lost"],
                        primary["correct"] - info["correct"],
                    )
