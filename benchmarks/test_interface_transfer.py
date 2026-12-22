"""Audit the additional critical and PDF studies from their public records."""

import unittest
from itertools import combinations

import interface_records as interfaces
import typography_records as typography
from additional_records import RESULTS, read
from interface_trial import alternatives
from page_scope_records import audit
from readiness import bilingual_audits


class CatalogTransfer(unittest.TestCase):
    def test_subset_cost(self):
        files = [
            ["item", "digest", k, v]
            for k, v in [(2049, 5), (1025, 4), (1025, 4), (1, 1)]
        ]
        for cap in range(10):
            choices = [
                (sum((f[2] + 1023) // 1024 for f in combo), sum(f[3] for f in combo))
                for n in range(5)
                for combo in combinations(files, n)
            ]
            self.assertEqual(
                alternatives(files, cap)[0], max(v for w, v in choices if w <= cap)
            )

    def test_cost_and_witness(self):
        rows = read(interfaces.REPORT)["cases"]
        self.assertEqual(
            [
                (r["budget"], r["best"] - r["greedy"])
                for r in rows
                if r["best"] != r["greedy"]
            ],
            [(128, 5)],
        )
        self.assertEqual(sum(r["best"] == r["greedy"] for r in rows), 7)

    def test_initial_case_is_separate(self):
        rows = list(interfaces.records())
        self.assertEqual(sum(r.cases for r in rows if r.scope.split == "replay"), 12)
        self.assertEqual(sum(r.cases for r in rows if not r.blockers()), 84)
        for r in rows:
            self.assertEqual(r.scope.risk, "critical")
            self.assertEqual(r.decisions.verified, r.cases)
            self.assertEqual(r.decisions.traced, r.cases)

    def test_incomplete_critical_controls(self):
        pin = read(interfaces.PLAN)
        for corrupted in ("verification", "claim", "approximation", "denials"):
            data = read(interfaces.REPORT)
            row = data["cases"][3]
            jobs = row["routes"]["pt"]["jobs"]
            if corrupted == "verification":
                jobs["admit"]["result"]["verification"]["verified"] = False
            elif corrupted == "claim":
                jobs["recover"]["result"]["rational_values"][0] = "-1"
            elif corrupted == "approximation":
                row["greedy"] -= 1
            else:
                data["denials"] -= 1
            with self.assertRaises(ValueError):
                interfaces.audit(pin, data)


class PageTransfer(unittest.TestCase):
    def test_replay_is_not_another_sample(self):
        rows = list(typography.records())
        self.assertEqual(len(rows), 8)
        self.assertEqual(sum(r.cases for r in rows), 48)
        self.assertTrue(all(not r.blockers() for r in rows))
        parity = read(RESULTS / "typography-parity.json")
        self.assertEqual(len(parity["equal"]), 9)
        self.assertEqual(parity["checks"], 36)
        self.assertNotEqual(parity["shapes"]["ask"], parity["shapes"]["analyze"])

    def test_address_mismatch(self):
        data = read(typography.REPORT)
        target = next(r for r in data["cases"] if r["page"])
        target["actual"] = 1
        with self.assertRaises(ValueError):
            audit(data, read(typography.PLAN), "naturalview")

    def test_guard_drift(self):
        data = read(typography.REPORT)
        data["guards"]["ltxcmds"] = ["ok", 1]
        with self.assertRaises(ValueError):
            audit(data, read(typography.PLAN), "naturalview")

    def test_bilingual_coverage(self):
        groups = bilingual_audits([*interfaces.records(), *typography.records()])
        self.assertEqual(
            groups,
            {
                **{
                    cap: {"wayland-protocols"}
                    for cap in (
                        "solve_linear",
                        "check_constraints",
                        "optimize_selection",
                    )
                },
                "read_page": {"texlive-commands"},
                "count_pages": {"texlive-commands"},
            },
        )
