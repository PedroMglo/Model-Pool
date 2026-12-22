"""Verify the comparison population without installed UI catalogues or weights."""

import json
import unittest

from check import HERE, LOCK, digest
from localization import ARMS, NAMES, PLAN, groups
from localization_effect import report, summarize


class Localization(unittest.TestCase):
    def test_application_uncertainty(self):
        data = json.loads((HERE / "results/localization-effect.json").read_text())
        self.assertEqual(report(), data)
        mean = data["comparisons"]["dual_cosine"]
        self.assertEqual((mean["net_correct"], mean["net_errors"]), (57, 16))
        self.assertEqual(mean["equal_total_utility_penalty"], 57 / 16)
        self.assertAlmostEqual(mean["delta_per_case"]["5"]["estimate"], -23 / 2875)
        self.assertGreater(mean["extra_seconds_per_net_correct"], 0)
        lo, hi = mean["macro"]["f1"]["interval"]
        self.assertLess(lo, 0)
        self.assertGreater(hi, 0)
        agreement = data["comparisons"]["consensus"]
        self.assertEqual(agreement["equal_total_utility_penalty"], 948 / 10)
        self.assertIsNone(agreement["extra_seconds_per_net_correct"])
        self.assertLess(agreement["macro"]["f1"]["interval"][1], 0)

    def test_no_interval_for_one_application(self):
        groups = json.loads((HERE / "results/localization.json").read_text())["results"]
        group = {"dolphin": groups["dolphin"]}
        single = summarize(group, "dual_cosine")
        self.assertIsNone(single["equal_total_utility_penalty"])
        self.assertIsNone(single["macro"]["f1"]["interval"])
        self.assertIsNone(single["delta_per_case"]["0"]["interval"])

    def test_paired_scope(self):
        plan = json.loads(PLAN.read_text())
        self.assertEqual(plan["protocol"], LOCK)
        for k, v in plan["helpers"].items():
            self.assertEqual(digest(HERE / k), v)
        sources = plan["sources"]
        self.assertEqual(sources.keys(), set(NAMES))
        self.assertEqual(len({s["dataset"] for s in sources.values()}), len(NAMES))
        self.assertEqual(len({s["partition"] for s in sources.values()}), len(NAMES))
        self.assertEqual(sum(r["universe"] for r in sources.values()), 3317)
        self.assertEqual(sum(r["counts"]["eligible"] for r in sources.values()), 2875)
        for item in sources.values():
            self.assertEqual(sum(item["counts"].values()), item["universe"])
        engines = plan["engines"]
        self.assertEqual(engines.keys(), set(ARMS) - {"lexical"})
        self.assertEqual(engines["dual_cosine"], engines["consensus"])
        self.assertEqual(len(set(engines.values())), 3)

    def test_independent_order_preserves_pairs(self):
        for size in [11, 128, 129, 248, 480, 2147]:
            keys = list(range(size))
            blocks = list(groups(keys))
            self.assertEqual(blocks, list(groups(keys[::-1])))
            self.assertEqual([x for _, a, _ in blocks for x in a], keys)
            for _, a, b in blocks:
                self.assertEqual(a, sorted(b))
                self.assertNotEqual(a, b)
                self.assertLessEqual(len(b), 128)

    def test_scored_translations(self):
        from additional_records import localization

        report = json.loads((HERE / "results/localization.json").read_text())
        self.assertEqual(report["receipt"], json.loads(PLAN.read_text()))
        self.assertLess(report["max_case"], 1200)
        records = list(localization())
        self.assertEqual(len(records), 15)
        self.assertEqual(sum(not row.blockers() for row in records), 8)
        for name, exact, strict in [
            ("gnome-calendar", [22, 167, 182, 190, 85], 85),
            ("dolphin", [49, 373, 319, 353, 171], 171),
            ("coreutils", [1045, 1929, 1941, 1983, 1265], 1266),
        ]:
            group = report["results"][name]
            m = group["methods"]
            self.assertEqual([m[k]["correct"] for k in ARMS], exact)
            self.assertEqual(m["consensus"]["accepted"], strict)
            for k, row in m.items():
                self.assertEqual(row["failed_rows"], 0)
                self.assertAlmostEqual(
                    row["precision"], row["correct"] / row["accepted"]
                )
                if k != "lexical":
                    self.assertEqual(row["parity"], [True] * 3)
                    self.assertEqual(row["traced_blocks"], row["batches"])
            for team, peers in group["delta"].items():
                for peer, pair in peers.items():
                    self.assertEqual(
                        pair["gained"] - pair["lost"],
                        m[team]["correct"] - m[peer]["correct"],
                    )
                    self.assertEqual(
                        pair["new_errors"] + pair["shared_errors"],
                        m[team]["false_links"],
                    )
                    self.assertEqual(
                        pair["avoided_errors"] + pair["shared_errors"],
                        m[peer]["false_links"],
                    )
