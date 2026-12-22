"""Check the regression without requiring weights or the private manual."""

import unittest

from check import HERE, digest
from claim_cost import VERSIONS, audit
from claim_records import PLAN, read


class ClaimCost(unittest.TestCase):
    def test_strict_conflict_recovers_cost_without_changing_decisions(self):
        decisions = []
        for version in VERSIONS:
            data = read(HERE / "results" / f"claim-cost-{version}.json")
            wheel = read(HERE / "results" / f"offline-{version}.json")["installation"][
                "candidate"
            ]["wheel"]
            self.assertEqual(data["wheel"], wheel)
            self.assertEqual(data["plan"], digest(PLAN))
            self.assertEqual(data["script"], digest(HERE / "claim_cost.py"))
            self.assertEqual(
                data["isolation"],
                {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0},
            )
            self.assertEqual(len(data["rows"]), 4)
            self.assertEqual(
                [r["code"] for r in data["rows"]],
                ["conflict", "insufficient_evidence", None, None],
            )
            for row in data["rows"]:
                audit(row, version)
            decisions.append(
                [(r["language"], r["mode"], r["response"]) for r in data["rows"]]
            )
        self.assertEqual(decisions[0], decisions[1])
