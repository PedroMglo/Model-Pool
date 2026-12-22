"""Audit the code-search consumer from anonymous positions and synthetic code."""

import unittest
from unittest.mock import patch

import additional_records as ledger
import api_search as api


class Search(unittest.TestCase):
    def test_strip_source_and_block_name_leaks(self):
        text = """
@decorator
def tally(values):
    'Count how many values are available in this stream.'
    # nothing beyond this point may be executed
    return sum(1 for _ in values)

def multiply(x, y):
    'Multiply the pair of numbers to return their product.'
    return x * y

def _hidden():
    'A private helper to ignore in this example.'
    raise RuntimeError()
"""
        (row,) = api.sample(text)
        name, query, code = row
        self.assertEqual(name, "tally")
        self.assertTrue(query.startswith("Count"))
        self.assertNotIn(query, code)
        self.assertNotIn("@", code)
        self.assertNotIn("#", code)
        self.assertEqual(api.exact(code, "def tally("), [(1, 1)])

    def test_agreement_and_ties(self):
        self.assertEqual(api.leader([1, 3, 2]), 1)
        self.assertIsNone(api.leader([1, 1, 0]))
        self.assertIsNone(api.leader(api.fusion([1, 2], [2, 1])))
        self.assertEqual(api.leader(api.fusion([3, 5, 4], [2, 1, 4])), 2)

    def test_direct_costs(self):
        rows = list(ledger.api_search())
        self.assertEqual(len(rows), 6)
        self.assertEqual(sum(r.cases for r in rows), 136)
        for row in rows:
            self.assertIn("no_independent_evaluation", row.blockers())
            self.assertEqual(row.decisions.traced, row.cases)
            self.assertEqual(row.scope.channel, "analyze")
            self.assertGreater(row.resources.total_ms, 0)
            if row.scope.capability == "literal":
                self.assertEqual(row.decisions.correct, 32)
            else:
                self.assertIsNone(row.decisions.precision)

    def test_aggregate_identities(self):
        data = ledger.read(ledger.RESULTS / "api-search.json")
        for group in [data["pooled"], *data["packages"].values()]:
            base = group["ranks"]["rerank"]["first"]
            for row in group["ranks"].values():
                self.assertLessEqual(row["first"], row["answered"])
                self.assertLessEqual(row["answered"], group["n"])
                self.assertEqual(base + row["gained"] - row["lost"], row["first"])
                self.assertEqual(
                    group["n"] - base - row["gained"], row["shared_errors"]
                )
            self.assertLessEqual(group["ranks"]["agreement"]["first"], base)

    def test_tampering(self):
        original = ledger.read
        for edit in (
            lambda d: d["resources"]["embed"].update(calls=32),
            lambda d: d["measurements"][2]["answers"].update(rerank=-1),
            lambda d: d["pooled"]["ranks"]["fusion"].update(first=100),
            lambda d: d["measurements"][0].update(gold=d["measurements"][1]["gold"]),
        ):
            data = original(ledger.RESULTS / "api-search.json")
            edit(data)
            with (
                patch.object(
                    ledger,
                    "read",
                    side_effect=lambda path, changed=data: (
                        changed if path.name == "api-search.json" else original(path)
                    ),
                ),
                self.assertRaises(ValueError),
            ):
                list(ledger.api_search())


class CategoryDiagnostic(unittest.TestCase):
    def test_exemplars(self):
        import api_categories as categories

        names = list(api.LABELS)
        examples = [[k] for k in names for _ in range(8)]
        self.assertIsNone(categories.choose([0.3] * 16, examples))
        self.assertEqual(categories.choose([0.2] * 8 + [0.6] * 8, examples), 1)
        self.assertEqual(categories.choose([0.3] * 8 + [0.1] * 8, examples), 0)
        with self.assertRaises(ValueError):
            categories.choose([1] * 15, examples)

    def test_reversed_labels(self):
        import api_categories as categories

        data = ledger.read(ledger.RESULTS / "api-categories.json")
        pin = data["receipt"]
        self.assertEqual(pin, ledger.read(categories.PLAN))
        self.assertEqual(
            pin["adapter"], ledger.digest(ledger.HERE / "api_categories.py")
        )
        self.assertEqual(pin["original"], ledger.digest(categories.SOURCE))
        original = ledger.read(categories.SOURCE)
        self.assertEqual(pin["base"], original["receipt"])
        self.assertLess(data["max_case"], pin["base"]["case_seconds"])
        rows = data["rows"]
        self.assertEqual(len(rows), 32)
        self.assertEqual(categories.totals(rows), data["pooled"])
        for i, k in enumerate(api.LABELS):
            sub = [r for r in rows if r["gold"] == i]
            self.assertEqual(len(sub), 16)
            self.assertEqual(categories.totals(sub), data["packages"][k])
        for r, old in zip(rows, original["measurements"], strict=True):
            labels = r["answers"]
            self.assertEqual(old["package"], list(api.LABELS)[r["gold"]])
            self.assertEqual(labels["original"] == r["gold"], old["classified"])
            self.assertEqual(
                labels["agreement"],
                labels["embed"] if labels["embed"] == labels["embed_code"] else None,
            )
            self.assertTrue(all(v in (None, 0, 1) for v in labels.values()))
        for k, r in data["resources"].items():
            self.assertEqual(r["calls"], 32 if k == "classify" else 4)
            self.assertLess(r["max"], pin["base"]["policy"]["max_seconds"])
            self.assertEqual(r["controls"], 2)
