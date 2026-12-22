"""Cross-check catalogue ablations without loading any speech or transcripts."""

import unittest
from unittest.mock import patch

import minds_replay as replay
import minds_trial as trial
import minds_vectors as build
from additional_records import RESULTS, spoken_requests
from check import HERE, digest
from squad_context import read

from model_pool_mcp.open_set import open_set


class Transcripts(unittest.TestCase):
    def test_grouped_split(self):
        texts = {
            "pt-PT/1": "O texto",
            "pt-PT/2": "  o   TEXTO ",
            "en-US/1": "O texto",
            "pt-PT/3": "Outro pedido",
        }
        observed = []
        for i in range(5):
            support, test = trial.folds(texts, "pt-PT", i)
            self.assertEqual("pt-PT/1" in support, "pt-PT/2" in support)
            self.assertEqual(set(support) & set(test), set())
            self.assertNotIn("en-US/1", test + support)
            observed.extend(test)
        self.assertEqual(sorted(observed), ["pt-PT/1", "pt-PT/2", "pt-PT/3"])
        with self.assertRaisesRegex(ValueError, "Repeat"):
            trial.one(texts, ["pt-PT/1"], ["pt-PT/2"], {"pt-PT/1": 0}, {})

    def test_outside_has_no_omission_cost(self):
        rows = [
            {"supported": True, "intent": 1, "labels": {"v": 1}},
            {"supported": True, "intent": 2, "labels": {"v": None}},
            {"supported": False, "intent": 0, "labels": {"v": None}},
            {"supported": False, "intent": 0, "labels": {"v": 1}},
        ]
        report = trial.measure(rows, "v")
        self.assertEqual(report["cost"]["10"], 11)
        self.assertEqual(report["pooled_precision"], 0.5)
        self.assertEqual(report["pooled_coverage"], 0.5)
        self.assertEqual(sum(trial.loss(r, "v") for r in rows), 11)

    def test_minds_ledger_and_pair_check(self):
        self.assertEqual(read(trial.PLAN), trial.plan())
        self.assertEqual(read(build.PLAN)["withheld"], build.withheld())
        rows = list(spoken_requests())
        self.assertEqual(len({r.key for r in rows}), 114)
        self.assertTrue(all(r.blockers() for r in rows))
        groups = {}
        for row in rows:
            groups.setdefault((row.scope.language, row.configuration), []).append(row)
        for (locale, name), items in groups.items():
            arm, method = name.split(".", 1)
            raw = read(replay.SOURCE)["views"][locale][arm]["methods"][method]
            if arm == "closed":
                self.assertEqual(len(items), 1)
                self.assertEqual(items[0].cases, build.SIZES[locale])
            else:
                data = open_set(*items, 10)
                self.assertEqual(data["pooled"]["precision"], raw["pooled_precision"])
                self.assertEqual(data["pooled"]["coverage"], raw["pooled_coverage"])
                self.assertEqual(data["loss"]["total"], raw["cost"]["10"])

    def test_missing_fold_is_rejected(self):
        data = read(replay.SOURCE)
        data["views"]["pt-PT"]["open"]["folds"].pop()
        with (
            patch(
                "additional_records.read",
                side_effect=lambda p: data if p == replay.SOURCE else read(p),
            ),
            self.assertRaises(ValueError),
        ):
            list(spoken_requests())

    def test_transport_receipt(self):
        report = read(RESULTS / "minds-replay.json")
        pin = read(replay.PLAN)
        self.assertEqual(
            pin["installation"], digest(RESULTS / "offline-rankfusion.json")
        )
        self.assertEqual(pin["adapter"], digest(HERE / "minds_replay.py"))
        self.assertEqual(
            pin["implementation"],
            digest(HERE.parent / "src/model_pool_mcp/rank_fusion.py"),
        )
        self.assertEqual(pin["inputs"], read(replay.SOURCE)["proposals"])
        self.assertEqual(pin["source"], digest(replay.SOURCE))
        self.assertEqual(pin["rules"], digest(trial.PLAN))
        self.assertEqual(report["plan"], digest(replay.PLAN))
        self.assertEqual(report["controls"], 120)
        self.assertEqual(report["cases"], 4668)
        self.assertEqual(report["models"] + report["generations"], 0)
        self.assertFalse(report["promotion"])
        self.assertTrue(0 < report["seconds"] <= pin["seconds"])
        self.assertEqual(len(report["groups"]), 8)
        for lang, size in build.SIZES.items():
            for arm in trial.ARMS:
                for method in ("pair", "reserved"):
                    stats = report["groups"][f"{lang}.{arm}.{method}"]
                    self.assertEqual(stats["n"], size)
                    self.assertTrue(
                        0 < stats["p50"] <= stats["p95"] <= stats["max"] <= 60
                    )

    def test_presentation_change_keeps_replayed_rankings(self):
        failed = read(RESULTS / "daily-rankfusion-dev.json")
        self.assertEqual(len(failed["failed"]), 4)
        self.assertEqual({row[1] for row in failed["failed"]}, {"daily.py"})
        dev, final = read(RESULTS / "daily-rankreply.json")
        for r in (dev, final):
            self.assertEqual(r["passed"], r["n"])
            self.assertFalse(r["failed"])
        self.assertEqual(dev["receipt"]["evaluator"], failed["receipt"]["evaluator"])
        pin = read(HERE / "minds-repeat-plan.json")
        self.assertEqual(
            pin["installation"], digest(RESULTS / "offline-rankreply.json")
        )
        self.assertEqual(pin["repeat_adapter"], digest(HERE / "minds_repeat.py"))
        self.assertEqual(pin["original"], digest(RESULTS / "minds-replay.json"))
        after = read(RESULTS / "minds-repeat.json")
        before = read(RESULTS / "minds-replay.json")
        self.assertEqual(after["plan"], digest(HERE / "minds-repeat-plan.json"))
        for k in ("sealed", "cases", "controls", "models", "generations", "version"):
            self.assertEqual(after[k], before[k])
