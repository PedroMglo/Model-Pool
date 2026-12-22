"""Exercise transfer evidence without needing the original release files."""

import unittest
from collections import Counter

import revision_records as records
from additional_records import RESULTS, read
from readiness import bilingual_audits

from examples.revision_audit import combine, sections


def part(index, n):
    return {
        "index": index,
        "count": {"characters": 2 * n, "lines": n, "words": n},
        "literal": {
            "count": 1,
            "matches": [{"line": 1, "column": 1}],
            "truncated": False,
        },
        "compare": {
            "count": 1,
            "truncated": False,
            "changes": [
                {
                    "kind": "replace",
                    "before": {"line": 1, "lines": ["a"]},
                    "after": {"line": 1, "lines": ["b"]},
                }
            ],
        },
    }


class Consumer(unittest.TestCase):
    def test_lossless(self):
        old = "é\nx\ny\n"
        new = "长\n长\nz\na\n"
        parts = sections(old, new, limit=4)
        self.assertEqual(parts, [("é\n", "长\n长\n"), ("x\ny\n", "z\na\n")])
        self.assertEqual([old, new], ["".join(col) for col in zip(*parts, strict=True)])

    def test_unsupported(self):
        for text in ("", "bad", "bad\r\n", "\ufeffbad\n", "overlong\n", "\n"):
            with self.assertRaises(ValueError):
                sections(text, "a\n", limit=5)
        for limit in (True, 0, 100001):
            with self.assertRaises(ValueError):
                sections("b\n", "a\n", limit=limit)

    def test_independent_offsets(self):
        inputs = [("a\n", "b\na\n"), ("a\n", "b\n")]
        result = combine(inputs, [part(0, 2), part(1, 1)])
        self.assertEqual([r["line"] for r in result["matches"]], [1, 3])
        self.assertEqual(result["count"], {"lines": 3, "words": 3, "characters": 6})
        last = result["changes"][-1]
        self.assertEqual((last["before"]["line"], last["after"]["line"]), (2, 3))

    def test_missing_or_unordered(self):
        inputs = [("a\n", "b\n")] * 2
        for rows in ([part(1, 1), part(0, 1)], [part(0, 1)], [part(0, 1)] * 2):
            with self.assertRaises(ValueError):
                combine(inputs, rows)

    def test_no_silent_truncation(self):
        for key in ("literal", "compare"):
            for change in ({"truncated": True}, {"count": 2}):
                row = part(0, 1)
                row[key].update(change)
                with self.assertRaises(ValueError):
                    combine([("a\n", "b\n")], [row])


class Audit(unittest.TestCase):
    def test_denominators(self):
        rows = list(records.records())
        self.assertEqual(len({r.key for r in rows}), 24)
        self.assertEqual(sum(r.cases for r in rows), 79 * 12)
        self.assertEqual(
            Counter((r.scope.split, not r.blockers()) for r in rows),
            {("evaluation", True): 18, ("diagnostic", False): 6},
        )
        self.assertEqual(
            bilingual_audits(rows),
            {
                k: {"unicode-ucd", "shared-mime-info"}
                for k in ("count", "literal", "compare")
            },
        )

    def test_ending_control(self):
        source = read(RESULTS / "revision-unicode-ucd.json")
        raw = [
            r["case"]
            for r in source["run"]["cases"]
            if not r["jobs"]["ending"]["correct"]
        ]
        self.assertEqual(raw, ["SpecialCasing-0"])
        audited = read(records.CONTROL)["groups"]["unicode-ucd"]
        self.assertEqual(audited["verified"]["last_blank"], 1)
        self.assertEqual(audited["verified"]["ending"], 78)

    def test_altered_report(self):
        name = "shared-mime-info"
        plan = read(records.PLAN)
        control = read(records.CONTROL)["groups"][name]
        for tamper in ("denial", "language", "merge", "cost"):
            data = read(RESULTS / "revision-shared-mime-info.json")
            run = data["run"]
            if tamper == "denial":
                run["denials"] -= 1
            elif tamper == "language":
                run["cases"][0]["checks"][0][3] = False
            elif tamper == "merge":
                data["combined"]["globs"]["reverse"] = False
            else:
                run["cases"][0]["elapsed"] = 121
            with self.assertRaises(ValueError):
                records.audit(name, plan, data, control)
