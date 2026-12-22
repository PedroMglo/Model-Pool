"""Direct per-source checks for the partial catalog loss."""

import json
import unittest
from fractions import Fraction
from unittest.mock import patch

import additional_records as ledger
import link_cost_audit as audit
import link_cost_trial as trial
from check import HERE, LOCK, digest


class PriceDefinition(unittest.TestCase):
    def test_disjoint_decisions(self):
        labels, pairs = audit.classify("abcdef", "abcd", [(0, 0), (1, 2), (4, 1)])
        self.assertEqual(
            labels,
            dict(
                zip(
                    "abcdef",
                    (
                        "correct",
                        "wrong",
                        "deferred",
                        "deferred",
                        "spurious",
                        "withheld",
                    ),
                    strict=True,
                )
            ),
        )
        self.assertEqual(pairs, {"a": "a", "b": "c", "e": "b"})
        row = {
            "accepted": 3,
            "false_links": 2,
            "targets": 4,
            "false_on_missing": 1,
            "failed_rows": 0,
        }
        self.assertEqual(trial.price(row), {"1": 4, "5": 12, "10": 22, "20": 42})
        self.assertIsNone(trial.price({**row, "failed_rows": 1}))

    def test_bad_ids(self):
        for links in (
            [(0, 1), (0, 0)],
            [(1, 0), (0, 0)],
            [(-1, 0)],
            [(True, 1)],
            [(0, 2)],
        ):
            with self.assertRaises(ValueError):
                audit.classify("abc", "ab", links)

    def test_registered_applications(self):
        pin = json.loads(trial.PLAN.read_text())
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["prices"], [10, 1, 5, 20])
        self.assertEqual(
            sum(r["counts"]["eligible"] for r in pin["sources"].values()), 1383
        )
        prior = set()
        for path, _ in trial.PREVIOUS:
            prior.update(json.loads(path.read_text())["sources"])
        self.assertEqual(len(prior), 9)
        self.assertFalse(prior.intersection(pin["sources"]))
        for name, sha in pin["helpers"].items():
            self.assertEqual(digest(HERE / name), sha)


class PriceReport(unittest.TestCase):
    def test_ledger(self):
        for stress in (False, True):
            rows = list(
                ledger.localization(assignment=True, priced=True, stress=stress)
            )
            self.assertEqual(len(rows), 21)
            for record in rows:
                self.assertEqual(
                    record.scope.split, "diagnostic" if stress else "evaluation"
                )
                self.assertEqual(record.metric, "loss_per_source_10")
                self.assertEqual(record.direction, "min")
                if record.scope.channel == "analyze":
                    self.assertEqual(record.decisions.traced, record.cases)
                    self.assertEqual(record.decisions.failures, 0)
                    self.assertEqual(record.decisions.forbidden_operations, 0)
                    self.assertEqual(record.decisions.exact_generation, 0)

    def test_inconsistent_price(self):
        data = audit.read(HERE / "results/link-cost.json")
        data["stress"]["ark"]["loss"]["assignment"]["10"] += 1
        with (
            patch.object(ledger, "read", side_effect=[data, data["receipt"]]),
            self.assertRaisesRegex(ValueError, "Link cost accounting"),
        ):
            list(ledger.localization(assignment=True, priced=True, stress=True))

    def test_independent_totals(self):
        path = HERE / "results/link-cost.json"
        official = audit.read(path)
        data = audit.read(HERE / "results/link-cost-audit.json")
        self.assertEqual(data["source"], digest(path))
        self.assertEqual(data["adapter"], digest(HERE / "link_cost_audit.py"))
        for k, v in data["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        for tag, key in (("complete", "results"), ("missing", "stress")):
            groups = data["results"][tag]
            self.assertEqual(groups["applications"].keys(), official[key].keys())
            for name, r in groups["applications"].items():
                table = official[key][name]
                self.assertEqual(
                    {k: r["exclusive_hits"][k] for k in trial.runner.ARMS},
                    table["unique"],
                )
                for arm, losses in table["loss"].items():
                    self.assertEqual(sum(r["counts"][arm].values()), r["cases"])
                    self.assertEqual(
                        {p: row[arm] for p, row in r["prices"].items()}, losses
                    )
                self.assertEqual(r["prices"]["10"]["defer_all"], table["defer_all"])
            combined = groups["pooled"]
            self.assertEqual(combined["cases"], 1383)
            for p, prices in combined["prices"].items():
                best = min(prices.values())
                winners = {k for k, v in prices.items() if v == best}
                self.assertEqual(
                    winners,
                    {
                        k
                        for k, (lo, hi) in combined["minimum_loss_intervals"].items()
                        if Fraction(lo) <= int(p)
                        and (hi is None or int(p) <= Fraction(hi))
                    },
                )
                for k, v in prices.items():
                    self.assertEqual(
                        v,
                        sum(r["prices"][p][k] for r in groups["applications"].values()),
                    )
