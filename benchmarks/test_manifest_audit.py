"""Audit the descriptor consumer from public aggregates and synthetic examples."""

import unittest
from unittest.mock import patch

import additional_records as ledger
import manifest_audit as audit


class ManifestConsumer(unittest.TestCase):
    def test_population(self):
        rows = list(ledger.manifest_audit())
        self.assertEqual(len(rows), 6)
        self.assertEqual(sum(r.cases for r in rows), 528)
        self.assertEqual(
            {r.scope.language for r in rows if r.scope.channel == "ask"}, {"pt", "en"}
        )
        for r in rows:
            self.assertEqual(r.blockers(), ["no_independent_evaluation"])
            self.assertEqual(r.decisions.correct, r.cases)
            self.assertEqual(r.decisions.traced, r.cases)
            self.assertEqual(
                r.decisions.exact_generation + r.decisions.deterministic_model_calls, 0
            )

    def test_repeated_headers_and_empty_line(self):
        s = "Root-Is-Purelib: true\nTag: first\nTag: second\n\n"
        result = audit.reference(s)
        self.assertEqual(
            result["count"], {"lines": 4, "words": 6, "characters": len(s)}
        )
        self.assertEqual(audit.table_row(2, result, s)["tags"], "2")
        changed, edits = audit.mutate(s)
        self.assertEqual(changed, s.replace("first", "diagnostic-change"))
        self.assertEqual(edits[0]["before"], {"line": 2, "lines": ["Tag: first"]})

    def test_original_indexes_survive_filter_and_sort(self):
        table = [
            {"rowid": str(i), "bytes": str(v), "tags": str(t)}
            for i, (v, t) in enumerate([(10, 3), (20, 1), (90, 2), (10, 4)], 1)
        ]
        selected = audit.expected_rows(table, ("tags", ">", "1", "bytes"))
        self.assertEqual(selected["records"], [3, 1, 4])
        self.assertEqual([r["rowid"] for r in selected["rows"]], ["3", "1", "4"])

    def test_missing_proof(self):
        for edit in (
            lambda d: d.update(revoked=False),
            lambda d: d.update(empty_refused=False),
            lambda d: d.update(combined=130),
            lambda d: d["filters"].reverse(),
            lambda d: d["summary"]["mutation"].update(correct=129),
            lambda d: d["summary"]["fields"].update(traced=0),
        ):
            data = ledger.read(ledger.RESULTS / "manifest-audit.json")
            edit(data)
            with (
                patch.object(ledger, "read", side_effect=[data, data["receipt"]]),
                self.assertRaises(ValueError),
            ):
                list(ledger.manifest_audit())
