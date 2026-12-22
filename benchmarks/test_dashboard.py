"""Cross-check headline counts against the export and the current review."""

import csv
import json
import unittest

from check import HERE


def number(n):
    return f"{n:,}".replace(",", " ")


class HeadlineCounts(unittest.TestCase):
    def test_population_and_decisions(self):
        roadmap = (HERE.parent / "docs/roadmap.md").read_text()
        implementation = (HERE.parent / "docs/implementation-060.md").read_text()
        ledger = json.loads((HERE / "results/ledger.json").read_text())
        channels = ledger["by_channel"]
        n = number(len(ledger["records"]))
        with (HERE / "results/decision-coverage.csv").open(newline="") as stream:
            direct = list(csv.DictReader(stream))
        self.assertEqual(len(direct), channels["analyze"] + channels["ask"])
        self.assertEqual(len(direct), len({r["id"] for r in direct}))
        self.assertTrue({r["id"] for r in direct} <= set(ledger["records"]))
        self.assertIn(f"{n} medições agregadas, {number(len(direct))} delas", roadmap)
        self.assertIn(
            f"{n} medições agregadas. Foram {number(channels['analyze'])} por `analyze`, {number(channels['ask'])} por `ask`, {number(channels['component'])} de componentes, {number(channels['joint'])} em conjunto com o avaliador e {number(channels['reference'])} de referência",
            implementation,
        )
        precision = [float(r["precision"]) for r in direct if r["precision"]]
        selection = [float(r["selection"]) for r in direct if r["selection"]]
        passed = sum(x >= 0.98 for x in precision)
        self.assertIn(
            f"{number(len(direct))} medições diretas, {number(len(precision))} registaram precisão",
            roadmap,
        )
        self.assertIn(
            f"{number(passed)} atingiram 98% e {number(len(precision) - passed)} ficaram abaixo",
            roadmap,
        )
        self.assertIn(
            f"{number(len(selection))} medições com seleção, {number(sum(x >= 0.95 for x in selection))} atingiram 95%",
            roadmap,
        )
        traced = sum(r["traced"] == r["cases"] for r in direct)
        leaks = sum(r["leaks"] == "0" for r in direct)
        self.assertIn(f"todos os casos em {number(traced)} medições", roadmap)
        self.assertIn(
            f"{number(leaks)} medições diretas registaram explicitamente a ausência de fugas",
            roadmap,
        )

    def test_comparison_population(self):
        roadmap = (HERE.parent / "docs/roadmap.md").read_text()
        review = json.loads((HERE / "results/promotion-review.json").read_text())
        groups = review["resource_frontiers"]
        measured = sum(g["status"] == "measured" for g in groups)
        self.assertIn(
            f"{measured} dos {len(groups)} grupos diretos com alternativas", roadmap
        )
        self.assertIn(f"{len(review['individual_passes'])} medições", roadmap)
        self.assertIn(f"{len(review['comparisons'])} comparações", roadmap)
