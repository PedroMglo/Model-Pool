"""Audit the proof separately from the deployed implementation."""

import unittest

from literal_score import audit, mentions
from literal_trial import ARMS, request

from model_pool_mcp.qualification import seal


def fixture(passage="man(1) --locale=LANG"):
    case = {
        "refs": ["man(1)", "--locale"],
        "query": "man(1) --locale language",
        "passages": [passage] + ["man(1) --help"] * 7,
        "language": "en",
        "parity": False,
    }
    rows = {
        arm: {
            "input": seal(request(case, arm)),
            "checked": False,
            "seconds": 0.5,
            "loads": 1,
            "peak": 100,
            "top": 0,
        }
        for arm in ARMS
    }
    rows["guard"]["proof"] = [{"start": 0, "end": 6}, {"start": 7, "end": 15}]
    return case, rows


class LiteralProof(unittest.TestCase):
    def test_slices_and_reversed_proof(self):
        case, rows = fixture()
        self.assertEqual(audit(case, rows), {"prior": 0, "guard": 0, "unique": 0})
        rows["guard"]["proof"].reverse()
        with self.assertRaises(ValueError):
            audit(case, rows)

    def test_token_edges(self):
        refs = ["man(1)", "--locale"]
        for passage in (
            "otherman(1) --locale",
            "man(1) --locale-extra",
            "man(1) --LOCALE",
            "man(1) --locales",
        ):
            self.assertIsNone(mentions(passage, refs))
        self.assertEqual(
            mentions("man(1) --locale-extra --locale", refs)[1]["start"], 22
        )

    def test_false_agreement_and_avoidable_inference(self):
        case, rows = fixture("apropos(1) --locale")
        with self.assertRaises(ValueError):
            audit(case, rows)
        rows["guard"].update(top=None, proof=None)
        with self.assertRaises(ValueError):
            audit(case, rows)
        rows["guard"].update(loads=0, peak=0)
        self.assertEqual(audit(case, rows), {"prior": 0, "guard": None, "unique": None})

    def test_cannot_promote_another_candidate(self):
        case, rows = fixture()
        rows["prior"]["top"] = 1
        with self.assertRaises(ValueError):
            audit(case, rows)
        rows["guard"]["top"] = None
        rows["guard"]["proof"] = None
        self.assertEqual(audit(case, rows), {"prior": 1, "guard": None, "unique": 0})
        case["language"] = "pt"
        with self.assertRaises(ValueError):
            audit(case, rows)
