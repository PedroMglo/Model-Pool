"""Audit staged pack decisions and abstention on a broken proof."""

import asyncio
import copy
import json
import unittest

from catalog_records import PLAN, audit_case, records
from check import HERE

from examples.catalog_pack import checked, pack


class Pack(unittest.TestCase):
    def test_comparison_and_critical_coverage(self):
        rows = list(records())
        self.assertEqual(len({r.key for r in rows}), 12)
        previous = [r for r in rows if r.scope.split == "diagnostic"]
        current = [r for r in rows if r.scope.split == "evaluation"]
        self.assertEqual(len(current), 9)
        self.assertEqual(sum(r.cases for r in current), 96)
        self.assertEqual(sum(r.decisions.verified for r in current), 96)
        self.assertTrue(all(not r.blockers() for r in current))
        self.assertEqual(len(previous), 3)
        for r in previous:
            self.assertEqual(
                r.decisions.verified, 8 if r.scope.channel == "analyze" else 0
            )
            self.assertEqual("verification" in r.blockers(), r.scope.channel == "ask")
        results = json.loads((HERE / "results/catalog-equationcheck.json").read_bytes())
        self.assertEqual(
            sum(row["best"] > row["greedy"] for row in results["cases"]), 4
        )

    def test_corruption(self):
        tables = json.loads(PLAN.read_bytes())["catalogs"]
        row = json.loads((HERE / "results/catalog-equationcheck.json").read_bytes())[
            "cases"
        ][0]
        audit_case(tables, 0, row, False)
        for change in (
            lambda jobs: jobs["recover"]["result"].update(rational_values=["5", "1"]),
            lambda jobs: jobs["choose"]["result"].update(selected=[0, 0]),
            lambda jobs: jobs["tight"]["result"]["verification"].update(
                proof_rows=[0, 2]
            ),
            lambda jobs: jobs["admit"]["result"].update(witness=[1]),
            lambda jobs: jobs["choose"].update(seconds=70),
            lambda jobs: jobs.pop("recover"),
        ):
            sample = copy.deepcopy(row)
            change(sample["routes"]["pt"]["jobs"])
            with self.assertRaises(ValueError):
                audit_case(tables, 0, sample, False)

    def test_no_followup_without_verified_sizes(self):
        seen = []

        async def send(stage, cap, inputs, prompts):
            seen.append(stage)
            return {"status": "abstain"}

        with self.assertRaises(ValueError):
            asyncio.run(pack(send, [None, None], [2, 3], 1800, 20, 1))
        self.assertEqual(seen, ["recover"])
        with self.assertRaises(ValueError):
            asyncio.run(pack(send, [None, None], [2, 3], 1800, 21, 1))
        self.assertEqual(seen, ["recover"])

    def test_consumer_rejects_broken_chain(self):
        cap = "solve_linear"
        method = "rational_substitution"
        check = {
            "goal": "linear",
            "capability": cap,
            "method": method,
            "verified": True,
            "proposal_id": "e0",
            "verification_id": "e1",
        }
        response = {
            "status": "ok",
            "execution": {
                "steps": [cap],
                "steps_used": 2,
                "models_loaded": 0,
                "generative_calls": 0,
                "critical_checks": [check],
            },
            "result": {"verification": {"method": method, "verified": True}},
            "evidence": [
                {"id": "e0", "capability": cap, "depends_on": []},
                {"id": "e1", "capability": method, "depends_on": ["e0"]},
            ],
            "result_evidence": {"linear": ["e0", "e1"]},
        }
        self.assertEqual(checked(response, cap, "linear", method), response["result"])
        response["evidence"][1]["depends_on"] = []
        with self.assertRaises(ValueError):
            checked(response, cap, "linear", method)
