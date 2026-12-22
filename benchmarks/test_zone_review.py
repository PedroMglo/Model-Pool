"""Audit published migration receipts without local copies of time zone data."""

import json
import unittest
from collections import Counter

import zone_review as z
from zone_records import records


class ZoneReview(unittest.TestCase):
    def test_patch_matches_both_inputs(self):
        before = "a\nb\nc\n"
        after = "a\nx\nc\n"
        edit = {
            "kind": "replace",
            "before": {"line": 2, "lines": ["b"]},
            "after": {"line": 2, "lines": ["x"]},
        }
        result = {"truncated": False, "count": 1, "changes": [edit]}
        self.assertTrue(z.check_patch(before, after, result))
        self.assertFalse(z.check_patch(before, after.replace("c", "d"), result))
        self.assertFalse(z.check_patch(before, after, dict(result, truncated=True)))
        self.assertFalse(z.check_patch(before, after, dict(result, count=0)))
        self.assertFalse(
            z.check_patch(
                before, after, dict(result, changes=[dict(edit, kind="delete")])
            )
        )
        self.assertFalse(
            z.check_patch(
                before,
                after,
                dict(result, changes=[dict(edit, before={"line": 1, "lines": ["b"]})]),
            )
        )
        no_change = {"truncated": False, "count": 0, "changes": []}
        self.assertTrue(z.check_patch(before, before.rstrip(), no_change))
        self.assertFalse(z.check_patch(before, before + "\n", no_change))

    def test_check_full_locations_and_explicit_zero(self):
        doc = "aZaZ\n"
        result = {"case_sensitive": True, "truncated": False, "count": 0, "matches": []}
        self.assertTrue(z.correct("literal", result, "", doc, "z"))
        self.assertFalse(z.correct("literal", result, "", doc, "Z"))
        result.update(
            count=2,
            matches=[
                {"page": None, "line": 1, "column": n, "excerpt": "aZaZ"}
                for n in (2, 4)
            ],
        )
        self.assertTrue(z.correct("literal", result, "", doc, "Z"))
        result["matches"][0]["column"] = 1
        self.assertFalse(z.correct("literal", result, "", doc, "Z"))

    def test_wheel_effect_is_confined_to_newline_stress(self):
        old, new = [
            json.loads((z.HERE / "results" / f"zone-{key}.json").read_bytes())
            for key in z.VERSIONS
        ]
        self.assertNotEqual(old["wheel"], new["wheel"])
        self.assertNotEqual(old["engine"], new["engine"])
        for a, b in zip(old["cases"], new["cases"], strict=True):
            for job in z.PROMPTS:
                self.assertEqual(a["jobs"][job]["response"], b["jobs"][job]["response"])
                self.assertTrue(a["jobs"][job]["correct"] and b["jobs"][job]["correct"])
            self.assertFalse(a["jobs"]["ending"]["correct"])
            self.assertTrue(b["jobs"]["ending"]["correct"])
        rows = list(records())
        self.assertEqual(len({r.key for r in rows}), 24)
        self.assertEqual(
            Counter(r.scope.split for r in rows), {"evaluation": 18, "diagnostic": 6}
        )
        self.assertEqual(sum(not r.blockers() for r in rows), 18)
        self.assertEqual(
            Counter(r.scope.language for r in rows), {"en": 8, "pt": 8, "und": 8}
        )
        self.assertEqual(sum(r.score == 0 for r in rows), 3)
        self.assertTrue(
            all(r.scope.split == "evaluation" or r.blockers() for r in rows)
        )
