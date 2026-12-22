"""Receipt integrity, structural veto and independent second opinion."""

import asyncio
import unittest
from unittest.mock import AsyncMock

import numpy as np
import parameter_records as records
import schema_records as keys

from examples.parameter_review import parameters, review, signature, support

CODES = ["def a(alpha): pass", "def b(beta): pass", "def c(gamma): pass"]


class IndependentEvidence(unittest.TestCase):
    def test_extract_detached_section(self):
        doc = "Summary\n\nParameters\n----------\nleft, right : float\n    fake : token\n*args : names\nReturns\n-------\nout : bool"
        self.assertEqual(parameters(doc), ["args", "left", "right"])
        self.assertEqual(parameters("Examples\n--------\npretend : text"), [])
        self.assertEqual(
            signature("async def f(self, a, /, *args, x=1, **kw): pass"),
            {"a", "args", "x", "kw"},
        )
        with self.assertRaises(ValueError):
            signature("print('untrusted')")

    def test_ambiguity_can_never_be_direct(self):
        options, unique = support([["alpha"], ["alpha"], []], CODES)
        self.assertEqual(options, [[0], [0], [0, 1, 2]])
        self.assertEqual(unique, {})

    def test_contradiction_beats_both_encoders(self):
        encoder = AsyncMock(side_effect=[np.eye(3), np.eye(3)])
        out = asyncio.run(
            review(encoder, [["absent"], [], ["gamma"]], CODES, float("inf"))
        )
        self.assertEqual(
            out,
            {
                "links": {1: 1, 2: 2},
                "review": [0],
                "veto": [0],
                "structural": [2],
                "escalated": [1],
                "confirmed": [1],
            },
        )
        self.assertEqual(
            [call.args[0] for call in encoder.await_args_list], ["embed_code", "embed"]
        )

    def test_no_second_model_when_all_resolved(self):
        encoder = AsyncMock(return_value=np.eye(3))
        out = asyncio.run(
            review(encoder, [["absent"], ["beta"], ["gamma"]], CODES, float("inf"))
        )
        encoder.assert_awaited_once_with("embed_code")
        self.assertEqual(out["structural"], [1, 2])
        self.assertEqual(out["review"], [0])

    def test_timeout_and_secondary_failure(self):
        empty = [[], [], []]
        encoder = AsyncMock(side_effect=[np.eye(3), RuntimeError()])
        with self.assertRaises(TimeoutError):
            asyncio.run(review(encoder, empty, CODES, 0))
        encoder.assert_not_awaited()
        with self.assertRaises(RuntimeError):
            asyncio.run(review(encoder, empty, CODES, float("inf")))
        with self.assertRaises(ValueError):
            asyncio.run(
                review(AsyncMock(return_value=np.eye(2)), empty, CODES, float("inf"))
            )

    def test_complete_comparisons(self):
        rows = list(records.records())
        self.assertEqual(len(rows), 48)
        self.assertEqual(len({r.scope.partition for r in rows}), 8)
        self.assertEqual(sum(r.scope.channel == "joint" for r in rows), 32)
        for row in rows:
            self.assertIn("no_independent_evaluation", row.blockers())

    def test_reject_damaged_comparison(self):
        pin = records.read(records.PLAN)
        for change in (
            lambda d: d["branches"]["structural"].update(n=200),
            lambda d: d["runs"]["checked"]["encoders"]["embed"].update(calls=5),
            lambda d: d["quality"]["checked"].update(correct=-1),
            lambda d: d["against"]["consensus"].update(avoided=-1),
        ):
            data = records.read(records.REPORT)
            change(data["tracks"]["complete"]["groups"]["fsspec"])
            with self.assertRaises(ValueError):
                records.audit(data, pin)

    def test_json_inventory(self):
        rows = list(keys.records())
        self.assertEqual(len(rows), 8)
        self.assertEqual(sum(r.cases for r in rows), 160)
        for r in rows:
            self.assertEqual(r.decisions.selection, 1)
            if r.scope.split == "replay":
                self.assertEqual(r.score, 1)
                self.assertEqual(r.decisions.precision, 1)
        pin, data = keys.load("schema-pair")
        data["groups"]["escaped"]["pt"][0].update(exact=True)
        with self.assertRaises(ValueError):
            list(keys.experiments("schema-pair", pin, data))
