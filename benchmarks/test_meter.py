"""Cross-check numerical tools, linguistic replay and diagnostic boundaries."""

import math
import unittest

import meter_records as records
import meter_replay as replay
import meter_score as score
import meter_trial as trial
from additional_records import read


class Meter(unittest.TestCase):
    def test_window_separation(self):
        self.assertGreaterEqual(trial.STARTS[0] - 96, 840)
        self.assertTrue(
            all(b - a >= 102 for a, b in zip(trial.STARTS, trial.STARTS[1:]))
        )
        seq = list(range(96))
        changed = trial.inputs(seq, 50, "detect_anomalies", True)["matrix"]
        self.assertEqual([i for i, x in enumerate(seq) if changed[i] != [x]], [48])
        self.assertEqual(seq[48], 48)
        with self.assertRaises(ValueError):
            trial.inputs(seq, 50, "forecast", True)

    def test_rate_cdf_independent(self):
        p = 1 - math.sqrt(0.975)
        q = 1 - math.sqrt(0.025)
        row = {"alpha": 1, "beta": 2, "mean": 1 / 3, "interval_95": [p, q]}
        score.check_rate(row, [0])
        for bad in (
            {"alpha": 2},
            {"mean": 1 / 2},
            {"interval_95": [q, p]},
            {"interval_95": [0, 1]},
        ):
            with self.assertRaises(ValueError):
                score.check_rate({**row, **bad}, [0])

    def test_position_and_boundary(self):
        row = {"bounds": [-47.5, 142.5], "anomalies": [{"record": 96, "value": 143}]}
        self.assertEqual(score.tukey(row, [*range(95), 143]), [95])
        with self.assertRaises(ValueError):
            score.tukey(row, [*range(95), 142.5])
        p = [0, 5, 4, 0, 9, 0]
        r = {"capacity": 4, "headroom": [4, -1, 0, 4, -5, 4], "exceeded_steps": [2, 5]}
        score.headroom(r, p, 4)
        with self.assertRaises(ValueError):
            score.headroom({**r, "exceeded_steps": [2, 3, 5]}, p, 4)

    def test_no_credit_for_prior_flags(self):
        items = [
            {"target": x} for x in [True, True, False, True, False, False, True, False]
        ]
        self.assertEqual(records.metric("anomalies", items)[2], 0.25)
        with self.assertRaises(ValueError):
            records.metric("anomalies", items[:-1])

    def test_replay_changed_prompt_rejected(self):
        old = read(trial.PLAN)
        with self.assertRaises(ValueError):
            replay.plan(old, {**old, "engine": "b" * 64, "prompts": {}})

    def test_modified_observation_or_cost_rejected(self):
        base = read(trial.REPORT)
        plan = read(replay.PLAN)
        for change in (
            lambda r: r["cost"].update(seconds=0),
            lambda r: r["items"][1].update(language=False),
            lambda r: r["items"][0].update(selected=False),
            lambda r: r["items"][2].update(workers=0),
            lambda r: r["items"][3]["future"].update(actual=None),
            lambda r: r["items"].pop(),
        ):
            data = read(replay.REPORT)
            change(data["groups"]["pt"]["steel"]["capacity_plan"])
            with self.assertRaises(ValueError):
                records.audit(data, plan, base)

    def test_diagnostic_only(self):
        rows = list(records.records())
        self.assertEqual(len(rows), 40)
        self.assertEqual(len({r.key for r in rows}), 40)
        self.assertEqual(sum(r.cases for r in rows), 896)
        self.assertEqual(
            sum(r.decisions.failures for r in rows if r.scope.split == "diagnostic"), 8
        )
        for r in rows:
            self.assertIn("no_independent_evaluation", r.blockers())
            self.assertEqual(r.scope.channel, "ask")
            self.assertEqual(
                r.decisions.accepted,
                r.cases if r.scope.capability == "capacity_plan" else 0,
            )
            if r.scope.split == "replay":
                self.assertEqual(r.decisions.failures, 0)
                self.assertEqual(r.decisions.selection, 1)

    def test_presented_values_checked(self):
        from meter_display import check_text

        out = {"answer": "Previsão 2, 1", "result": {"forecast": [1, 2]}}
        self.assertFalse(check_text("forecast", True, out))
        with self.assertRaises(ValueError):
            check_text("forecast", True, {**out, "answer": "column = None"})
        out = {
            "answer": "Review indices (zero-based) — 0",
            "result": {"anomalies": [0]},
        }
        self.assertTrue(check_text("detect_anomalies", False, out))
        self.assertFalse(check_text("detect_anomalies", True, out))

    def test_display_receipt(self):
        from check import HERE, digest
        from meter_display import REPORT

        data = read(REPORT)
        scope = data["scope"]
        self.assertFalse(data["promotion"])
        self.assertEqual(scope["audit"], digest(HERE / "meter_display.py"))
        self.assertEqual(scope["records"], digest(HERE / "meter_records.py"))
        self.assertEqual(scope["previous"], records.SECOND)
        self.assertEqual(scope["requests"], read(replay.PLAN)["requests"])
        self.assertEqual(
            scope["worker_wheel"],
            read(HERE / "results/offline-metertext.json")["installation"]["candidate"][
                "wheel"
            ],
        )
        for lang in ("pt", "en"):
            self.assertEqual(
                data["summary"][lang]["verified"],
                {c: 64 if c in records.DETECTORS else 32 for c in trial.PROMPTS},
            )
            self.assertEqual(
                data["lock"]["files"][lang]["events"],
                {"server": 1, "started": 161, "worker": 160},
            )
