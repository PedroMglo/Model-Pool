"""Preserve original scores separately from the compound-unit regression."""

import unittest

import pressure_probe
from check import HERE, digest
from units_trial import NAMES, b


class PressureControls(unittest.TestCase):
    def test_existing_proposals_only(self):
        old, new = (
            b.read(HERE / "results" / ("pressure-" + tag + ".json"))
            for tag in ("before", "after")
        )
        self.assertTrue(old["original"])
        self.assertFalse(new["original"])
        self.assertNotEqual(old["comparator"], new["comparator"])
        for doc in (old, new):
            self.assertEqual(doc["script"], digest(HERE / "pressure_replay.py"))
            self.assertFalse(doc["promotion"])
        for study in ("scale", "units"):
            previous, current = [doc["studies"][study] for doc in (old, new)]
            self.assertEqual(
                current["source"], digest(HERE / "results" / (study + ".json"))
            )
            self.assertEqual(previous["source"], current["source"])
            for view in ("clean", "changed"):
                for name in NAMES:
                    a, z = [g["results"][view][name] for g in (previous, current)]
                    self.assertEqual(z["proposed"], a["proposed"])
                    self.assertEqual(
                        z["correct"], a["correct"] + z["added_true"] - z["removed_true"]
                    )
                    self.assertEqual(
                        z["wrong"], a["wrong"] + z["added_false"] - z["removed_false"]
                    )
                    self.assertEqual(z["added_false"] + z["removed_true"], 0)
                    self.assertEqual(
                        z["removed_false"],
                        16 if study == "scale" and view == "changed" else 0,
                    )

    def test_mcp_probe(self):
        old, new = [
            b.read(HERE / "results" / ("pressure-" + tag + ".json"))
            for tag in ("old", "new")
        ]
        self.assertEqual(old["engine"], b.read(HERE / "units-plan.json")["engine"])
        self.assertNotEqual(old["engine"], new["engine"])
        self.assertEqual(old["accepted"], list(range(6)))
        self.assertEqual(new["accepted"], [1, 3, 5])
        self.assertEqual(new["trace"]["compared"], 6)
        self.assertEqual(
            [x["source_line"] for x in new["trace"]["conflicts"]], [1, 3, 5]
        )
        for doc, tag in [(old, "before"), (new, "after")]:
            self.assertEqual(doc["script"], digest(HERE / "pressure_probe.py"))
            self.assertEqual(
                doc["quantities"],
                b.read(HERE / "results" / ("pressure-" + tag + ".json"))["comparator"],
            )
            self.assertEqual(doc["proposed"], list(range(len(pressure_probe.PAIRS))))
            self.assertEqual(doc["calls"]["e5-small.guard"]["parity"], 3)
            for call in doc["calls"].values():
                self.assertEqual(
                    (call["steps"], call["loads"], call["denials"]), (3, 2, 2)
                )
            self.assertFalse(doc["promotion"])
