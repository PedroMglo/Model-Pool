"""Structural gaps in the saved document outputs, no OCR or original PDFs required."""

import json
import unittest

from check import HERE, LOCK, digest
from formula_audit import delimiters, stage


def evidence(name):
    return json.loads((HERE / f"results/d01-{name}.json").read_text())


class Formulas(unittest.TestCase):
    def test_candidate_stages(self):
        self.assertEqual(delimiters(r"\(a\) $$x$$ \[b\] $y$", True), (2, 2))
        self.assertEqual(delimiters(r"\($x$\) $y$", False), (1, 0))
        result = stage({"text": "$x$"}, [{}, {"ignore_dollar_delimited": True}])
        self.assertEqual(result["no_delimiter"], 1)
        self.assertEqual(result["dollar_only"], 1)
        self.assertEqual(stage({"text": " "}, [{}])["no_output"], 1)

    def test_stages_match_published_population(self):
        data = evidence("formula")
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(data["adapter"], digest(HERE / "formula_audit.py"))
        self.assertEqual(data["reader"], digest(HERE / "olm_score.py"))
        self.assertEqual(data["inventory"], digest(HERE / "olm-files.json"))
        for arm, groups in data["groups"].items():
            file = "d01-" + arm.replace("_", "-") + ".json"
            self.assertEqual(data["sources"][arm], digest(HERE / "results" / file))
            original = json.loads((HERE / "results" / file).read_text())
            self.assertEqual(sum(r["checks"] for r in groups.values()), 3385)
            for name, row in groups.items():
                reference = original["groups"][name][arm]["properties"]["math"]
                self.assertEqual(row["published_hits"], reference["correct"])
                self.assertEqual(
                    row["checks"],
                    sum(
                        row.get(k, 0)
                        for k in (
                            "no_output",
                            "bracket_candidate",
                            "dollar_only",
                            "no_delimiter",
                        )
                    ),
                )
                self.assertEqual(row["checks"], reference["checks"])

    def test_marker_replay(self):
        data = evidence("formula-replay")
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(
            data["source"], digest(HERE / "results/d01-analyze-document.json")
        )
        self.assertEqual(data["adapter"], digest(HERE / "formula_replay.py"))
        groups = data["groups"]
        for key, n in [
            ("documents", 1403),
            ("excluded", 44),
            ("flagged", 484),
            ("markers", 2239),
            ("no_marker", 875),
        ]:
            self.assertEqual(sum(r.get(key, 0) for r in groups.values()), n)
        for group in groups.values():
            self.assertEqual(
                group["documents"],
                sum(group.get(k, 0) for k in ("excluded", "flagged", "no_marker")),
            )

    def test_manual(self):
        from additional_records import manual_blocks

        page, layout = list(manual_blocks())
        self.assertEqual(page.score, 1.0)
        self.assertEqual(page.decisions.traced, 5)
        self.assertEqual(layout.score, 2 / 5)
        self.assertIsNone(layout.decisions)
        self.assertTrue(page.blockers() and layout.blockers())
        trial = json.loads((HERE / "results/manual.json").read_text())
        rows = [r["analyze_document"] for r in trial["groups"].values()]
        self.assertEqual(sum(r["markers"] for r in rows), 13)
        self.assertEqual(sum(r["pages"] for r in rows), 65)
        self.assertEqual([r["parity"] for r in rows if r["parity"]], [[True] * 3] * 2)
