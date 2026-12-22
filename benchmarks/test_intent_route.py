"""Audit the replay separately from the original accuracy estimate."""

import copy
import unittest
from collections import Counter

from intent_records import BASELINE, CAP, PLAN, SOURCE, audit, read, records


class IntentRoute(unittest.TestCase):
    def test_only_real_decisions_are_indexed(self):
        rows = list(records())
        self.assertEqual(len({r.key for r in rows}), 4)
        self.assertEqual(
            {(r.scope.channel, r.scope.language) for r in rows},
            {(c, l) for c in ("ask", "analyze") for l in ("pt-PT", "en-US")},
        )
        for row in rows:
            self.assertEqual(row.scope.split, "diagnostic")
            self.assertEqual(row.scope.capability, CAP)
            self.assertEqual(
                (row.cases, row.decisions.selected_correctly, row.decisions.traced),
                (12, 12, 12),
            )
            self.assertEqual((row.decisions.accepted, row.decisions.correct), (8, 4))
            self.assertIn("precision", row.blockers())
            self.assertIn("no_independent_evaluation", row.blockers())

    def test_previous_routes_are_preserved(self):
        before = read(BASELINE)
        after = read(SOURCE)
        routes = Counter()
        for lang, rows in before["rows"].items():
            for old, new in zip(rows, after["rows"][lang], strict=True):
                self.assertEqual(old["index"], new["index"])
                routes.update(old["steps"] or [old["status"]])
                self.assertNotIn("costs", old)
                self.assertEqual(new["steps"], [CAP])
        self.assertEqual(routes, {CAP: 2, "classify": 9, "clarify": 13})

    def test_reject_modified_decisions(self):
        pin = read(PLAN)
        before = read(SOURCE)
        for modify in (
            lambda x: x["rows"]["pt"][0].update(correct=False),
            lambda x: x["rows"]["en"][4].update(accepted=False),
            lambda x: x["rows"]["pt"][5].update(steps=["classify"]),
            lambda x: x["rows"]["en"][3]["costs"]["ask"].update(seconds=70),
            lambda x: x["events"].update(online_worker=1),
            lambda x: x["rows"]["en"].pop(),
        ):
            data = copy.deepcopy(before)
            modify(data)
            with self.assertRaises(ValueError):
                audit(pin, data, "intentroute")
