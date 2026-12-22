"""Audit the post-hoc bounds and the separate held-out transfer receipts."""

import json
import unittest
from copy import deepcopy

import intent_pairs as pairs
import intent_pairs_score as scoring
import team_value as value
from check import HERE, LOCK, digest
from pair_floor_fit import fit, retain


def read(name):
    return json.loads((HERE / "results" / (name + ".json")).read_text())


class TeamValue(unittest.TestCase):
    def test_floor_equality_and_no_false_partners(self):
        edges = [[0, 0, 0.7, 0.93], [1, 1, 0.95, 0.9299]]
        self.assertEqual(retain(edges, 50, 93), [[0, 0]])
        blocks = [(["a", "b"], ["a", "b"], edges, [[0, 0, 0.95, 0.92]])]
        self.assertIsNone(fit(blocks, "first"))
        self.assertEqual(fit(blocks, "second")["minimum"], [50, 93])
        self.assertIsNone(fit([(*blocks[0][:3], edges)], "both"))

    def test_ablation_score_order(self):
        calls = {
            scoring.FIRST: {"evidence": [[0, 0, 0.95]]},
            scoring.SECOND: {"evidence": [[0, 0, 0.92], [1, 1, 0.93]]},
            scoring.TEAM: {"evidence": [[0, 0, 0.98, 0.92], [1, 1, 0.71, 0.93]]},
        }
        links = scoring.project(calls, [50, 93])
        self.assertEqual(links[scoring.ALONE], [[1, 1]])
        self.assertEqual(links[scoring.TARGET], [[1, 1]])
        for field in (float("nan"), 1.1, -1.1):
            calls[scoring.TEAM]["evidence"][0][3] = field
            with self.assertRaises(ValueError):
                scoring.project(calls, [50, 93])

    def test_doublets_leave_only_singleton(self):
        terms = {"one": "a b", "two": "a b c", "three": "x y", "four": "y", "five": "z"}
        original = list(pairs.doublets(terms, terms))
        self.assertEqual(original, list(pairs.doublets(list(terms)[::-1], terms)))
        used = [k for pair in original for k in pair]
        self.assertEqual(len(set(used)), 4)
        self.assertEqual(len(used), 4)

    def test_prespecified_transfer(self):
        plan = pairs.b.read(pairs.PLAN)
        report = read("intent-pairs")
        calibration = read("pair-floor-fit")
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(report["plan"], digest(pairs.PLAN))
        self.assertEqual(plan["adapter"], digest(HERE / "intent_pairs.py"))
        self.assertEqual(report["scorer"], digest(HERE / "intent_pairs_score.py"))
        for key in ("helpers", "additional"):
            for name, sha in plan[key].items():
                self.assertEqual(digest(HERE / name), sha)
        self.assertEqual(calibration["adapter"], digest(HERE / "pair_floor_fit.py"))
        self.assertEqual(plan["floor"], calibration["arms"]["both"]["minimum"])
        self.assertEqual(calibration["capture"]["pins"], plan["pins"])
        self.assertFalse(set(plan["scenarios"]) & set(plan["excluded"]))
        self.assertEqual(sum(plan["scenarios"].values()), 704)
        self.assertEqual(report["gates"], scoring.gates(report["results"]))
        self.assertEqual(
            report["gates"],
            {
                "precision": True,
                "every_block": True,
                "lower_loss": False,
                "disjoint": False,
            },
        )
        self.assertTrue(all(0 < s < plan["case_seconds"] for s in report["elapsed"]))
        for view, record in report["results"].items():
            blocks = record["blocks"]
            self.assertEqual(len(blocks), 8)
            self.assertEqual(record, scoring.summary(blocks))
            methods = record["methods"]
            for method, r in methods.items():
                self.assertEqual(r["sources"], 704)
                self.assertEqual(r["available"], 352 if view == "partial" else 0)
                self.assertEqual(r["wrong"] + r["correct"], r["accepted"])
                self.assertEqual(10 * r["wrong"] + r["missed"], r["loss"])
                self.assertEqual(
                    r["available"] - r["accepted"] + r["on_missing"], r["missed"]
                )
                if method != scoring.TARGET:
                    contrast = record["contrasts"][method]
                    target = methods[scoring.TARGET]
                    self.assertEqual(contrast["saved"], r["loss"] - target["loss"])
                    self.assertEqual(
                        contrast["gained"] - contrast["lost"],
                        target["correct"] - r["correct"],
                    )
                    self.assertEqual(
                        contrast["added_errors"] - contrast["removed_errors"],
                        target["wrong"] - r["wrong"],
                    )
            for candidate, source in (
                (scoring.TARGET, scoring.TEAM),
                (scoring.ALONE, scoring.SECOND),
            ):
                for key in ("steps", "seconds", "loads", "peak"):
                    self.assertEqual(methods[candidate][key], methods[source][key])
                for key in ("correct", "wrong"):
                    self.assertLessEqual(methods[candidate][key], methods[source][key])

    def test_value_reconstruction(self):
        import historical_teams

        proof = read("team-value")
        audit = historical_teams.audit()
        self.assertEqual(proof["ledger"], audit["original"])
        self.assertEqual(audit["preserved"], 1555)
        self.assertEqual(audit["groups"], 22)
        self.assertEqual(proof["summary"]["counts"]["groups"], 22)
        for group in proof["groups"]:
            self.assertIn(group["single"], value.SINGLES)
            for k, x in group["contrasts"].items():
                self.assertNotIn(k, value.SINGLES)
                a, b = (group["methods"][name] for name in (group["single"], k))
                self.assertEqual(x["net_correct"], b["correct"] - a["correct"])
                self.assertEqual(
                    x["net_correct"] + x["net_wrong"], b["accepted"] - a["accepted"]
                )
                self.assertAlmostEqual(x["seconds_ratio"], b["seconds"] / a["seconds"])
                self.assertEqual(
                    x["beats_controls"],
                    min(x["gain"], x["vs_defer"], x["vs_lexical"]) > 0,
                )

    def test_holdout_choice_does_not_read_held_out_outcomes(self):
        groups = read("team-value")["groups"]
        for strict in (True, False):
            expected = value.replay(groups, strict=strict)["folds"]
            for i, fold in enumerate(expected):
                self.assertNotIn(fold["origin"], fold["from"])
                changed = deepcopy(groups[i])
                for row in changed["methods"].values():
                    row["blockers"] = ["tampered"]
                for row in changed["contrasts"].values():
                    row["gain"] = -999
                    row["beats_controls"] = False
                check = value.replay(
                    [*groups[:i], changed, *groups[i + 1 :]], strict=strict
                )["folds"][i]
                self.assertEqual(fold["choice"], check["choice"])
                if fold["choice"]:
                    self.assertEqual(check["status"], "blocked")
        with self.assertRaises(ValueError):
            value.nominate([groups[0], groups[0]], strict=True)
