"""Audit PDF scope receipts even on installations without a PDF renderer."""

import copy
import json
import unittest

from check import HERE
from page_scope import PLAN, VERSIONS, anchors, assess
from page_scope_records import audit, records


class PageScope(unittest.TestCase):
    def test_population_and_previous_errors(self):
        results = list(records())
        self.assertEqual(len({r.key for r in results}), 16)
        current = [r for r in results if r.scope.split == "evaluation"]
        self.assertEqual(len(current), 8)
        self.assertEqual(sum(r.cases for r in current), 48)
        self.assertTrue(all(not r.blockers() for r in current))
        failed = [r for r in results if r.decisions.correct < r.cases]
        self.assertEqual(len(failed), 2)
        for r in failed:
            self.assertEqual(
                (
                    r.scope.split,
                    r.scope.capability,
                    r.scope.channel,
                    r.decisions.correct,
                    r.cases,
                ),
                ("diagnostic", "read_page", "analyze", 0, 9),
            )

    def test_anchors_exclude_cover_and_shared_terms(self):
        pages = [
            "header single",
            "header example single",
            "header second",
            "header fourth",
        ]
        self.assertEqual(
            list(anchors(pages)), [(2, "example"), (3, "second"), (4, "fourth")]
        )
        with self.assertRaises(ValueError):
            list(anchors(["header"] * 4))

    def test_correct_label_needs_content_and_provenance(self):
        out = {
            "execution": {
                "steps": ["read_page"],
                "steps_used": 1,
                "models_loaded": 0,
                "generative_calls": 0,
            },
            "status": "ok",
            "evidence": [
                {
                    "id": "e",
                    "capability": "read_page",
                    "source": 0,
                    "location": {"page": 2},
                }
            ],
            "result_evidence": {"read": ["e"]},
            "result": {"pages": [{"page": 2, "text": "common"}]},
        }
        self.assertEqual(assess(out, "read_page", 4, 2, "unique"), (False, 2))
        out["result"]["pages"][0]["text"] = "common unique"
        self.assertEqual(assess(out, "read_page", 4, 2, "unique"), (True, 2))
        out["evidence"][0]["location"]["page"] = 1
        with self.assertRaises(ValueError):
            assess(out, "read_page", 4, 2, "unique")

    def test_receipt_rejects_missing_or_inconsistent_measurements(self):
        pin = json.loads(PLAN.read_bytes())
        data = json.loads((HERE / "results/page-pagelimits.json").read_bytes())
        for corrupt in (
            lambda x: x["cases"].pop(),
            lambda x: x["cases"].__setitem__(1, x["cases"][0]),
            lambda x: x["cases"][4].update(actual=1),
            lambda x: x["cases"][4].update(seconds=70),
            lambda x: x["events"].update(online_worker=1),
            lambda x: x["guards"].update(hwloc=["clarify", 2]),
            lambda x: x.update(scan_controls=1),
        ):
            sample = copy.deepcopy(data)
            corrupt(sample)
            with self.assertRaises(ValueError):
                audit(sample, pin, VERSIONS[-1])
