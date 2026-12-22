import json
import unittest

from ami_center_records import REPORT, audit, records
from ami_center_score import count, paired, reference


class CenterSpeech(unittest.TestCase):
    def test_midpoint_half_open(self):
        channels = {
            "B": [("b", (10, 10)), ("late", (129, 131)), ("missing", None)],
            "A": [("a", (10, 10)), ("overlap", (9, 12))],
        }
        self.assertEqual(
            reference(channels, 10), (["a", "b", "overlap"], ["overlap", "a", "b"], 1)
        )

    def test_empty_is_deletion(self):
        result = count(["one", "two"], ["one", "two"], [])
        self.assertEqual(result["edits"], 2)
        self.assertEqual(result["deletions"], 2)
        self.assertEqual(result["heard"], 0)

    def test_case_punctuation_and_edits(self):
        result = count(
            ["one", "two", "end"],
            ["one", "two", "end"],
            [[0, 2, "One, three END. Bye!"]],
        )
        self.assertEqual(result["substitutions"], 1)
        self.assertEqual(result["insertions"], 1)
        self.assertEqual(result["deletions"], 0)

    def test_denominator_by_words(self):
        result = paired({"x": (-1, 4), "y": (2, 6)})
        self.assertEqual(result["delta"], 0.1)
        self.assertEqual(result["exhaustive"], [-0.25, 2 / 6])

    def test_descriptive_only(self):
        rows = list(records())
        self.assertEqual(len({r.key for r in rows}), 2)
        for r in rows:
            self.assertEqual(r.scope.split, "diagnostic")
            self.assertEqual(r.cases, 20)
            self.assertIsNone(r.decisions)
            self.assertTrue(r.blockers())

    def test_reject_tampering(self):
        for key in ("group", "time", "miss", "aggregate", "events", "plan"):
            data = json.loads(REPORT.read_bytes())
            row = data["rows"][0]
            if key == "group":
                row["group"] = "1"
            elif key == "time":
                row["adaptive"]["seconds"] = 300
            elif key == "miss":
                row["fixed"]["counts"]["deletions"] += 1
            elif key == "aggregate":
                data["paired"]["delta"] += 1
            elif key == "events":
                data["events"]["socket.connect"] = 1
            else:
                data["receipt"]["revision"] = "wrong"
            with self.subTest(key=key), self.assertRaises(ValueError):
                audit(data)
