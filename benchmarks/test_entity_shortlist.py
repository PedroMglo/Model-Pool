"""Reconcile retrospective review proposals, never the underlying private text."""

import json
import unittest

from check import HERE, digest

from examples.entity_shortlist import shortlist


def read(name):
    return json.loads((HERE / f"results/{name}.json").read_text())


class TextualShortlist(unittest.TestCase):
    def test_support_outranks_earlier_reserve(self):
        requests = [
            ("ABC", [], [(0, 3, "x")], set()),
            (
                "? 8 Á",
                [],
                [(0, 1, "x"), (2, 3, "x"), (4, 5, "x")],
                {("?", "x"), ("Á", "x")},
            ),
        ]
        strong = {"row": 1, "span": (4, 5, "x"), "supported": True}
        self.assertEqual(shortlist(requests, limit=3), [strong])
        self.assertEqual(shortlist(requests, limit=1, require_support=False), [strong])
        all_rows = shortlist(requests, limit=4, require_support=False)
        self.assertEqual([x["row"] for x in all_rows], [1, 0, 1])
        self.assertEqual(all_rows[-1]["span"], (2, 3, "x"))
        self.assertEqual(requests[0][1], [])

    def test_reject_invalid_policy_and_preserve_existing_spans(self):
        for limit in (-1, True, 0.5):
            with self.assertRaises(ValueError):
                shortlist([], limit=limit)
        with self.assertRaises(ValueError):
            shortlist([], limit=1, require_support=0)
        rows = [("Porto", [(0, 5, "place")], [(0, 5, "club")], {("Porto", "club")})]
        self.assertEqual(shortlist(rows, limit=2), [])
        self.assertEqual(shortlist(None, limit=0), [])

    def test_error_concentration(self):
        report = read("entity-concentration")
        self.assertEqual(report["source"], digest(HERE / "results/multinerd-pt.json"))
        self.assertEqual(report["scorer"], digest(HERE / "entity_concentration.py"))
        source = read("multinerd-pt")
        self.assertEqual(report["labels"].keys(), source["labels"].keys())
        for k, r in report["labels"].items():
            label = source["labels"][k]
            for name, control, metric in (
                ("added_errors", "fill", "fp"),
                ("recovered", "fill", "tp"),
                ("supported_errors", "supported", "fp"),
            ):
                stats = r[name]
                self.assertEqual(
                    stats["occurrences"],
                    label[control][metric] - label["model"][metric],
                )
                self.assertLessEqual(stats["top_one"], stats["top_five"])
                self.assertLessEqual(stats["top_five"], stats["occurrences"])
        self.assertEqual(
            report["labels"]["animal"]["added_errors"]["punctuation_only"], 23829
        )

    def test_budget_and_receipts(self):
        study = read("entity-shortlist")
        self.assertEqual(study["parent"], digest(HERE / "entity-queue-plan.json"))
        self.assertEqual(study["adapter"], digest(HERE / "entity_shortlist.py"))
        self.assertEqual(
            study["consumer"], digest(HERE.parent / "examples/entity_shortlist.py")
        )
        self.assertEqual(study["queue"], digest(HERE / "entity_queue.py"))
        self.assertFalse(study["promotion"])
        self.assertEqual(set(study["results"]), {"en", "pt"})
        for lang, d in study["results"].items():
            prior = read("entity-queue-" + lang)
            self.assertEqual(
                study["sources"][lang],
                digest(HERE / f"results/entity-queue-{lang}.json"),
            )
            self.assertEqual(set(d["sections"]), set(prior["sections"]))
            self.assertEqual(set(d["totals"]), {"5", "10", "20"})
            for rate, policies in d["totals"].items():
                for k, v in prior["totals"][rate]["supported"].items():
                    self.assertEqual(policies["priority"][k], v)
                limit = sum(
                    s["sentences"] * int(rate) // 100
                    for s in prior["sections"].values()
                )
                for name, r in policies.items():
                    self.assertEqual(r["correct"] + r["wrong"], r["proposed"])
                    self.assertEqual(r["proposed"] + r["unused"], limit)
                    for field, value in r.items():
                        self.assertEqual(
                            value,
                            sum(s[rate][name][field] for s in d["sections"].values()),
                        )
                self.assertLessEqual(
                    policies["strict"]["proposed"], policies["textual"]["proposed"]
                )
