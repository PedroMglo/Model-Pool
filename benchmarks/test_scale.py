"""Audit repeated inputs, spelling uncertainty and changed unit controls."""

import unittest

import scale_audit
import scale_score
import scale_trial as s
import units_diagnostic as diagnostic
from check import HERE, LOCK, digest


class ScaleAudit(unittest.TestCase):
    def test_scale_only(self):
        for unit, alternative in s.REPLACE.items():
            first = "Value 14 " + unit
            other = "Valor 14 " + unit
            edited = s.edit(first, other)
            self.assertEqual(edited, "Valor 14 " + alternative)
            self.assertEqual(
                scale_audit.change(other, edited), unit + "->" + alternative
            )
            self.assertFalse(diagnostic.uncertain(first, edited))
        for text in ("50%", "1/2 kg", "1.5 kg", "0 m", "100 m/s", "10 mm²", "-9 g"):
            self.assertIsNone(s.edit(text, text))
        for invalid in ("10 cm", "12 g", "12 cm!", "12 cm"):
            with self.assertRaises(ValueError):
                scale_audit.change("12 cm", invalid)

    def test_spelling_can_only_trigger_review(self):
        self.assertTrue(diagnostic.uncertain("4 cm and 5 cm", "4 e 5 cm"))
        self.assertTrue(diagnostic.uncertain("1 g and 3.2 grams", "1 g e 3,2 g"))
        self.assertFalse(diagnostic.uncertain("4 cm and 5 cm", "5 cm"))
        self.assertFalse(diagnostic.uncertain("4 cm and 5 cm", "4 e 5 m"))
        self.assertFalse(diagnostic.uncertain("4 cm and 5 cm", "4 cm e 5 cm"))
        self.assertFalse(diagnostic.uncertain("4 cm", "4"))

    def test_block_identity(self):
        rows = [[f"Value {i} kg", f"Valor {i} kg"] for i in range(1, 68)]
        a = s.blocks(rows)
        self.assertEqual(a, s.blocks(rows[::-1]))
        self.assertEqual([len(x["changed"]) for x in a], [34, 33])
        for item in a:
            _, clean = item["views"]["clean"]
            _, changed = item["views"]["changed"]
            self.assertEqual([x.replace(" kg", " g") for x in clean], changed)

    def test_separate_proposals_and_wrong_matches(self):
        cols = [["4 cm and 5 cm", "3 g"], ["3 kg", "4 e 5 cm"]]
        item = {"views": {"changed": cols}, "order": [1, 0], "changed": [1]}
        arms = {name: {"links": [[0, 1], [1, 0]]} for name in s.t.NAMES}
        arms.update({name + ".guard": {"links": [[1, 0]]} for name in s.t.NAMES})
        totals = scale_score.review(item, "changed", arms)
        for row in totals.values():
            self.assertEqual(
                row,
                {
                    "lost_true": 1,
                    "review_true": 1,
                    "review_false": 0,
                    "changed_accepted": 1,
                },
            )
        gates = scale_score.gates({"clean": totals, "changed": totals})
        self.assertFalse(gates["changed_rejected"])
        item["changed"] = [0, 1]
        failed = scale_score.review(item, "changed", arms)
        self.assertFalse(
            scale_score.gates({"clean": totals, "changed": failed})[
                "no_wrong_suggestions"
            ]
        )

    def test_no_natural_examples_is_inconclusive(self):
        counts = {
            k: {
                "lost_true": 0,
                "review_true": 0,
                "review_false": 0,
                "changed_accepted": 0,
            }
            for k in s.t.NAMES
        }
        result = scale_score.gates({"clean": counts, "changed": counts})
        self.assertFalse(result["natural_losses"])
        self.assertIsNone(result["all_natural_flagged"])

    def test_sealed_transfer(self):
        plan = s.b.read(s.PLAN)
        self.assertEqual(plan["lock"], LOCK)
        self.assertEqual(plan["prior"], digest(s.t.PLAN))
        self.assertEqual(plan["sources"]["design"], digest(s.DESIGN))
        for name, value in plan["helpers"].items():
            self.assertEqual(value, digest(HERE / (name + ".py")))
        spec = plan["sources"]
        self.assertTrue(set(spec["excluded"]).isdisjoint(spec["subjects"]))
        self.assertEqual(sum(spec["retained"].values()), spec["stats"]["retained"])
        self.assertEqual([sum(x[i] for x in plan["layout"]) for i in (2, 3)], [343, 62])
        self.assertEqual(plan["arms"], {name: s.t.config(name) for name in s.t.ARMS})

    def test_queue_excluded_from_decisions(self):
        from additional_records import unit_alignment

        rows = list(unit_alignment("scale"))
        self.assertEqual(len({x.key for x in rows}), 18)
        direct = [r for r in rows if r.scope.channel == "analyze"]
        self.assertEqual(len(direct), 12)
        report = s.b.read(scale_audit.REPORT)
        audit = s.b.read(HERE / "results/scale-audit.json")
        self.assertEqual(audit["study"], digest(scale_audit.REPORT))
        self.assertEqual(audit["script"], digest(HERE / "scale_audit.py"))
        self.assertEqual(sum(audit["swaps"].values()), 62)
        for row in direct:
            view = row.scope.domain.split(".")[-1]
            method = report["results"]["global_mmlu"][view]["methods"][
                row.configuration
            ]
            self.assertEqual(row.decisions.accepted, method["accepted"])
            self.assertEqual(row.decisions.correct, method["correct"])
            self.assertEqual(row.cases, 343)
            if row.configuration.endswith(".guard"):
                count = audit["audit"][view][row.configuration.split(".")[0]]
                self.assertEqual(count["correct_after"], row.decisions.correct)
                self.assertEqual(
                    count["wrong_after"], row.decisions.accepted - row.decisions.correct
                )
