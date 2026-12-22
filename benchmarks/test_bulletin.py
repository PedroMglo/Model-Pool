"""Audit annual table evidence without requiring local files or models."""

import unittest
from decimal import Decimal
from unittest.mock import patch

import additional_records as ledger
import bulletin as study
import bulletin_audit as audit
import bulletin_score as score
from check import HERE, LOCK, digest


class Bulletin(unittest.TestCase):
    def test_strict_row(self):
        self.assertEqual(
            score.parse("2021 Total ... 1,345 R−13 NA (s) 24.9", 5),
            (2021, ["1345", "-13", None, None, "24.9"]),
        )
        for row in (
            "2021 Total 11",
            "2021 Total 11 15 12",
            "2021 1,1 9",
            "2021 January 2 3",
        ):
            self.assertIsNone(score.parse(row, 2))

    def test_duplicate_or_ambiguous_evidence(self):
        row = "2016 Year ... 1 2 3 4 5 6"
        page = {
            "page": 12,
            "native": {"status": "ok", "text": "Table 7.5 Stocks\n" + row},
        }
        other = {**page, "page": 13}
        found, answers = score.locate([page], "native")
        self.assertEqual(found, {"05": [12]})
        self.assertEqual(answers["05", 2016, 3], [(12, 2, "3")])
        self.assertFalse(score.locate([page, other], "native")[1])
        page["native"]["text"] += "\nTable 7.2a Other"
        self.assertFalse(score.locate([page], "native")[1])

    def test_merge_and_disagreement(self):
        left = {
            "a": [(1, 1, "1")],
            "b": [(2, 1, "2")],
            "c": [(2, 2, "3")],
            "d": [(2, 4, "5")],
        }
        right = {
            "a": [(1, 4, "1")],
            "b": [(2, 7, "20")],
            "c": [(1, 7, "3")],
            "e": [(1, 2, "8")],
        }
        shared, combined = score.combine(left, right)
        self.assertEqual(set(shared), {"a"})
        self.assertEqual(len(shared["a"]), 2)
        self.assertEqual(set(combined), {"a", "d", "e"})
        self.assertEqual(score.combine(left, {}), ({}, left))

    def test_signed_rounding(self):
        for value, gold, ok in (
            ("4", "3.5", True),
            ("-0.4", "-0.451", False),
            ("-1.0", "-1.05", True),
            ("50", "5.0", False),
        ):
            self.assertEqual(audit.close_enough(value, gold), ok)
            self.assertEqual(score.matches([(1, 2, value)], Decimal(gold)), ok)

    def test_format_does_not_vote_for_itself(self):
        grid = {
            ("x", year, col): [(1, year, "0.1")]
            for year in range(4)
            for col in range(4)
        }
        odd = ("x", 2, 3)
        grid[odd] = [(1, 3, "1"), (1, 5, "1")]
        checked = audit.protect(grid)
        self.assertEqual(set(checked["both"]), set(grid) - {odd})
        short = {k: v for k, v in grid.items() if k[1] < 3}
        self.assertFalse(audit.protect(short)["column"])

    def test_receipt_and_sums(self):
        rows = list(ledger.bulletin())
        self.assertEqual(len(rows), 8)
        self.assertTrue(all("not_mcp" in r.blockers() for r in rows))
        current = ledger.read(audit.RESULT)
        other = ledger.read(HERE / "results/bulletin-audit.json")
        self.assertEqual(current["receipt"], ledger.read(study.PLAN))
        self.assertEqual(current["evaluation"]["eligible"], 3095)
        self.assertEqual(current["evaluation"]["total"], 3290)
        for group in other["modes"].values():
            for field, n in group["evaluation"].items():
                self.assertEqual(
                    n, sum(v[field] for k, v in group["by_table"].items() if k != "01")
                )
        self.assertEqual(current["evaluation"]["modes"]["complement"]["wrong"], 37)
        self.assertEqual(other["modes"]["both"]["evaluation"]["different_value"], 4)
        self.assertTrue(
            all(
                all(check.values())
                for m in current["usage"].values()
                for check in m["checks"]
            )
        )

    def test_decision_drift(self):
        data = ledger.read(audit.RESULT)
        data["tables"]["07d"]["modes"]["raster"]["accepted"] -= 1
        with (
            patch.object(
                ledger,
                "read",
                side_effect=[
                    data,
                    ledger.read(HERE / "results/bulletin-audit.json"),
                    ledger.read(study.PLAN),
                ],
            ),
            self.assertRaisesRegex(ValueError, "Bulletin decisions"),
        ):
            list(ledger.bulletin())

    def test_cutoff(self):
        old, new = (
            ledger.read(HERE / f"results/cut-{k}.json") for k in ("baseline", "fixed")
        )
        self.assertNotEqual(old["engine"], new["engine"])
        self.assertEqual(old["engine"], ledger.read(study.PLAN)["engine"])
        self.assertEqual(old["policy"], new["policy"])
        for size in ("short", "long"):
            self.assertEqual(
                old["cases"][size]["document"], new["cases"][size]["document"]
            )
        for d in (old, new):
            self.assertEqual(d["adapter"], digest(HERE / "extraction_cutoff.py"))
            self.assertEqual(d["protocol"], LOCK)
            self.assertEqual(d["net"]["interfaces"], ["lo"])
            self.assertTrue(d["cases"]["long"]["layout"]["truncated"])
            self.assertEqual(d["cases"]["long"]["layout"]["status"], "partial")
            self.assertEqual(d["cases"]["long"]["reference"], 2)
            for k in ("literal", "pt", "en"):
                self.assertEqual(d["cases"]["short"][k]["count"], 2)
                self.assertTrue(d["cases"]["long"][k]["traced"])
                self.assertEqual(old["cases"]["long"][k]["count"], 1)
                self.assertEqual(old["cases"]["long"][k]["status"], "ok")
                self.assertEqual(new["cases"]["long"][k]["error"], "input_limit")
                self.assertIsNone(new["cases"]["long"][k]["count"])
