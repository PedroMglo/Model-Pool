"""Audit direction, verdicts and refusal accounting from the public receipts."""

import unittest

from claim_records import BASELINE, PLAN, SOURCE, audit, read, records


class ClaimScope(unittest.TestCase):
    def test_only_corrected_direction_is_scored(self):
        for path, count in ((BASELINE, 12), (SOURCE, 24)):
            rows = read(path)["rows"]
            self.assertEqual(
                sum(r["bound"] for batch in rows.values() for r in batch), count
            )
        experiments = list(records())
        self.assertEqual(len({r.key for r in experiments}), 4)
        self.assertEqual({r.scope.channel for r in experiments}, {"ask", "analyze"})
        self.assertTrue(
            all(r.scope.split == "diagnostic" and r.blockers() for r in experiments)
        )

    def test_reject_swapped_premises_and_changed_verdicts(self):
        for field in ("correct", "accepted", "bound"):
            data = read(SOURCE)
            row = data["rows"]["pt"][3]
            row[field] = not row[field]
            with self.assertRaises(ValueError):
                audit(read(PLAN), data, "claimscope")

    def test_reject_unaccounted_worker(self):
        data = read(SOURCE)
        data["events"]["worker"] += 1
        with self.assertRaises(ValueError):
            audit(read(PLAN), data, "claimscope")
