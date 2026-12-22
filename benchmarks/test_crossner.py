"""CrossNER metrics, frozen labels, and paired error totals without test data."""

import json
import unittest
from statistics import fmean

from check import HERE, LOCK, digest
from crossner import DOMAINS, dictionary, measure, score


class CrossNER(unittest.TestCase):
    def test_dictionary(self):
        names = {"a": "x", "a b": "xx", "b": "y"}
        self.assertEqual(dictionary("A a b b aa", names), [(2, 5, "xx"), (6, 7, "y")])

    def test_span_and_type(self):
        out = score(
            {"x": [[(0, 1, "a"), (0, 1, "a"), (2, 4, "b"), (5, 6, "a")]]},
            {"x": [[(0, 1, "a"), (2, 3, "b"), (5, 6, "b")]]},
        )
        self.assertEqual(out["micro"], measure(1, 2, 2))
        self.assertEqual(out["macro_f1"], 1 / 3)

    def test_receipt(self):
        inventory = HERE / "crossner-files.json"
        source = HERE / "results/r02-crossner.json"
        spec = json.loads(inventory.read_text())
        data = json.loads(source.read_text())
        pin = data["receipt"]
        self.assertEqual(spec["lock"], LOCK)
        self.assertEqual(pin["lock"], LOCK)
        self.assertEqual(pin["inventory"], digest(inventory))
        self.assertEqual(spec["adapter"], digest(HERE / "crossner.py"))
        self.assertEqual(pin["adapter"], digest(HERE / "crossner_review.py"))
        self.assertEqual(set(spec["data"]), set(DOMAINS))
        self.assertEqual(
            sum(r["test"] for r in spec["data"].values()), data["sentences"]
        )
        for d, row in spec["data"].items():
            labels = row["label_groups"]
            self.assertEqual(len(labels), 2 if d == "science" else 1)
            self.assertEqual([x for g in labels for x in g], list(row["labels"]))
            self.assertTrue(all(0 < len(g) <= 16 for g in labels))
        self.assertEqual(data["calls"], 28)
        self.assertEqual(data["traces"], data["calls"])
        self.assertLess(data["seconds"]["case_max"], pin["case_seconds"])
        diff = json.loads((HERE / "results/r02-delta.json").read_text())
        self.assertEqual(diff["source"], digest(source))
        self.assertEqual(diff["adapter"], digest(HERE / "crossner_delta.py"))
        self.assertEqual(diff["seen_sentences"]["sentences"], 7)
        for k, r in data["metrics"].items():
            self.assertEqual(diff["all"][k], r["micro"])
            self.assertEqual(
                fmean(d["f1"] for d in r["domains"].values()), r["macro_f1"]
            )
            self.assertEqual(
                measure(
                    *(
                        sum(d[t] for d in r["domains"].values())
                        for t in ("tp", "fp", "fn")
                    )
                ),
                r["micro"],
            )
        for r in (
            diff["all"],
            diff["unseen_sentences"],
            diff["seen_sentences"],
            *diff["domains"].values(),
        ):
            for name in ("model", "dictionary"):
                a, b, c = r["joint"], r[name], r["joint_vs_" + name]
                self.assertEqual(a["tp"] - b["tp"], c["recovered"] - c["lost"])
                self.assertEqual(b["fn"], c["both_missed"] + c["recovered"])
                self.assertEqual(a["fp"], c["shared_false"] + c["new_false"])
                self.assertEqual(b["fp"], c["shared_false"] + c["removed_false"])
