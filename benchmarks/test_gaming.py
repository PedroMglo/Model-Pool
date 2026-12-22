"""Exercise the two-encoder protocol with no private inputs or downloaded models."""

import unittest

import gaming_rank as trial
import gaming_records as records
import math_rank as baseline
from check import digest
from squad_context import read


def ballot():
    return dict(
        zip(trial.SINGLES, [[], list(range(16)), list(range(4, 20))], strict=True)
    )


class PairTrial(unittest.TestCase):
    def test_quota_and_displacement(self):
        row = trial.shortlist(ballot(), 20)
        self.assertEqual(row[trial.ORDINARY][:8], list(range(4, 12)))
        self.assertEqual(row[trial.TARGET], [4, 5, 6, 7, 0, 1, 2, 3])
        data = trial.evaluate(
            {"a": row, "b": row, "c": row}, {"a": {0}, "b": {0, 1}, "c": {9}}
        )
        self.assertEqual(data["units"], 2)
        self.assertEqual(data["versus"][trial.ORDINARY]["improved"], 2)
        self.assertEqual(data["versus"][trial.ORDINARY]["worse"], 1)
        self.assertEqual(data["lost_from_encoders"], 1)
        self.assertFalse(data["signal"])
        self.assertFalse(data["reservation_signal"])

    def test_missing_or_corrupt_encoder(self):
        right = trial.ENCODERS[-1]
        for values in ([], list(range(15)), [1] * 16, list(range(5, 21))):
            with self.assertRaises(ValueError):
                trial.shortlist({**ballot(), right: values}, 20)
        with self.assertRaises(ValueError):
            trial.shortlist({k: v for k, v in ballot().items() if k != right}, 20)

    def test_cannot_infer_from_one_cluster(self):
        row = trial.shortlist(ballot(), 20)
        with self.assertRaisesRegex(ValueError, "independent"):
            trial.evaluate(
                {"a": row, "b": row, "c": row}, {"a": {1}, "b": {1, 2}, "c": {2}}
            )

    def test_two_inputs_only_and_no_historical_drift(self):
        previous = baseline.plan()
        with trial.context():
            row = trial.shortlist(ballot(), 20)
            parts = {"query": ["one", "two"], "passage": list(range(20))}
            requests = list(baseline.requests(parts, [row, row]))
            self.assertEqual(
                [k for k, *_ in requests],
                [trial.TARGET, trial.ORDINARY, trial.ORDINARY, trial.TARGET],
            )
            for method, req, expected, _ in requests:
                spec = req["inputs"]["rank_fusion"]
                self.assertEqual(
                    [x["positions"] for x in spec["lists"]],
                    [row[k] for k in trial.ENCODERS],
                )
                self.assertEqual(spec["reserve"], method == trial.TARGET)
                self.assertEqual(expected, row[method][:8])
        self.assertEqual(baseline.plan(), previous)

    def test_plan_is_bound_to_candidate_and_files(self):
        plan = read(trial.PLAN)
        self.assertEqual(plan, trial.plan())
        self.assertEqual(digest(trial.PLAN), records.PIN)
        self.assertEqual(plan["controls"], list(trial.SINGLES))
        self.assertEqual(plan["primary"], trial.TARGET)
        self.assertEqual(plan["secondary"], trial.ORDINARY)

    def test_aggregate_cannot_promote_and_rejects_tampering(self):
        # Construct a complete diagnostic with no hits. No private inputs needed.
        pin = read(trial.PLAN)
        data = {
            "queries": 1595,
            "positives": 1595,
            "units": 1595,
            "hits": dict.fromkeys(trial.METHODS, 0),
            "versus": {
                m: {
                    "n": 1595,
                    "units": 1595,
                    "improved": 0,
                    "worse": 0,
                    "unchanged": 1595,
                    "delta": 0,
                    "interval": [0, 0],
                }
                for m in trial.METHODS
                if m != trial.TARGET
            },
            "promotion": False,
            "signal": False,
            "reservation_signal": False,
            "both_encoders": 0,
            "changed_membership": 0,
            "lost_from_encoders": 0,
            "beyond_encoders": 0,
            "any_single": 0,
            "team_only": 0,
            "lost_by_team": 0,
        }
        records.audit_pairs(data, pin)
        for key in (
            "signal",
            "reservation_signal",
            "promotion",
            "team_only",
            "both_encoders",
        ):
            with self.assertRaises(ValueError):
                records.audit_pairs({**data, key: True}, pin)
        data["versus"][trial.ORDINARY].update(improved=1, worse=1, unchanged=1593)
        with self.assertRaises(ValueError):
            records.audit_pairs(data, pin)
