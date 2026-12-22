"""Audit aggregate line counts and the boundary between joint and direct work."""

import json
import unittest

from check import HERE, LOCK, digest


def read(name):
    return json.loads((HERE / name).read_text())


class Compound(unittest.TestCase):
    def test_inventory(self):
        manifest = read("compound-files.json")
        self.assertEqual(manifest["protocol"], LOCK)
        self.assertEqual(manifest["adapter"], digest(HERE / "compound_inventory.py"))
        c2 = manifest["C02"]
        self.assertEqual(c2["development"], {"easy": 3, "hard": 7})
        self.assertFalse(c2["other_tasks"]["acquired"])
        self.assertNotIn(c2["other_tasks"]["file"], c2["files"])
        c3 = manifest["C03"]["groups"]
        self.assertEqual(sum(r["all"] for r in c3.values()), 10000)
        self.assertEqual(sum(r.get("in_scope", 0) for r in c3.values()), 1791)
        self.assertEqual(sum(r.get("insufficient", 0) for r in c3.values()), 111)

    def test_metadata_only(self):
        manifest = read("retrieval-files.json")
        self.assertFalse(manifest["data_acquired"])
        self.assertEqual(manifest["protocol"], LOCK)
        self.assertEqual(manifest["adapter"], digest(HERE / "retrieval_inventory.py"))
        self.assertEqual(manifest["C04"]["splits"]["test"], 300)
        self.assertEqual(len(manifest["R05"]["pair_archives"]), 3)
        tasks = manifest["R04"]["tasks"]
        self.assertEqual(len(tasks), 10)
        configs = [c for t in tasks.values() for c in t["configs"].values()]
        self.assertEqual(len(configs), 20)
        self.assertEqual(sum(c["test_relations"] for c in configs), 162216)

    def test_dab(self):
        from dab_score import strict

        data = read("results/c02-dev.json")
        self.assertEqual(
            data["receipt"]["inventory"], digest(HERE / "compound-files.json")
        )
        self.assertEqual(len(data["tasks"]), 10)
        self.assertNotIn("answers", data)
        self.assertLess(
            data["seconds"] + data["initial_serialization_failure_seconds_upper"],
            data["receipt"]["suite_seconds"],
        )
        self.assertEqual(len(data["audit"]), 10)
        for q in data["audit"]:
            self.assertEqual(q["parity"], [True] * 3)
            self.assertLessEqual(q["matched"], q["scanned"])
            self.assertGreater(q["groups"], 0)
            if q["source"] == "payments.csv":
                self.assertEqual(q["scanned"], 138236)
        self.assertFalse(strict("1871", "-1.00000000000000", "1.00000000000000"))
        self.assertFalse(strict("2697", "X:1.00", "Y:1.00"))
        self.assertTrue(strict("1681", "1, 21", "21,1"))
        self.assertFalse(strict("1681", "1, 21", "21,1,1"))

    def test_context_controls(self):
        from context_review import assess, ranges

        self.assertEqual(ranges([2, 4])["contradictory"], [6, 8])
        y = [1, 2]
        row = {"history": y, "neutral": y, "supplied": y, "contradictory": [3, 4]}
        ids = [("sample", "D", k) for k in range(3)]
        result = assess(
            [(k, {"predictions": row if i < 2 else {}}) for i, k in enumerate(ids)],
            [(k, y if i != 1 else [None, None]) for i, k in enumerate(ids)],
        )["sample"]
        self.assertEqual(result["scored"], 1)
        self.assertEqual(result["missing_targets"], 1)
        self.assertEqual(result["refused"], 1)
        self.assertEqual(result["mae"]["contradictory"], 2)
        self.assertEqual(result["mae"]["neutral"], result["mae"]["history"])

    def test_scored_context(self):
        path = HERE / "results/c03-context.json"
        data = read("results/c03-context.json")
        groups = read("compound-files.json")["C03"]["groups"]
        audit = read("results/c03-units.json")
        self.assertEqual(audit["original"], digest(path))
        self.assertEqual(audit["adapter"], digest(HERE / "context_scale.py"))
        self.assertEqual(audit["historical_adapter"], data["receipt"]["adapter"])
        self.assertEqual(
            sum(r["restored_matches"] for r in audit["groups"].values()), 1791
        )
        self.assertEqual(
            sum(r["unscaled_matches"] for r in audit["groups"].values()), 12
        )
        self.assertEqual(data["models_loaded"] + data["generative_calls"], 0)
        self.assertEqual(data["traces"], 4 * data["predicted"] + 3 * data["parity"])
        self.assertLess(data["case_max"], data["receipt"]["case_seconds"])
        self.assertEqual(
            set(data["groups"]), {k for k, g in groups.items() if g.get("in_scope", 0)}
        )
        for k, r in data["groups"].items():
            self.assertEqual(r["n"], groups[k]["in_scope"])
            self.assertEqual(r["refused"], groups[k]["insufficient"])
            self.assertEqual(r["scored"] + r["missing_targets"] + r["refused"], r["n"])
            self.assertEqual(r["mae"]["neutral"], r["mae"]["history"])
            if r["scored"]:
                for mode, delta in r["improvement"].items():
                    self.assertAlmostEqual(
                        delta["delta"],
                        r["mae"]["history"] - r["mae"][mode],
                        delta=max(1e-8, r["mae"]["history"] * 1e-10),
                    )

    def test_scale_conversion(self):
        from context_scale import restore

        self.assertEqual(restore([10, None, 20, 19, 16], [-50, 150]), [5, 25])
        self.assertEqual(restore([-4, -2, 0], [25, 50]), [-3, -2])
        for y, levels in (([None], [0, 1]), ([2, 2], [0, 100]), ([1, 2], [99, 50])):
            with self.assertRaises(ValueError):
                restore(y, levels)

    def test_scenario_controls(self):
        report = read("results/scenario-controls.json")
        pin = report["receipt"]
        self.assertEqual(pin["adapter"], digest(HERE / "scenario_controls.py"))
        for name, sha in pin["helpers"].items():
            self.assertEqual(digest(HERE / name), sha)
        self.assertEqual(report["cases"], report["parity"])
        self.assertEqual(report["traces"], 7 * report["cases"])
        self.assertEqual(report["changed"], 12)
        self.assertEqual(report["distinct_projections"], 12)


class ModalityReview(unittest.TestCase):
    def test_control_history_and_parity(self):
        from modality_analysis import summarize

        path = HERE / "results"
        report = json.loads((path / "modality-audit.json").read_text())
        self.assertEqual(report["adapter"], digest(HERE / "modality_analysis.py"))
        trials = report["runs"]
        self.assertEqual(set(trials), {"controls", "new", "replay"})
        for name, run in trials.items():
            self.assertEqual(run, summarize(path / f"modality-{name}.json"))
            for lang, r in run["languages"].items():
                self.assertEqual(r["consistent_order"], 8)
                for mode in ("both", "reverse"):
                    s = r["scores"][mode]
                    self.assertEqual(s["conflicts"], 4)
                    self.assertEqual(s["joint_traces"], 8)
                    if name == "controls" and lang == "pt":
                        self.assertEqual(s["conflicts_accepted"], 4)
                    else:
                        self.assertEqual(s["conflicts_refused"], 4)
                        self.assertEqual(s["conflicts_accepted"], 0)
                    if name != "controls" and lang == "pt":
                        self.assertEqual(s["coverage"], 0)
                        self.assertIsNone(s["precision"])
        parity = json.loads((path / "modality-parity.json").read_text())
        self.assertEqual(parity["source"], trials["new"]["source"])
        self.assertEqual(parity["adapter"], digest(HERE / "modality_parity.py"))
        self.assertEqual(len(parity["cases"]), 4)
        for row in parity["cases"]:
            self.assertEqual(set(row["audits"]), {"pt", "en", "cli"})
            for result in row["audits"].values():
                self.assertEqual(result["status"], "abstain")
                self.assertEqual(result["decision"], row["methods"]["both"]["decision"])
