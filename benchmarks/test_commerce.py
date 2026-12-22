"""Cross-check field accounting, transfer gates and the engineering replay."""

import unittest

import commerce_audit as audit
import commerce_score as s
import keyed_trial as keyed
from check import HERE, LOCK, digest

c = s.c
b = c.b


class Catalogue(unittest.TestCase):
    def test_population(self):
        plan = b.read(c.PLAN)
        self.assertEqual(plan["lock"], LOCK)
        self.assertEqual(plan["dataset"], b.read(c.DESIGN))
        self.assertTrue(
            set(plan["dataset"]["subjects"]).isdisjoint(b.read(c.h.DESIGN)["subjects"])
        )
        for name, sha in plan["helpers"].items():
            self.assertEqual(digest(HERE / (name + ".py")), sha)
        self.assertEqual(plan["requests"]["review"], c.k.ARGS)
        for arm in c.ARMS[1:]:
            self.assertEqual(plan["requests"][arm], c.single(arm))
            policy = plan["requests"][arm]["policy"].copy()
            policy.pop("exclude_models")
            self.assertEqual(policy, c.k.ARGS["policy"])
        self.assertEqual(
            sum(sum(row["sizes"]) for row in plan["counts"]["subjects"].values()), 512
        )

    def test_permutation(self):
        fields = [[j, 7 - j] for j in range(4)]
        self.assertEqual(audit.groups(fields), {(0, 1)})
        item = {
            "heading_lines": [1, 6],
            "source_index": 0,
            "target_index": 1,
            "verified": False,
            "line_pairs": [[2 + j, 10 - j] for j in range(4)],
            "support": 4,
        }
        self.assertEqual(audit.reindex([item]), {(0, 1)})
        self.assertEqual(s.checked([item], set(map(tuple, fields)), True), {(0, 1)})
        item["line_pairs"][0][1] = 6
        with self.assertRaises(ValueError):
            audit.reindex([item])
        with self.assertRaises(ValueError):
            s.checked([item], set(map(tuple, fields)), True)

    def test_errors_and_abstention(self):
        links = {(0, 1), (1, 0), (2, 0), (2, 3)}
        self.assertEqual(audit.unopposed(links), {(0, 1)})
        keys = [["a", "b", "c", "d"], ["d", "b", "c", "f"]]
        for pairs in (set(), {(0, 1)}, {(0, 1), (2, 2), (3, 3)}):
            self.assertEqual(
                audit.recount(keys, pairs), s.s.replay.classify(*keys, pairs)[0]
            )
        with self.assertRaises(ValueError):
            audit.recount(keys, links)

    def test_replay(self):
        data = b.read(HERE / "results/keyed.json")
        self.assertEqual(data["receipt"]["plan"], digest(c.k.PLAN))
        self.assertEqual(data["scorer"], digest(HERE / "keyed_score.py"))
        self.assertEqual(len(data["receipt"]["rows"]), 78)
        self.assertEqual(data["automatic_suggestions"], 0)
        self.assertFalse(data["promotion"])
        self.assertLessEqual(data["maximum_steps"], 64)
        self.assertEqual(set(data["results"]), set(c.k.NAMES))
        for name, views in data["results"].items():
            old = b.read(HERE / f"results/{name}.json")
            for view, row in views.items():
                reference = old["results"][view]["methods"][keyed.old.s.PRIMARY]
                self.assertEqual(
                    row["accepted"] + row["suggested"] + row["suppressed"],
                    reference["accepted"],
                )
                self.assertEqual(
                    row["correct"] + row["true_suggestions"] + row["suppressed_true"],
                    reference["correct"],
                )
                self.assertEqual(row["denials"], row["n"] * 2)
                self.assertEqual(row["parity"], 3 * int(view == "partial"))
