"""Cross-check early withholding against the published paired retrieval studies."""

import unittest

from check import HERE, LOCK, digest
from clinc_transfer import group
from hint_review import populations
from snips_records import records
from squad_context import read

from examples.unanimous_review import UnanimousReview
from model_pool_mcp.open_set import open_set

RESULTS = HERE / "results"


class UnanimousReviewTests(unittest.TestCase):
    def setUp(self):
        self.voter = UnanimousReview(
            [f"item {i}" for i in range(10)], ["private", 42] * 5
        )
        self.scope = "a" * 64

    def test_only_local_groups(self):
        positions = [9, 3, 0, 4, 1]
        fields = self.voter.check_inputs(positions, self.scope)["rank_fusion"]
        positions.clear()
        self.assertEqual(fields["unanimity_groups"], [0, 0, 1, 1, 0])
        self.assertEqual(fields["lists"][0]["positions"], [9, 3, 0, 4, 1])
        self.assertNotIn("private", str(fields))
        for bad in ([1, 1], [True], [-1], [10], (1,)):
            with self.assertRaises(ValueError):
                self.voter.check_inputs(bad, self.scope)

    def test_response_must_match(self):
        result = {
            "method": "unanimity_bound",
            "source": "consumer",
            "scope": self.scope,
            "limit": 8,
            "prefix_upper_bound": 7,
            "skip_second": True,
        }

        def stop(**change):
            return self.voter.should_stop(
                {"status": "ok", "result": result | change}, self.scope
            )

        self.assertTrue(stop())
        self.assertFalse(stop(prefix_upper_bound=8, skip_second=False))
        for field, value in (
            ("method", "rank_fusion"),
            ("source", "unknown"),
            ("scope", "0" * 64),
            ("limit", 6),
            ("prefix_upper_bound", True),
            ("skip_second", 1),
            ("skip_second", False),
            ("ranking", []),
        ):
            with self.assertRaises(ValueError):
                stop(**{field: value})

    def test_frozen_inputs(self):
        installation = RESULTS / "offline-rankbound.json"
        for name in ("online", "replay"):
            path = HERE / f"bound-{name}-plan.json"
            plan = read(path)
            report = read(RESULTS / f"bound-{name}.json")
            self.assertEqual(report["plan"], digest(path))
            self.assertTrue(report["passed"])
            self.assertFalse(report["promotion"])
            self.assertEqual(plan["protocol"], LOCK)
            self.assertEqual(plan["installation"], digest(installation))
            self.assertEqual(
                plan["wheel"], read(installation)["installation"]["candidate"]["wheel"]
            )
            self.assertEqual(plan["network"], read(installation)["before_and_after"])
            self.assertEqual(plan["model"] is None, name == "replay")
            for file, value in plan["helpers"].items():
                self.assertEqual(digest(HERE / file), value, file)

    def test_replay_vs_previous_ballots(self):
        plan = read(HERE / "bound-replay-plan.json")
        for name, value in plan["sources"].items():
            self.assertEqual(digest(RESULTS / f"{name}.json"), value)
        replay = read(RESULTS / "bound-replay.json")["populations"]
        expected = {"snips": group(records())["snips.pair"]}
        for cohort, pairs in populations():
            name = (
                cohort.split(".")[-1]
                if not cohort.endswith(".en")
                else cohort.split(".")[0]
            )
            key = (
                name + ".pair.unanimous"
                if cohort.startswith("hint3.")
                else "bm25-e5-small.unanimous"
            )
            expected[name] = pairs[key]
        self.assertEqual(set(replay), set(expected))
        for name, pair in expected.items():
            previous = open_set(*pair, 1)["pooled"]
            row = replay[name]
            self.assertEqual(row["n"], previous["cases"])
            self.assertEqual(row["proposals"], previous["proposed"])
            self.assertEqual(row["n"], sum(row["bounds"].values()))
            self.assertEqual(row["skipped"], row["n"] - row["bounds"].get("8", 0))
            self.assertLessEqual(row["proposals"] + row["skipped"], row["n"])
            self.assertEqual(row["false_skips"], 0)

    def test_online_savings(self):
        report = read(RESULTS / "bound-online.json")
        row = read(RESULTS / "bound-replay.json")["populations"]["sofmattress"]
        for key in ("changes", "previous_changes", "false_skips"):
            self.assertEqual(report[key], 0)
        costs = report["costs"]
        for arm in costs.values():
            self.assertEqual(arm["proposals"], row["proposals"])
            self.assertEqual(arm["all"]["n"], row["n"])
            for key in ("total_ms", "loads", "n"):
                self.assertAlmostEqual(
                    arm["all"][key], arm["first"][key] + arm["steady"][key]
                )
        self.assertEqual(costs["full"]["all"]["loads"], row["n"])
        self.assertEqual(report["saved"]["loads"], row["skipped"])
        for key, value in report["saved"].items():
            self.assertGreater(value, 0)
            self.assertAlmostEqual(
                value, costs["full"]["all"][key] - costs["bounded"]["all"][key]
            )
