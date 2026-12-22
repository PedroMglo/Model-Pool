import json
import unittest

from check import HERE, digest
from reading_refusals import inspect
from vision_dependencies import check_negative


def read(name):
    return json.loads((HERE / name).read_text())


class TraceReview(unittest.TestCase):
    def test_refusal_metadata(self):
        for scope, reason in [
            ("context", "ambiguous_context"),
            ("cap", "insufficient_evidence"),
        ]:
            f = {
                "phase": "execution",
                "charged_steps": ["rerank", "embed"],
                "worker_attempts": 1,
                "worker_errors": [],
                "code": reason,
                "step_limit": 3,
            }
            e = {
                "steps_used": 2,
                "generative_calls": 0,
                "models_loaded": 1,
                "peak_tree_rss_kib": 1024,
            }
            out = {
                "status": "abstain",
                "error": {"code": reason},
                "failure_trace": f,
                "execution": e,
                "errors": [{"support": {"decision": "outside_limit"}}],
            }

            def valid(change, out=out, scope=scope):
                result = inspect({**out, **change}, scope, 2)
                return all(v for k, v in result.items() if k != "token_limits")

            self.assertTrue(valid({}))
            for field in ("evidence", "result_evidence", "operations", "result"):
                self.assertFalse(valid({field: ["private"]}))
            for change in (
                {"worker_attempts": 0},
                {"charged_steps": []},
                {"phase": "planning"},
                {"worker_errors": [{"capability": "embed", "code": "cancelled"}]},
            ):
                self.assertFalse(valid({"failure_trace": {**f, **change}}))
            for change in (
                {"models_loaded": None},
                {"generative_calls": 1},
                {"peak_tree_rss_kib": 0},
                {"steps_used": 3},
            ):
                self.assertFalse(valid({"execution": {**e, **change}}))

    def test_all_reading_refusals(self):
        data = read("results/reading-refusals.json")
        self.assertEqual(data["plan"], digest(HERE / "reading-refusals-plan.json"))
        self.assertEqual(len(data["receipts"]), 35)
        self.assertEqual(
            {k: v["cases"] for k, v in data["arms"].items()},
            {"all": 14, "eight": 13, "mini": 3, "e5": 2, "reject": 2, "pool": 1},
        )
        for row in data["arms"].values():
            for field in [
                "loads_known",
                "peak_known",
                "refused",
                "traced",
                "ungenerated",
                "withheld",
            ]:
                self.assertEqual(int(row[field]), row["cases"])
        self.assertFalse(data["promotion"])

    def test_interruption_excluded(self):
        first = read("image-refusals-plan.json")
        second = read("image-refusals-tail-plan.json")
        self.assertEqual(
            second["initial_plan"], digest(HERE / "image-refusals-plan.json")
        )
        self.assertNotEqual(first["engine"], second["engine"])
        self.assertEqual(first["interrupted_not_repeated"], 2)
        self.assertEqual((first["cases"], second["cases"]), (3, 2))
        tail = read("results/image-refusals-tail.json")
        self.assertEqual(tail["plan"], digest(HERE / "image-refusals-tail-plan.json"))
        self.assertEqual(tail["verified_refusals"], 8)
        self.assertEqual(len(tail["receipts"]), 2)
        self.assertFalse(tail["promotion"])

    def test_diagnostic_operation_must_not_hold_a_result(self):
        cap = "detect_objects"
        op = {"capability": cap, "code": "dependency_missing"}
        o = {
            "status": "abstain",
            "error": op,
            "execution": {"models_loaded": 0, "generative_calls": 0, "steps_used": 1},
            "failure_trace": {
                "code": op["code"],
                "worker_errors": [op],
                "charged_steps": [cap],
            },
            "operations": [{"capability": cap, "error": op["code"], "elapsed_ms": 1}],
        }
        check_negative(o, cap)
        o["operations"][0]["result"] = {"private": True}
        with self.assertRaises(ValueError):
            check_negative(o, cap)

    def test_vision_profiles(self):
        for plan, adapter in [
            ("vision-dependencies", "vision_dependencies"),
            ("image-refusals", "image_refusals"),
            ("reading-refusals", "reading_refusals"),
        ]:
            pin = read(plan + "-plan.json")
            self.assertEqual(pin["adapter"], digest(HERE / (adapter + ".py")))
            for k, v in pin["helpers"].items():
                self.assertEqual(v, digest(HERE / k))
        data = read("results/vision-dependencies.json")
        before, after = data["observations"]
        self.assertNotEqual(before["engine"], after["engine"])
        for r in (before, after):
            self.assertEqual(r["plan"], digest(HERE / "vision-dependencies-plan.json"))
            self.assertEqual(set(r["methods"]), {"detect_objects", "embed_image"})
            self.assertTrue(0 < r["seconds"] < 240)
        for key in before["methods"]:
            self.assertEqual(before["methods"][key]["loads"], 0)
            self.assertEqual(
                before["methods"][key]["statuses"],
                ["error", "error", "abstain", "abstain"],
            )
            self.assertEqual(after["methods"][key]["statuses"], ["ok"] * 4)
            self.assertEqual(after["methods"][key]["loads"], 4)
