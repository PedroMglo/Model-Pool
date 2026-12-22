"""Recheck aggregate receipts without any public corpora or model weights."""

import unittest

from check import HERE, LOCK, digest
from question_options import ARMS, PLAN, WORK, b, choices
from question_options_score import MODES, compare, summarize


def observation(*links):
    return {"links": list(links), "seconds": 0.75, "loads": 2, "steps": 9}


class Options(unittest.TestCase):
    def test_blind_choices(self):
        def row(values):
            return {f"mc_answer{i}": v for i, v in enumerate(values, 1)}

        inputs = ["Z", "x", "a\nB", "A B"]
        target = choices(row(inputs))
        self.assertEqual(target, "A B | a B | x | Z")
        self.assertEqual(
            target,
            choices(
                {
                    **row(reversed(inputs)),
                    "correct_answer_num": 1,
                    "question": "ignored",
                }
            ),
        )
        with self.assertRaises(ValueError):
            choices(row(inputs[:3] + ["   "]))

    def test_rotate_target_only(self):
        records = compare(
            ["A", "B", "C"],
            ["A", "B", "D"],
            observation((0, 0), (2, 2)),
            observation((0, 0), (2, 1)),
            observation((1, 1)),
            {"A": 1, "B": 2, "C": 3, "D": 3},
        )
        self.assertEqual(records["question"]["same_passage_errors"], 1)
        self.assertEqual(records["options"]["same_passage_errors"], 0)
        self.assertEqual(records["agreement"]["correct"], 1)
        self.assertEqual(records["agreement"]["loss"], 1)
        self.assertEqual(records["rotated"]["wrong"], 1)
        self.assertEqual(records["rotated"]["correct"], 0)
        self.assertEqual(records["rotated"]["loss"], 12)
        for label in ("rotated", "agreement"):
            for key in ("seconds", "steps", "loads"):
                self.assertEqual(records[label][key], 2 * observation()[key])

    def test_integrity(self):
        for fault in (
            {"error": "timeout"},
            {"parity": [True, False]},
            {"links": [(0, 0), (0, 1)]},
        ):
            with self.assertRaises(ValueError):
                compare(
                    ["a", "b"],
                    ["a", "b"],
                    observation(),
                    {**observation(), **fault},
                    observation(),
                    {"a": 1, "b": 2},
                )

    def test_replay_summary(self):
        result = b.read(HERE / "results/question-options.json")
        plan = b.read(PLAN)
        self.assertEqual(plan["study"], digest(HERE / "question_options.py"))
        self.assertEqual(result["scorer"], digest(HERE / "question_options_score.py"))
        self.assertEqual(result["protocol"], LOCK)
        self.assertEqual(result["plan"], digest(PLAN))
        self.assertEqual(plan["control"], digest(HERE / "results/belebele.json"))
        self.assertEqual(plan["partition"], b.read(b.PLAN)["partition"])
        self.assertEqual(
            [result[k] for k in ("calls", "controls", "parity")], [128, 224, 6]
        )
        self.assertEqual(len(result["elapsed"]), 8)
        self.assertTrue(all(0 < s < plan["case_seconds"] for s in result["elapsed"]))
        self.assertNotIn(str(WORK), str(result))
        old = b.read(HERE / "results/belebele.json")["results"]
        self.assertEqual(set(result["results"]), {"partial", "disjoint"})
        for view, r in result["results"].items():
            blocks = result["blocks"][view]
            self.assertEqual(len(blocks), 8)
            self.assertEqual(summarize(blocks), r)
            self.assertEqual(set(r), set(ARMS))
            for arm, methods in r.items():
                self.assertEqual(set(methods), set(MODES))
                first = methods["question"]
                self.assertEqual(
                    first["same_passage_errors"],
                    result["question_same_passage_errors"][view][arm],
                )
                for k in ("loss", "wrong", "correct", "accepted", "steps", "loads"):
                    self.assertEqual(first[k], old[view]["methods"][arm][k])
                for name, stats in methods.items():
                    self.assertLessEqual(stats["same_passage_errors"], stats["wrong"])
                    self.assertEqual(stats["sources"], 412)
                    self.assertEqual(
                        stats["available"], 208 if view == "partial" else 0
                    )
                    self.assertEqual(
                        stats["loss"], 10 * stats["wrong"] + stats["missed"]
                    )
                    self.assertEqual(
                        stats["missed"],
                        stats["available"] - stats["accepted"] + stats["on_missing"],
                    )
                    self.assertEqual(
                        stats["correct"] + stats["wrong"], stats["accepted"]
                    )
                    if name in ("agreement", "rotated"):
                        for k in ("wrong", "correct"):
                            self.assertLessEqual(stats[k], first[k])
                        self.assertEqual(
                            stats["steps"], first["steps"] + methods["options"]["steps"]
                        )
                    if name == "agreement":
                        for k in ("wrong", "correct"):
                            self.assertLessEqual(stats[k], methods["options"][k])

    def test_fault_injection(self):
        before, after = (
            b.read(HERE / f"results/eligibility-{stage}.json")
            for stage in ("exactfile", "eligibility")
        )
        self.assertEqual(before["inputs"], after["inputs"])
        self.assertEqual(len(set(after["inputs"])), 6)
        for stage, report in (("exactfile", before), ("eligibility", after)):
            path = HERE / f"results/offline-{stage}.json"
            self.assertEqual(report["installation"], digest(path))
            self.assertEqual(
                report["wheel"], b.read(path)["installation"]["candidate"]["wheel"]
            )
            self.assertEqual(report["adapter"], digest(HERE / "qualification_probe.py"))
            self.assertEqual(report["protocol"], LOCK)
            self.assertEqual(len(report["cases"]), 10)
        self.assertEqual(before["cases"]["unchanged"], after["cases"]["unchanged"])
        self.assertEqual(
            {k for k, v in after["cases"].items() if v["status"] == "review"},
            {"unchanged"},
        )
        for k, reason in {
            "failed_control": "control_execution_failure",
            "failed_candidate": "execution_failure",
            "mixed_evaluators": "mixed_evaluators",
            "zero_total": "missing_cost",
            "impossible_total": None,
        }.items():
            self.assertEqual(before["cases"][k]["status"], "review")
            case = after["cases"][k]
            self.assertEqual(case["status"], "blocked" if reason else "rejected")
            if reason:
                self.assertEqual(case["blockers"], [reason])
