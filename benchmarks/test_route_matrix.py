"""Reconcile the same bilingual retrieval mission across the three snapshots."""

import json
import unittest

from check import HERE, LOCK, digest

A, B = "e5-small", "paraphrase-minilm"
PROVIDERS = {
    "both": [A, B],
    "one": [A],
    "exclude": [B],
    "absent": [B],
    "research_off": [A],
    "literal_control": [],
}
DENIED = {
    "quality": "quality_threshold",
    "critical": "independent_verification_unavailable",
}
EMPTY = {"native", "neither", "memory", "operation"}


def read(name):
    return json.loads((HERE / name).read_text())


class Routing(unittest.TestCase):
    def test_plan_and_controls(self):
        baseline = read("route-matrix-plan.json")
        self.assertEqual(baseline["protocol"], LOCK)
        self.assertEqual(
            set(baseline["variants"]), set(PROVIDERS) | EMPTY | set(DENIED)
        )
        for name, sha in baseline["files"].items():
            self.assertEqual(sha, digest(HERE / name))
        engines = set()
        for stage in ("matrix", "replay", "routing"):
            pin = read(f"route-{stage}-plan.json")
            engines.add(pin["engine"])
            for key, value in baseline.items():
                if key != "engine":
                    self.assertEqual(pin[key], value)
            if stage != "matrix":
                self.assertEqual(
                    pin["baseline_plan"], digest(HERE / "route-matrix-plan.json")
                )
                self.assertEqual(
                    pin["baseline"], digest(HERE / "results/route-matrix.json")
                )
                self.assertEqual(pin["adapter"], digest(HERE / "route_replay.py"))
            report = read(f"results/route-{stage}.json")
            self.assertEqual(report["plan"], digest(HERE / f"route-{stage}-plan.json"))
            self.assertEqual(len(report["rows"]), 24)
            for lang in ("pt", "en"):
                samples = [r for r in report["rows"] if r["direction"] == lang]
                self.assertEqual({r["mode"] for r in samples}, set(pin["variants"]))
                self.assertEqual(
                    len(
                        {r["input"] for r in samples if r["mode"] != "literal_control"}
                    ),
                    1,
                )
                self.assertEqual(len({r["input"] for r in samples}), 2)
                self.assertAlmostEqual(
                    report["totals"][lang], sum(r["total"] for r in samples)
                )
                self.assertLessEqual(report["totals"][lang], pin["case_seconds"])
        self.assertEqual(len(engines), 3)

    def test_execution_and_preview(self):
        baseline = read("results/route-matrix.json")["rows"]
        for stage in ("matrix", "replay", "routing"):
            pin = read(f"route-{stage}-plan.json")
            actual = read(f"results/route-{stage}.json")["rows"]
            for before, row in zip(baseline, actual, strict=True):
                mode = row["mode"]
                policy = pin["variants"][mode]["policy"]
                answer = row["responses"][0]
                selection = row["selection"]
                with self.subTest(stage=stage, mode=mode, lang=row["direction"]):
                    for field in (
                        "mode",
                        "input",
                        "direction",
                        "responses",
                        "plan",
                        "remaining",
                        "preview",
                    ):
                        self.assertEqual(row[field], before[field])
                    self.assertEqual(row["responses"], [answer] * 4)
                    self.assertEqual(answer["models"], PROVIDERS.get(mode, []))
                    self.assertLessEqual(row["seconds"], policy["max_seconds"])
                    self.assertLessEqual(answer["steps"], policy["max_steps"])
                    self.assertEqual(row["correct_first"], mode in PROVIDERS)
                    if mode in DENIED:
                        self.assertIsNone(selection)
                        self.assertEqual(answer["steps"], 0)
                        self.assertEqual(answer["code"], DENIED[mode])
                        self.assertEqual(row["preview"], answer["status"])
                        continue
                    self.assertEqual(row["preview"], "preview")
                    self.assertEqual(row["remaining"], policy["max_steps"] - 1)
                    self.assertEqual(answer["steps"], 1 + len(answer["models"]))
                    self.assertEqual(
                        answer["status"], "abstain" if mode in EMPTY else "ok"
                    )
                    self.assertEqual(
                        answer["code"],
                        "insufficient_evidence" if mode in EMPTY else None,
                    )
                    if stage == "matrix":
                        self.assertIsNone(selection)
                        continue
                    self.assertTrue(selection["advisory_only"])
                    self.assertEqual(selection["encoder_order"], answer["models"])
                    self.assertEqual(selection["skipped"], answer["skipped"])
                    self.assertEqual(
                        selection["native"],
                        "exact" if mode == "literal_control" else "none",
                    )
                    self.assertFalse(selection["may_stop_on_consensus"])
                    self.assertEqual(selection["insufficient_evidence"], mode in EMPTY)

    def test_preserve_intermediate_failure(self):
        before = read("results/daily-route-dev.json")
        after = read("results/daily-routing.json")[0]
        self.assertEqual(before["n"], after["n"])
        self.assertEqual(before["n"] - before["passed"], 4)
        self.assertEqual({r[1] for r in before["failed"]}, {"daily.py"})
        self.assertFalse(after["failed"])
        self.assertEqual(after["receipt"]["evaluator"], before["receipt"]["evaluator"])
