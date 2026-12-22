"""Reconcile crossover receipts without access to the private predictions."""

import json
import unittest
from unittest.mock import patch

import additional_records
import cascade_controls as ctrl
import cascade_effect as effect
import cascade_trial as main
import promotion_review as screen
from check import HERE, LOCK, digest


class AlignmentCrossover(unittest.TestCase):
    def test_population_and_installation(self):
        plan = json.loads(main.PLAN.read_text())
        self.assertEqual(plan["protocol"], LOCK)
        for k, v in plan["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        self.assertEqual(plan["sources"].keys(), set(main.NAMES))
        for name, n, total, overlap in [
            ("gnome-logs", 93, 127, 11),
            ("findutils", 183, 194, 6),
            ("meld", 454, 550, 14),
        ]:
            data = plan["sources"][name]
            self.assertEqual(sum(data["counts"].values()), total)
            self.assertEqual(data["counts"]["eligible"], n)
            self.assertEqual(data["counts"]["seen"], overlap)
        self.assertEqual(len(set(plan["engines"].values())), 1)
        self.assertEqual(plan["engines"].keys(), set(main.ARMS[1:]))
        self.assertEqual(
            plan["configurations"], {k: main.policy(k) for k in main.ARMS[1:]}
        )
        for config in plan["configurations"].values():
            self.assertEqual(
                {k: v for k, v in config.items() if k != "exclude_models"},
                plan["policy"],
            )

    def test_controls(self):
        frozen = json.loads(ctrl.PLAN.read_text())
        self.assertEqual(frozen["trial"], digest(main.PLAN))
        self.assertEqual(frozen["adapter"], digest(HERE / "cascade_controls.py"))
        self.assertNotEqual(frozen["engine"], frozen["absent_engine"])
        self.assertEqual(ctrl.policy("budget", 16)["max_steps"], 3)
        self.assertEqual(ctrl.policy("budget", 17)["max_steps"], 5)
        self.assertEqual(ctrl.policy("budget", 128)["max_steps"], 17)
        self.assertEqual(
            ctrl.policy("exclude_primary", 17)["exclude_models"], [ctrl.FIRST]
        )
        self.assertEqual(
            ctrl.policy("exclude_peer", 17)["exclude_models"], [ctrl.OTHER]
        )

    def test_shared_source_is_not_a_shared_link(self):
        a = effect.links(
            [
                (
                    ["one", "two", "three"],
                    ["two", "one", "three"],
                    {"links": [[0, 0], [1, 1], [2, 2]]},
                )
            ]
        )
        b = effect.links(
            [
                (
                    ["one", "two", "three"],
                    ["one", "two", "three"],
                    {"links": [[0, 2], [1, 0]]},
                )
            ]
        )
        delta = effect.contrast(a, b)
        self.assertEqual(delta["shared_wrong_links"], 1)
        self.assertEqual(delta["shared_wrong_sources"], 2)
        self.assertEqual(delta["introduced"], 1)
        self.assertEqual(delta["avoided"], 1)
        self.assertEqual(delta["gained"], 1)

    def test_full_comparisons(self):
        records = list(additional_records.localization(cascade=True))
        self.assertEqual(len(records), 18)
        direct = [r for r in records if r.scope.channel == "analyze"]
        self.assertEqual(len(direct), 15)
        self.assertEqual(len({screen.candidate_key(r) for r in direct}), 5)
        for origin in main.NAMES:
            group = [r for r in direct if r.scope.origin == origin]
            self.assertEqual(len({screen.match_key(r) for r in group}), 1)
            self.assertEqual(len({r.configuration_sha256 for r in group}), 5)
            self.assertTrue(all(r.decisions.traced == r.cases for r in group))
        review = screen.summarize(records)
        candidates = {screen.candidate_key(r) for r in direct if not r.blockers()}
        self.assertEqual(review["without_alternative"], [])
        self.assertEqual(len(review["comparisons"]), 4 * len(candidates))
        for item in review["comparisons"]:
            self.assertEqual(len(item["pairs"]), 3)
            self.assertNotEqual(item["candidate"], item["control"])
            self.assertFalse(item["unpaired"])

    def test_control_omission_rejected(self):
        read = additional_records.read

        def tamper(path):
            data = read(path)
            if path.name == "cascade.json":
                data["results"]["meld"]["methods"]["cascade"]["denied"] -= 1
            return data

        with (
            patch.object(additional_records, "read", tamper),
            self.assertRaisesRegex(ValueError, "Crossover policy"),
        ):
            list(additional_records.localization(cascade=True))

    def test_evidence_and_effects(self):
        data = effect.read(HERE / "results/cascade-effect.json")
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(data["adapter"], digest(HERE / "cascade_effect.py"))
        self.assertEqual(data["paired"], digest(HERE / "paired.py"))
        self.assertEqual(data["controls"], digest(ctrl.PLAN))
        self.assertEqual(data["source"], digest(HERE / "results/cascade.json"))
        self.assertEqual(data["controls_run"], 28)
        self.assertEqual(data["early_refusals"], 28)
        self.assertEqual(data["pooled"][ctrl.FIRST]["net_correct"], 79)
        self.assertEqual(data["pooled"]["exclude_peer"]["net_correct"], 327)
        self.assertEqual(
            sum(r["correct_exclusive"] for r in data["groups"].values()), 12
        )
        self.assertEqual(
            sum(r["stats"]["cascade"]["accepted"] for r in data["groups"].values()), 658
        )
        self.assertEqual(
            sum(r["stats"]["cascade"]["correct"] for r in data["groups"].values()), 644
        )
        self.assertLess(data["case_bound_seconds"], 1200)
        self.assertEqual(data["groups"].keys(), set(main.NAMES))
        self.assertEqual(
            data["pooled"].keys(), (set(ctrl.ARMS) | set(main.ARMS)) - {"cascade"}
        )
        for group in data["groups"].values():
            self.assertTrue(group["same_first_stage"])
            self.assertLessEqual(
                group["correct_exclusive"], group["correct_beyond_individuals"]
            )
            a = group["stats"]["cascade"]
            for name, delta in group["against"].items():
                b = group["stats"][name]
                self.assertEqual(
                    delta["gained"],
                    delta["wrong_to_correct"] + delta["unmatched_to_correct"],
                )
                self.assertEqual(
                    delta["lost"],
                    delta["correct_to_wrong"] + delta["correct_to_unmatched"],
                )
                self.assertEqual(
                    a["accepted"] - a["correct"],
                    delta["correct_to_wrong"]
                    + delta["unmatched_to_wrong"]
                    + delta["shared_wrong_sources"],
                )
                self.assertEqual(
                    b["accepted"] - b["correct"],
                    delta["wrong_to_correct"]
                    + delta["wrong_to_unmatched"]
                    + delta["shared_wrong_sources"],
                )
                if name in (ctrl.FIRST, ctrl.OTHER, "exclude_primary", "exclude_peer"):
                    self.assertEqual(
                        f"{name}_to_cascade" in group["first_corrections"],
                        delta["wrong_to_correct"] > 0,
                    )
                    self.assertEqual(
                        f"cascade_to_{name}" in group["first_corrections"],
                        delta["correct_to_wrong"] > 0,
                    )
                self.assertEqual(
                    a["correct"] - b["correct"], delta["gained"] - delta["lost"]
                )
                self.assertEqual(
                    a["accepted"] - a["correct"],
                    delta["introduced"] + delta["shared_wrong_links"],
                )
                self.assertEqual(
                    b["accepted"] - b["correct"],
                    delta["avoided"] + delta["shared_wrong_links"],
                )
        for arm, values in data["pooled"].items():
            self.assertEqual(values, effect.compare(data["groups"], arm))
