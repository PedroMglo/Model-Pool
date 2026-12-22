"""An empty observation must never be treated as an accepted model decision."""

import json
import unittest
from unittest.mock import patch

import additional_records as records
import no_match_trial as trial
from check import HERE, digest

from model_pool_mcp.qualification import seal


def refusal():
    return {
        "status": "abstain",
        "error": {"code": "empty_result"},
        "failure_trace": {
            "code": "empty_result",
            "worker_attempts": 1,
            "worker_errors": [{"capability": trial.BOX, "code": "empty_result"}],
        },
        "execution": {
            "models_loaded": 1,
            "steps_used": 1,
            "generative_calls": 0,
            "peak_tree_rss_kib": 128,
            "no_matches": [
                {
                    "model": "yolos-int8",
                    "capability": trial.BOX,
                    "revision": "fixture",
                    "elapsed_ms": 1,
                    "peak_tree_rss_kib": 128,
                }
            ],
        },
    }


class Refusal(unittest.TestCase):
    def test_batch_transport_coverage(self):
        source = HERE / "entity-coverage-plan.json"
        pin = json.loads(source.read_text())
        data = json.loads((HERE / "results/entity-coverage.json").read_text())
        self.assertEqual(data["plan"], digest(source))
        for path, sha in pin["files"].items():
            self.assertEqual(digest(HERE / path), sha)
        self.assertEqual(
            pin["isolation"],
            {
                "interfaces": ["lo"],
                "ipv4_routes": 0,
                "external_ipv6_routes": 0,
            },
        )
        self.assertEqual(pin["policy"]["max_steps"], 2)
        for name, status, matched in (
            ("mixed", "ok", [0, 2]),
            ("empty", "abstain", []),
        ):
            row = data["results"][name]
            self.assertEqual(row["answers"], 4)
            self.assertEqual(row["status"], status)
            self.assertEqual(row["matched"], matched)
            self.assertEqual(row["spans"] == seal([]), not matched)
            self.assertGreater(row["seconds"], 0)
            self.assertLessEqual(row["seconds"], pin["case_seconds"])
            self.assertGreater(row["peak_kib"], 0)
            self.assertLessEqual(row["peak_kib"], 1024 * pin["policy"]["max_mib"])

    def test_refused_images_are_not_certified_negatives(self):
        data = json.loads((HERE / "results/empty-risk.json").read_text())
        self.assertEqual(data["script"], digest(HERE / "empty_risk.py"))
        for name, sha in data["reports"].items():
            self.assertEqual(digest(HERE / "results" / name), sha)
        for name, n, total, missed in (
            ("coco", 5000, 36781, 15576),
            ("open_images", 256, 267, 94),
        ):
            groups = data[name]
            self.assertEqual(sum(r["images"] for r in groups.values()), n)
            self.assertEqual(sum(r["targets"] for r in groups.values()), total)
            self.assertEqual(sum(r["missed"] for r in groups.values()), missed)
            self.assertGreater(groups["empty"]["with_targets"], 0)
            for row in groups.values():
                self.assertEqual(row["targets"], row["located"] + row["missed"])
                self.assertEqual(
                    row["missed"],
                    sum(
                        row.get("missed_" + s, 0) for s in ("small", "medium", "large")
                    ),
                )
                self.assertEqual(
                    row["with_targets"],
                    row["images_with_location"] + row["missed_all_with_targets"],
                )

    def test_strict_check(self):
        self.assertEqual(trial.verify_out(refusal(), trial.BOX, "fixture"), [])
        for change in (
            {"status": "error"},
            {"result": {"objects": []}},
            {"evidence": [{"id": "e0"}]},
            {"error": {"code": "invalid_input"}},
        ):
            with self.subTest(change=change), self.assertRaises(ValueError):
                trial.verify_out({**refusal(), **change}, trial.BOX, "fixture")

    def test_cost_and_trace(self):
        for key, value in (
            ("models_loaded", None),
            ("generative_calls", 1),
            ("peak_tree_rss_kib", 0),
            ("steps_used", 2),
            ("no_matches", []),
        ):
            reply = refusal()
            reply["execution"][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                trial.verify_out(reply, trial.BOX, "fixture")
        for key, value in (
            ("revision", "other"),
            ("model", "other"),
            ("capability", "extract_entities"),
            ("peak_tree_rss_kib", 10),
        ):
            reply = refusal()
            reply["execution"]["no_matches"][0][key] = value
            with self.subTest(key=key), self.assertRaises(ValueError):
                trial.verify_out(reply, trial.BOX, "fixture")

    def test_selection_is_not_delivery(self):
        (row,) = records.no_match_replay()
        (old,) = [r for r in records.open_images() if r.scope.capability == trial.BOX]
        self.assertEqual(row.decisions.selection, 1)
        self.assertEqual(row.score, old.score)
        self.assertEqual(row.scope.partition, old.scope.partition)
        self.assertEqual(row.score, 212 / 256)
        self.assertEqual(old.decisions.selection, 212 / 256)
        self.assertEqual(row.decisions.failures, 44)
        self.assertEqual(row.decisions.accepted, 0)
        self.assertIsNone(row.decisions.precision)
        self.assertEqual(row.decisions.traced, 256)
        self.assertIn("no_independent_evaluation", row.blockers())
        self.assertNotEqual(row.engine, old.engine)

    def test_replay_scope(self):
        source = HERE / "results/no-match.json"
        report = json.loads(source.read_text())
        audit = json.loads((HERE / "results/no-match-audit.json").read_text())
        self.assertEqual(audit["study"], digest(source))
        self.assertEqual(audit["corrected_envelopes"], 44)
        self.assertEqual(report["controls"], {"abstain": 44, "ok": 3})
        self.assertEqual(report["entity"]["status"], "abstain")
        self.assertEqual(report["entity"]["answer"], seal([]))
        self.assertEqual(report["entity"]["matches"], 0)
        self.assertTrue(report["entity"]["control"])
        self.assertFalse(report["promotion"])

    def test_no_lost_refusal(self):
        read = records.read

        def tamper(path):
            result = read(path)
            if path.name == "no-match.json":
                result["controls"]["abstain"] -= 1
            return result

        with (
            patch.object(records, "read", tamper),
            self.assertRaisesRegex(ValueError, "No-match replay counts"),
        ):
            list(records.no_match_replay())
