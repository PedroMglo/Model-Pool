"""Audit missing translations and unrelated targets independently."""

import unittest
from collections import Counter
from unittest.mock import patch

import additional_records as ledger
import distractors_audit as audit
import distractors_trial as trial
from check import HERE, LOCK, digest


class Population(unittest.TestCase):
    def test_population(self):
        plan = ledger.read(trial.PLAN)
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(plan["selection"], ledger.read(trial.study.PLAN)["selection"])
        self.assertEqual(plan["sources"].keys(), set(trial.NAMES))
        for name, spec in plan["sources"].items():
            for previous, _ in trial.PRIOR:
                self.assertNotIn(name, ledger.read(previous)["sources"])
            n = spec["counts"]["eligible"]
            reserve = spec["counts"]["distractors"]
            self.assertEqual(n - reserve, spec["available"])
            rows = {str(i): None for i in range(n + reserve)}
            primary, diagnostic = trial.groups(rows)
            _, _, a, b = primary
            _, _, left, right = diagnostic
            self.assertEqual(a, left)
            self.assertEqual(len(a), len(b))
            self.assertEqual(len(set(a) - set(b)), reserve)
            self.assertEqual(len(set(b) - set(a)), reserve)
            self.assertEqual([k for k in b if k in a], right)
            self.assertEqual(set(a) | set(b), rows.keys())
            self.assertEqual(
                [primary, diagnostic],
                list(trial.groups(dict(reversed(list(rows.items()))))),
            )

    def test_intersection(self):
        flags, links = audit.classify(
            "abcde", "abcxy", [(0, 0), (1, 3), (3, 2), (4, 4)]
        )
        self.assertEqual(
            list(flags.values()),
            ["correct", "wrong", "deferred", "spurious", "spurious"],
        )
        stats = audit.counters("abcde", "abcxy", flags, links)
        self.assertEqual(stats["links_to_distractors"], 2)
        self.assertEqual(stats["absent_to_distractors"], 1)
        self.assertEqual(stats["loss"], 31)
        before = audit.classify("abcde", "abc", [(0, 0), (1, 1), (3, 2)])
        diff = audit.transitions(before, (flags, links))
        self.assertEqual(diff["net_cost"], 20)
        self.assertEqual(diff["changed_target"], 1)
        self.assertEqual(diff["withheld_to_spurious"], 1)
        for edges in ([(0, 0), (0, 1)], [(0, 0), (1, 0)], [(-1, 1)], [(0, 2)]):
            with self.assertRaises(ValueError):
                audit.classify("ab", "ax", edges)

    def test_one_wrong_link_cost(self):
        r, _, _ = trial.summary(
            [
                (
                    "abc",
                    "abz",
                    {"links": [(0, 0), (1, 1), (2, 2)], "seconds": 1.0, "elapsed": 1.1},
                )
            ],
            False,
        )
        self.assertEqual(r["recall"], 1.0)
        self.assertEqual(r["f1"], 0.8)
        self.assertEqual(r["targets"], 2)
        self.assertEqual(r["accepted"], 3)
        self.assertEqual(r["absent_to_distractors"], 1)
        self.assertEqual(trial.study.cost.price(r)["10"], 10)


class Evidence(unittest.TestCase):
    def test_scores(self):
        path = HERE / "results/distractors.json"
        data = ledger.read(path)
        doc = ledger.read(HERE / "results/distractors-audit.json")
        self.assertEqual(doc["source"], digest(path))
        self.assertEqual(doc["protocol"], LOCK)
        self.assertEqual(doc["adapter"], digest(HERE / "distractors_audit.py"))
        for k, v in doc["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        self.assertEqual(data["receipt"], ledger.read(trial.PLAN))
        self.assertEqual(doc["applications"].keys(), set(trial.NAMES))
        for arm in audit.ALL:
            for track in ("results", "stress"):
                c = Counter(doc["aggregate"][track][arm])
                self.assertEqual(c["correct"] + c["wrong"] + c["deferred"], 153)
                self.assertEqual(c["withheld"] + c["spurious"], 36)
                self.assertEqual(
                    c["loss"], 10 * (c["spurious"] + c["wrong"]) + c["deferred"]
                )
                self.assertLessEqual(
                    c["links_to_distractors"], 0 if track == "stress" else 36
                )
                for name, run in doc["applications"].items():
                    group = data[track][name]
                    cost = (
                        group["defer_all"]
                        if arm == "defer_all"
                        else group["loss"][arm]["10"]
                    )
                    self.assertEqual(cost, run[track][arm]["loss"])
                    if arm not in ("lexical", "defer_all"):
                        self.assertEqual(group["methods"][arm]["parity"], [True] * 3)
            diff = doc["aggregate"]["adding_distractors"][arm]
            self.assertEqual(
                diff["net_cost"],
                doc["aggregate"]["results"][arm]["loss"]
                - doc["aggregate"]["stress"][arm]["loss"],
            )
            self.assertEqual(sum(v for k, v in diff.items() if "_to_" in k), 189)

    def test_accounting(self):
        opts = {
            "assignment": True,
            "priced": True,
            "adaptive": True,
            "distractors": True,
        }
        for stress in (False, True):
            rows = list(ledger.localization(**opts, stress=stress))
            self.assertEqual(len(rows), 24)
            self.assertEqual(
                sum(r.cases for r in rows if r.configuration == "adaptive"), 189
            )
            self.assertEqual(
                {r.scope.split for r in rows},
                {"diagnostic" if stress else "evaluation"},
            )
        data = ledger.read(HERE / "results/distractors.json")
        data["stress"]["keditbookmarks"]["methods"]["adaptive"][
            "links_to_distractors"
        ] = 1
        with (
            patch.object(ledger, "read", side_effect=[data, data["receipt"]]),
            self.assertRaisesRegex(ValueError, "Distractor accounting"),
        ):
            list(ledger.localization(**opts, stress=True))
