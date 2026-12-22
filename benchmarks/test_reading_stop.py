"""Audit conditional retrieval receipts without weights, network or corpora."""

import json
import unittest

import meeting_dispersion
import meeting_pairs
import meeting_stop
import reading_stop_score as score
from check import HERE, LOCK, digest


def read(name):
    return json.loads((HERE / name).read_text())


class ReadingStop(unittest.TestCase):
    def receipt(self, name):
        path = name + "-plan.json"
        plan = read(path)
        result = read("results/" + name + ".json")
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(result["plan"], digest(HERE / path))
        for k, v in plan["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        self.assertEqual(len(result["seal"]), 64)
        return plan, result

    def test_questions(self):
        plan, data = self.receipt("reading-stop")
        self.assertEqual(plan["adapter"], digest(HERE / "reading_stop.py"))
        self.assertEqual(plan["base"], digest(HERE / "squad_context.py"))
        self.assertEqual(data["scorer"], digest(HERE / "reading_stop_score.py"))
        self.assertEqual(
            plan["development"], digest(HERE / "results/squad-context.json")
        )
        self.assertEqual(plan["policy_stop"], score.stop_policy())
        self.assertEqual(len(data["cases"]), plan["articles"])
        self.assertEqual(score.compare(data["cases"]), data["direct"])
        for i, c in enumerate(data["cases"]):
            self.assertLess(c["seconds"], plan["case_seconds"])
            self.assertEqual(c["parity"], [True] * 3 if i % 12 == 0 else [])
            for r in c["arms"].values():
                self.assertLessEqual(r["steps"], plan["policy"]["max_steps"])
            if c["stopped"]:
                self.assertEqual(
                    c["arms"]["stop"]["first"], c["arms"]["lexical"]["first"]
                )
                self.assertEqual(
                    c["arms"]["stop"]["context"], c["arms"]["lexical"]["context"]
                )
        self.assertEqual(data["gates"], score.gates(data["direct"], data["screen"]))
        self.assertTrue(all(data["gates"].values()))
        self.assertEqual(data["direct"]["delta"]["saved_loads"], 16)
        self.assertEqual(data["direct"]["stops"]["stops"], 15)

    def test_screen(self):
        plan, data = self.receipt("reading-stop")
        r = score.rates(data["articles"])
        self.assertEqual(r, data["screen"])
        self.assertEqual(len(data["articles"]), plan["articles"])
        self.assertEqual(r["n"], plan["unused"])
        self.assertEqual(
            (r["n"], r["stops"], r["first"], r["context"]), (10521, 3935, 3876, 3895)
        )
        for article in data["articles"]:
            self.assertTrue(
                0
                <= article["first"]
                <= article["context"]
                <= article["paragraph"]
                <= article["stops"]
                <= article["n"]
            )

    def test_no_stops(self):
        totals = score.rates(
            [{"n": 4, "stops": 0, "first": 0, "context": 0, "paragraph": 0}]
        )
        self.assertIsNone(totals["context_precision"])
        self.assertFalse(
            score.gates(read("results/reading-stop.json")["direct"], totals)[
                "all_precision"
            ]
        )
        self.assertIsNone(
            meeting_stop.summarize(
                [{"unit": 0, "stopped": False, "steps": 1, "loads": 0}]
            )["precision"]
        )

    def test_partial_turns(self):
        lines, ranges = meeting_stop.document([" a \t bc "] + ["de"] * 7 + ["xyz"])
        self.assertEqual(lines, ["a bc" + " de" * 7, "xyz"])
        self.assertEqual(meeting_stop.touched([[0, 1, 3, 5]], ranges), {0})
        self.assertEqual(meeting_stop.touched([[0, 1, 4, 5]], ranges), set())
        self.assertEqual(
            meeting_stop.touched([[0, 1, 3, 6], [1, 2, 1, 2]], ranges), {0, 1, 8}
        )

    def test_meeting_transfer(self):
        plan, data = self.receipt("meeting-stop")
        self.assertEqual(plan["rule"], read("reading-stop-plan.json")["policy_stop"])
        self.assertEqual(plan["source"], digest(HERE / "media-files.json"))
        self.assertEqual(plan["queries"], len(data["cases"]))
        for split, r in data["splits"].items():
            self.assertEqual(
                meeting_stop.summarize(
                    [v for v in data["cases"] if v["split"] == split]
                ),
                r,
            )
        r = meeting_stop.summarize(data["cases"])
        self.assertEqual(r, data["all"])
        self.assertEqual((r["steps"], r["loads"], r["errors"]), (847, 0, {}))
        self.assertEqual((r["stops"], r["context"], r["any_interval"]), (41, 29, 4))
        self.assertEqual(r["precision"] >= 0.98, data["threshold_met"])
        self.assertFalse(data["threshold_met"])

    def test_reading_budget(self):
        lead, left, right = [1, 2, 0, 9], [0, 1, 0, 4], [2, 3, 7, 9]
        long, short = [5, 6, 0, 5], [4, 5, 0, 1]
        original = [left, lead, right]
        choose = meeting_dispersion.choose
        self.assertEqual(choose(original, [lead, long]), original)
        self.assertEqual(choose(original, [lead, long, short]), [lead, short, long])
        self.assertEqual(choose(original, [lead, short]), [left, lead, short])
        with self.assertRaises(ValueError):
            choose(original, [short])

    def test_meeting_dispersion(self):
        report = read("results/meeting-dispersion.json")
        self.assertEqual(report["adapter"], digest(HERE / "meeting_dispersion.py"))
        self.assertEqual(report["protocol"], LOCK)
        self.assertEqual(
            report["sources"],
            [read(f"results/meeting-{k}.json")["seal"] for k in ("stop", "pairs")],
        )
        for name, n in (("all", 847), ("test", 129), ("stop", 41), ("pool", 41)):
            r = report["groups"][name]
            self.assertEqual(r["n"], n)
            self.assertLessEqual(r["max_extra_chars"], 0)
            self.assertLessEqual(r["ranked"]["chars"], r["adjacent"]["chars"])
            for k in ("hit", "contained", "f1"):
                delta = r["comparison"][k]
                self.assertEqual(
                    delta["improved"] + delta["unchanged"] + delta["worse"], n
                )
                self.assertAlmostEqual(
                    delta["delta"],
                    (r["ranked"][k] - r["adjacent"][k]) / (1 if k == "f1" else n),
                )
            self.assertGreater(r["ranked"]["hit"], r["adjacent"]["hit"])
            self.assertLess(r["ranked"]["contained"], r["adjacent"]["contained"])

    def test_meeting_pairs(self):
        plan, data = self.receipt("meeting-pairs")
        self.assertEqual(plan["source"], digest(HERE / "results/meeting-stop.json"))
        stops = [r for r in read("results/meeting-stop.json")["cases"] if r["stopped"]]
        self.assertEqual(len(stops), plan["n"])
        self.assertEqual(data["summary"], meeting_pairs.compare(data["cases"]))
        for r, v in zip(stops, data["cases"], strict=True):
            self.assertEqual(r["split"], v["split"])
            for k in ("first", "context", "contained", "steps", "loads"):
                self.assertEqual(r[k], v["stop"][k])
            for arm in ("pool", "stop"):
                self.assertLessEqual(v[arm]["steps"], plan["policy"]["max_steps"])
