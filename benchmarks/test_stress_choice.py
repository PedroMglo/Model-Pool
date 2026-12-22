"""Audit held-out choices, new source counts and matched diagnostic evidence."""

import json
import unittest
from unittest.mock import patch

import choice_records as records
import stress_choice as study
import stress_score
from check import HERE, LOCK, digest
from choice_transfer_score import assess, conflicts, count_pass

from model_pool_mcp.qualification import SelectionLimits, select_with_stress


class StressTransfer(unittest.TestCase):
    def test_conflict_groups_keep_shared_errors(self):
        outputs = {
            "e5-small": {"links": [[0, 1], [1, 0], [2, 2]]},
            "paraphrase-minilm": {"links": [[0, 1], [1, 3]]},
        }
        for k in ("cascade", "assignment", "adaptive", "consensus", "dual_cosine"):
            outputs[k] = {"links": [[0, 1], [1, 0], [3, 3]]}
        groups = conflicts(list("abcd"), list("abcd"), outputs)
        self.assertEqual(set(groups), {"agree", "disagree", "one", "neither"})
        self.assertEqual(groups["agree"]["assignment.wrong"], 1)
        self.assertEqual(groups["one"]["assignment.lost"], 1)
        self.assertEqual(groups["neither"]["assignment.new_correct"], 1)
        self.assertEqual(groups["disagree"]["assignment.wrong"], 1)

    def test_denominators(self):
        outcome = assess(["ok"] * 49 + ["error"] + ["skip"] * 10 + ["absent"] * 20)
        self.assertEqual(outcome["f1"], 98 / 110)
        self.assertTrue(records.audit_method(outcome, 80, 60))
        self.assertFalse(
            records.audit_method(
                assess(
                    ["ok"] * 48 + ["absent_error"] * 2 + ["skip"] * 12 + ["absent"] * 18
                ),
                80,
                60,
            )
        )
        with self.assertRaises(ValueError):
            records.audit_method({**outcome, "on_missing": 1}, 80, 60)
        self.assertEqual(
            count_pass({"a": ["complete"], "b": ["partial"], "c": ["missing"]}), 1
        )

    def test_offline_choices(self):
        data = json.loads((HERE / "results/stress-choice.json").read_text())
        plan = json.loads(study.PLAN.read_text())
        audit = json.loads((HERE / "results/stress-controls.json").read_text())
        self.assertEqual(audit["adapter"], digest(HERE / "stress_controls.py"))
        self.assertEqual(audit["study"], digest(study.PLAN))
        self.assertEqual(audit["wheel"], plan["wheel"])
        controls = audit["controls"]
        self.assertEqual(controls["original"]["choice"], "assignment")
        self.assertEqual(len(controls), 12)
        for name in (
            "missing",
            "duplicate",
            "altered",
            "wrong_split",
            "engine",
            "shared_evidence",
            "shared_partition",
        ):
            self.assertEqual(controls[name], {"error": "invalid_request"})
        for name in ("leak", "missing_cost", "no_audit", "untraced"):
            self.assertEqual(controls[name]["reason"], "stress_veto")
            self.assertIsNone(controls[name]["choice"])
        self.assertEqual(data["plan"], digest(study.PLAN))
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(plan["adapter"], digest(HERE / "stress_choice.py"))
        self.assertEqual(data["scorer"], digest(HERE / "stress_score.py"))
        self.assertTrue(all(digest(HERE / k) == v for k, v in plan["helpers"].items()))
        self.assertFalse(data["promotion"])
        self.assertEqual(plan["profiles"], study.PROFILES)
        for label in plan["profiles"]:
            rows = data["cases"][label]
            self.assertEqual(study.summary(rows), data["summary"][label])
            for row in rows:
                self.assertIn(row["origin"], plan["records"][row["study"]])
                self.assertEqual(
                    set(row["issues"]),
                    set(plan["records"][row["study"]][row["origin"]]),
                )
        self.assertEqual(
            data["summary"]["base"]["stress"],
            {"defer": 6, "fail": 3, "missed": 4, "pass": 5},
        )
        self.assertEqual(data["summary"]["base"]["select"]["pass"], 6)

    def test_optional_limits_preserve_bound(self):
        raw = {
            "score_limit": 0.8,
            "minimum_coverage": 0.5,
            "max_p95_ms": 10000,
            "max_peak_mib": None,
        }
        self.assertEqual(
            stress_score.limits("latency", "link_f1", raw)["max_p95_ms"], 10000
        )
        for other in (
            {"max_p95_ms": None},
            {"max_p95_ms": 10001},
            {"max_peak_mib": 0},
            {"score_limit": 0.79},
        ):
            with self.assertRaises(ValueError):
                stress_score.limits("latency", "link_f1", {**raw, **other})

    def test_transfer(self):
        rows = list(records.records())
        self.assertEqual(len(rows), 81)
        self.assertEqual(len({r.key for r in rows}), 81)
        self.assertTrue(all("missing_audit" in r.blockers() for r in rows))
        self.assertTrue(all(r.decisions.traced == r.cases == 160 for r in rows))
        for view in ("missing", "partial"):
            plan = records.read(records.PLAN)
            from model_pool_mcp.qualification import seal

            other = {
                seal([a["partition"], plan["partition"], view])
                for a in plan["sources"].values()
            }
            subset = [
                r
                for r in rows
                if r.scope.partition in other or r.scope.split == "evaluation"
            ]
            self.assertEqual(len(subset), 54)
            result = select_with_stress(
                subset, SelectionLimits(minimum_coverage=0.5, score_limit=0.8)
            )
            self.assertIsNone(result["choice"])
            self.assertEqual(len(result["origins"]), 3)
            self.assertFalse(result["promotion"])
        with self.assertRaises(ValueError):
            select_with_stress(
                rows, SelectionLimits(minimum_coverage=0.5, score_limit=0.8)
            )

    def test_damaged_receipt(self):
        original = records.read

        def damaged(path):
            data = original(path)
            if path == records.RESULTS_FILE:
                data["results"]["bash"]["missing"]["methods"]["assignment"][
                    "correct"
                ] += 1
            return data

        with patch.object(records, "read", damaged), self.assertRaises(ValueError):
            list(records.records())
