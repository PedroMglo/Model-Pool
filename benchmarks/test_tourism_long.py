"""Audit recursive forecasts without loading local receipts or real targets."""

import unittest
from unittest.mock import patch

import tourism_long as trial
import tourism_long_score as score
from check import HERE, LOCK, digest
from squad_context import read


class LongForecast(unittest.TestCase):
    def test_population_and_pins(self):
        plan = read(trial.PLAN)
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(plan["pilot"], digest(trial.old.PLAN))
        self.assertEqual(
            plan["wheel"], read(HERE / "results/rebuilt-compound.json")["tested"]
        )
        for f, h in plan["helpers"].items():
            self.assertEqual(digest(HERE / f), h)
        pilot = read(trial.old.PLAN)
        for f, ids in plan["subset"].items():
            self.assertEqual(len(set(ids)), trial.N)
            self.assertEqual(ids, pilot["inventory"][f]["included"][: trial.N])

    def test_no_actuals_in_recursive_input(self):
        x = list(range(72))
        for mode in trial.MODES:
            a = trial.request(x, mode, 4, 71)
            self.assertEqual(a["horizon"], 8 if mode == trial.DIRECT else 2)
            v = trial.advance(x, [300, 301])
            self.assertEqual(v, x[2:] + [300, 301])
            b = trial.request(v, mode, 4, 71)
            self.assertEqual(b["capacity"], 71)
            self.assertEqual(a["values"], list(range(72)))
        with self.assertRaises(ValueError):
            trial.request(x + [300, 301], trial.DIRECT, 4, 71)

    def test_check_recursive_input_before_replay(self):
        x = list(range(72))
        m = trial.DIRECT
        request = trial.request(x, m, 4, 71)
        row = {
            "seconds": 1,
            "results": {
                m: [
                    {
                        "input": trial.seal({**request, "values": x[1:] + [81]}),
                        "seconds": 0.1,
                        "parity": [True, True],
                        "peak": 10,
                    }
                ]
            },
        }
        with (
            patch.object(trial, "MODES", (m,)),
            patch.object(score, "forecast") as replay,
        ):
            with self.assertRaisesRegex(ValueError, "Inputs"):
                score.audit(x, 4, row, False)
            replay.assert_not_called()

    def test_known_semester_excluded_from_primary(self):
        arms = {}
        for m in trial.MODES:
            pts = [0, 0] + [1 if m == trial.old.PAIR else 0] * 6
            width = 8 if m == trial.DIRECT else 2
            arms[m] = [
                {"point": pts[i : i + width], "seconds": 1, "selected": ["last"]}
                for i in range(0, 8, width)
            ]
        rows = {"one": {"results": arms, "seconds": 12}}
        a = score.summarize(rows, {"one": [1] * 8}, 4)
        b = score.summarize(rows, {"one": [0, 0] + [1] * 6}, 4)
        self.assertEqual(a["pair_error_reduction"], b["pair_error_reduction"])
        self.assertEqual(a["pair_error_reduction"][trial.DIRECT]["delta"], 200)
        self.assertEqual(a["methods"][trial.old.PAIR]["smape_all"], 50)
        self.assertEqual(b["methods"][trial.old.PAIR]["smape_all"], 0)

    def test_published_comparisons(self):
        report = read(HERE / "results/tourism-long.json")
        self.assertEqual(report["plan"], digest(trial.PLAN))
        self.assertEqual(set(report["results"]), set(trial.old.SOURCES))
        for result in report["results"].values():
            self.assertEqual(result["series"], trial.N)
            self.assertLessEqual(result["max_case_seconds"], trial.SECONDS)
            methods = result["methods"]
            self.assertEqual(set(methods), set(trial.MODES))
            for m, r in methods.items():
                self.assertEqual(r["calls"], trial.N * (1 if m == trial.DIRECT else 4))
                self.assertAlmostEqual(r["smape_all"], sum(r["smape_half_year"]) / 4)
                self.assertAlmostEqual(
                    r["smape_unseen"], sum(r["smape_half_year"][1:]) / 3
                )
                if m != trial.old.PAIR:
                    diff = result["pair_error_reduction"][m]
                    self.assertEqual(
                        diff["improved"] + diff["worse"] + diff["unchanged"], trial.N
                    )
                    self.assertAlmostEqual(
                        diff["delta"],
                        r["smape_unseen"] - methods[trial.old.PAIR]["smape_unseen"],
                    )

    def test_pilot_recount(self):
        import tourism_long_audit as audit

        report = read(audit.REPORT)
        recount = read(HERE / "results/tourism-long-audit.json")
        self.assertEqual(recount["report"], digest(audit.REPORT))
        self.assertEqual(recount["pilot"], digest(audit.PILOT))
        self.assertEqual(recount["helper"], digest(HERE / "tourism_score.py"))
        self.assertEqual(recount["script"], digest(HERE / "tourism_long_audit.py"))
        self.assertEqual(set(recount["counts"]), set(trial.old.SOURCES))
        for f, r in recount["counts"].items():
            stats = report["results"][f]["pair_error_reduction"]
            self.assertEqual(r["pilot_checked"], trial.N * len(trial.old.MODES))
            self.assertLessEqual(r["pilot_points_equal"], r["pilot_checked"])
            self.assertEqual(r["wins_over_single"], stats[trial.old.SINGLE]["improved"])
            self.assertEqual(r["wins_over_direct"], stats[trial.DIRECT]["improved"])
            self.assertLessEqual(r["unique_best"], r["wins_over_both"])
            self.assertLessEqual(r["wins_over_both"] + r["loses_to_both"], trial.N)
