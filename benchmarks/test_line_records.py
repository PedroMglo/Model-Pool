import unittest

from line_records import PLAN, REPORT, audit, read, records
from line_replay import replay


class LineAudit(unittest.TestCase):
    def test_scopes_and_certificates(self):
        rows = list(records())
        self.assertEqual(len({r.key for r in rows}), 4)
        self.assertTrue(
            all(r.scope.split == "diagnostic" and r.blockers() for r in rows)
        )
        for r in rows:
            d = r.decisions
            if r.scope.channel == "joint":
                self.assertEqual((d.failures, d.verified), (10, None))
            else:
                self.assertEqual((d.accepted, d.correct, d.verified), (24, 24, 24))
                self.assertEqual(r.score, 58 / 60)

    def test_fail_on_altered_certificate_or_process(self):
        for path, key in (
            (["events"], "started"),
            (["rows", 0, "choice"], "certificate"),
            (["rows", 0], "key"),
            (["rows", 0, "times"], "pt"),
        ):
            data = read(REPORT)
            obj = data
            for field in path:
                obj = obj[field]
            obj[key] = 0
            with self.assertRaises(ValueError):
                audit(read(PLAN), data)

    def test_keep_ambiguity_and_absence_distinct(self):
        refs = ["us:", "map"]
        one = ["map-dh us: sample", "map us: sample", "mapping us: sample"]
        self.assertEqual(replay(one, refs, False)[:2], ("accept", 2))
        self.assertEqual(replay(one, refs, True)[0], "ambiguous_line")
        self.assertEqual(replay(one[:1], refs, False)[0], "no_matching_line")
        self.assertEqual(replay(one * 2, refs, False)[0], "ambiguous_line")

    def test_never_select_from_partial_output(self):
        lines = ["map us:"] + ["map au:"] * 500
        self.assertEqual(replay(lines, ["us:", "map"], True)[0], "truncated")
        self.assertEqual(replay(lines, ["us:", "map"], False)[:2], ("accept", 1))
