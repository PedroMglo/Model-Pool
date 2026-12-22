"""Audit published aggregates without private files, models or CPU affinity."""

import json
import unittest
from fractions import Fraction
from unittest.mock import patch

import additional_records as ledger
import assignment_trial as trial
from check import HERE, LOCK, digest


def read(name):
    return json.loads((HERE / "results" / (name + ".json")).read_text())


class AssignmentStudy(unittest.TestCase):
    def test_development_scope(self):
        plan = json.loads(trial.PLAN.read_text())
        self.assertEqual(plan["protocol"], LOCK)
        calibration = read("assignment-calibration")
        self.assertEqual(calibration["protocol"], LOCK)
        self.assertEqual(
            calibration["adapter"], digest(HERE / "assignment_calibrate.py")
        )
        self.assertEqual(calibration["capture"], digest(HERE / "assignment_dev.py"))
        for track, expected in [
            ("complete", (730, 616, 611)),
            ("missing", (730, 487, 483)),
        ]:
            dev = calibration["selected"][track]
            self.assertFalse(set(dev) & set(plan["sources"]))
            self.assertEqual(
                tuple(
                    sum(r[k] for r in dev.values())
                    for k in ("eligible", "accepted", "correct")
                ),
                expected,
            )
            self.assertTrue(
                all(r["correct"] >= 0.98 * r["accepted"] for r in dev.values())
            )
        self.assertEqual(set(plan["sources"]), set(trial.NAMES))
        self.assertEqual(
            sum(r["counts"]["eligible"] for r in plan["sources"].values()), 956
        )
        self.assertEqual(
            sum(r["counts"]["seen"] for r in plan["sources"].values()), 126
        )

    def test_stress_cannot_promote(self):
        primary = list(ledger.localization(assignment=True))
        stress = list(ledger.localization(assignment=True, stress=True))
        self.assertEqual(len(primary), 21)
        self.assertEqual(len(stress), len(primary))
        for full, masked in zip(primary, stress, strict=True):
            self.assertEqual(full.scope.dataset, masked.scope.dataset)
            self.assertNotEqual(full.scope.partition, masked.scope.partition)
            self.assertEqual(full.scope.split, "evaluation")
            self.assertIn("no_independent_evaluation", masked.blockers())
            if full.decisions:
                for r in (full, masked):
                    self.assertEqual(r.decisions.traced, r.cases)
                    self.assertEqual(r.decisions.failures, 0)
                    self.assertEqual(r.decisions.forbidden_operations, 0)

    def test_stress_denominator(self):
        raw = read("assignment")
        raw["stress"][trial.NAMES[0]]["methods"]["assignment"]["targets"] += 1
        with (
            patch.object(ledger, "read", side_effect=[raw, raw["receipt"]]),
            self.assertRaises((ValueError, AssertionError)),
        ):
            list(ledger.localization(assignment=True, stress=True))

    def test_exact_link_comparisons(self):
        data = read("assignment")
        effect = read("assignment-effect")
        self.assertEqual(effect["source"], digest(HERE / "results/assignment.json"))
        self.assertEqual(effect["adapter"], digest(HERE / "assignment_effect.py"))
        for helper, sha in effect["helpers"].items():
            self.assertEqual(digest(HERE / helper), sha)
        for track, key in (("complete", "results"), ("missing", "stress")):
            pooled = effect["loss"][track]["pooled"]
            for x in (0, 1, Fraction(31, 17), Fraction(23, 5), 10, 158, 397, 1000):
                costs = {
                    arm: skips + x * errors
                    for arm, (skips, errors) in pooled["abstentions_and_errors"].items()
                }
                self.assertEqual(
                    {arm for arm, v in costs.items() if v == min(costs.values())},
                    {
                        arm
                        for arm, (low, high) in pooled["minimum_loss_intervals"].items()
                        if Fraction(low) <= x and (high is None or x <= Fraction(high))
                    },
                )
            for arm, record in effect["summary"][track].items():
                self.assertEqual(
                    pooled["abstentions_and_errors"][arm],
                    [
                        record["targets"]
                        - record["accepted"]
                        + record["false_on_missing"],
                        record["accepted"] - record["correct"],
                    ],
                )
                stats = [r["methods"][arm] for r in data[key].values()]
                for field in (
                    "eligible",
                    "targets",
                    "correct",
                    "accepted",
                    "false_on_missing",
                ):
                    self.assertEqual(sum(r[field] for r in stats), record[field])
                if arm == "assignment":
                    continue
                for name, row in data[key].items():
                    diff = effect["against"][track][name][arm]
                    main = row["methods"]["assignment"]
                    other = row["methods"][arm]
                    self.assertLessEqual(
                        diff["shared_wrong_links"], diff["shared_wrong_sources"]
                    )
                    self.assertEqual(
                        diff["introduced"] + diff["shared_wrong_links"],
                        main["false_links"],
                    )
                    self.assertEqual(
                        diff["avoided"] + diff["shared_wrong_links"],
                        other["false_links"],
                    )
                    self.assertEqual(
                        diff["gained"] - diff["lost"],
                        main["correct"] - other["correct"],
                    )
        for name, group in effect["stability"].items():
            for arm, r in group.items():
                self.assertEqual(
                    r["originally_correct_available"] + r["originally_correct_removed"],
                    data["results"][name]["methods"][arm]["correct"],
                )
                self.assertEqual(
                    r["still_correct"] + r["other_new_correct"],
                    data["stress"][name]["methods"][arm]["correct"],
                )
                self.assertEqual(
                    r["still_correct"]
                    + r["available_then_wrong"]
                    + r["available_then_unmatched"],
                    r["originally_correct_available"],
                )
