"""Cross-check frozen BEA trials and exercise failure handling without private data."""

import tempfile
import unittest
from decimal import Decimal
from pathlib import Path
from unittest.mock import AsyncMock, patch

import additional_records as ledger
import page_capture as capture
import yearbook as study
import yearbook_audit as audit
import yearbook_confirm as confirm
import yearbook_groups as groups
import yearbook_score as score
import yearbook_transfer as trial
from check import HERE, LOCK, digest


class Yearbook(unittest.TestCase):
    def test_numeric(self):
        self.assertEqual(study.cell("−1,234.50"), "-1234.50")
        self.assertIsNone(study.cell("...."))
        with self.assertRaises(ValueError):
            study.cell("12,34")
        self.assertFalse(list(study.parse(["1 Missing", "2 Also missing 3.2"], (2, 2))))

    def test_ambiguity(self):
        page = {
            "page": 1,
            "native": {"status": "ok", "text": "Table 1. Main\n1 Total 2.0 1"},
        }
        shapes = {"1": [1, 1]}
        self.assertTrue(study.locate([page], "native", shapes)[1])
        self.assertFalse(study.locate([page, {**page, "page": 2}], "native", shapes)[1])
        page["native"]["text"] += "\nTable 2. Other"
        self.assertFalse(study.locate([page], "native", shapes)[1])

    def test_outside_numeric_population(self):
        key = ("x", 1, 1)
        other = ("x", 1, 2)
        ref = {key: Decimal("3.2"), other: None}
        out = study.methods(
            {key: [(1, 1, "3.2")]}, {key: [(1, 2, "32")], other: [(1, 2, "3")]}
        )
        r = score.evaluate(set(ref), ref, out)
        self.assertEqual(
            (r["eligible"], r["conflicts"], r["native_right_in_conflict"]), (1, 1, 1)
        )
        self.assertEqual(r["methods"]["complement"]["on_missing"], 1)
        self.assertEqual(r["methods"]["complement"]["vs_native"]["lost"], 1)
        self.assertIsNone(r["methods"]["complement"]["precision"])

    def test_reverse_headers_and_wrapping(self):
        lines = [
            "1 First 3.0 1",
            "2 Longer",
            "name 4.0 2",
            "1 Second 7.0 1",
            "Table 2. Short",
            "Table 1. Long",
        ]
        tables = {"1": [2, 1], "2": [1, 1]}
        self.assertFalse(groups.recover(lines, tables, 5))
        found = groups.recover(lines, tables, 5, wrap=2)
        self.assertEqual(found["1", 2, 1], [(5, [2, 3], "4.0")])
        self.assertEqual(found["2", 1, 1], [(5, [4, 4], "7.0")])
        for bad in (
            lines[1:],
            lines + lines,
            lines + ["2 Last 3.0 2"],
            [s.replace("4.0 2", "4.0 3") for s in lines],
        ):
            self.assertFalse(groups.recover(bad, tables, 5, wrap=2))
        page = {"page": 5, "native": {"status": "ok", "text": "\n".join(lines)}}
        self.assertFalse(groups.augment([page, page], tables, {}, 2))

    def test_same_size_abstains(self):
        self.assertFalse(
            groups.recover(
                ["Table 1. A", "1 A 3.0 1", "Table 2. B", "1 B 7.0 1"],
                {"1": [1, 1], "2": [1, 1]},
                2,
            )
        )

    def test_published(self):
        rows = list(ledger.yearbook())
        self.assertEqual(len(rows), 27)
        self.assertTrue(all("not_mcp" in r.blockers() for r in rows))
        self.assertEqual({r.scope.origin for r in rows}, {"bea"})
        self.assertEqual(
            {r.decisions.failures for r in rows if r.cases == 5073}, {1140, 1770}
        )
        results = ledger.read(audit.RESULT)["results"]
        primary = ledger.read(study.PLAN)["primary"]
        self.assertEqual(
            sum(
                r["evaluation"]["methods"][primary]["correct"] for r in results.values()
            ),
            3635,
        )
        self.assertEqual(
            sum(r["evaluation"]["conflicts"] for r in results.values()), 328
        )
        self.assertEqual(
            sum(r["evaluation"]["native_right_in_conflict"] for r in results.values()),
            328,
        )
        diagnostic = ledger.read(HERE / "results/yearbook-groups.json")
        self.assertEqual(diagnostic["protocol"], LOCK)
        self.assertEqual(diagnostic["adapter"], digest(HERE / "yearbook_groups.py"))
        self.assertEqual(
            diagnostic["audit"], digest(HERE / "results/yearbook-audit.json")
        )
        self.assertEqual(diagnostic["results"]["income"]["correct"], 488)

    def test_reject_cost_imputation_and_bad_margins(self):
        data = ledger.read(audit.RESULT)
        row = data["results"]["gdp"]
        reviewed = ledger.read(HERE / "results/yearbook-audit.json")["results"]["gdp"]

        def check():
            ledger.check_bea_release("gdp", row, reviewed, data["receipt"])

        row["costs"]["native"]["total_seconds"] = 0
        with self.assertRaisesRegex(ValueError, "interrupted costs"):
            check()
        row["costs"]["native"]["total_seconds"] = None
        check()
        row["evaluation"]["methods"]["column"]["vs_native"]["lost"] += 1
        with self.assertRaisesRegex(ValueError, "marginal"):
            check()

    def test_transfer(self):
        rows = list(ledger.yearbook_transfer())
        self.assertEqual([r.decisions.correct for r in rows], [1504, 1792, 1792])
        self.assertTrue(
            all(r.cases == 2352 and "not_mcp" in r.blockers() for r in rows)
        )
        self.assertEqual(ledger.read(trial.PLAN)["primary"], "wrapped")
        checked = ledger.read(HERE / "results/yearbook-confirm.json")
        self.assertEqual(checked["layout_correct"], 2352)
        self.assertEqual(checked["results"]["wrapped"]["xml_exact"], 1568)

    def test_layout_requires_left_and_right_labels(self):
        text = "  Table 10. Section\n A 1 2 3 4 5 6 7 8 1\n" + "\f " * (trial.N - 1)
        with self.assertRaisesRegex(ValueError, "Unconfirmed label"):
            confirm.locate(text)
        self.assertEqual(
            confirm.locate(text.replace(" A ", "1 A "))["10", 1, 8], (1, Decimal(8))
        )


class Capture(unittest.IsolatedAsyncioTestCase):
    async def test_error_without_peak_persisted_once(self):
        client = AsyncMock()
        ex = {"steps": [], "generative_calls": 0, "models_loaded": 0}
        client.tool.side_effect = [
            {"status": "preview", "execution": ex},
            {"status": "error", "error": {"code": "busy"}, "execution": ex},
        ]
        with (
            tempfile.TemporaryDirectory() as home,
            patch.object(capture, "grant", return_value={"file_ref": "secret"}),
            patch.object(capture, "revoke") as revoke,
        ):
            folder = Path(home)
            args = (client, folder, trial.PLAN, "ocr", 8, 17, study.bulletin.POLICY)
            await capture.record(*args)
            row = ledger.read(folder / "ocr-8.json")
            self.assertIsNone(row["peak_kib"])
            self.assertEqual(row["error"], "busy")
            self.assertNotIn("secret", str(row))
            with self.assertRaises(FileExistsError):
                await capture.record(*args)
            self.assertEqual(client.tool.await_count, 2)
            revoke.assert_called_once_with("secret")

    def test_success_without_peak_rejected(self):
        with self.assertRaisesRegex(ValueError, "Incomplete success"):
            capture.observation(
                {
                    "status": "ok",
                    "result_evidence": [1],
                    "execution": {
                        "steps": ["read_page"],
                        "models_loaded": 0,
                        "generative_calls": 0,
                    },
                },
                1,
                "read_page",
                1,
                1,
                trial.POLICY,
            )
