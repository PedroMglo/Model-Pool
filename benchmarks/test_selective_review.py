"""Audit the published policy replays without opening private samples."""

import json
import unittest

from additional_records import passage_routes, science_retrieval, scifact
from check import HERE, LOCK, digest

from model_pool_mcp import marginal


class SelectiveReview(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = json.loads((HERE / "results/selective-review.json").read_bytes())

    def test_receipts_and_independent_replays(self):
        data = self.report
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(data["script"], digest(HERE / "selective_review.py"))
        for folder, files in (
            (HERE, data["helpers"]),
            (HERE / "results", data["sources"]),
        ):
            for name, key in files.items():
                self.assertEqual(digest(folder / name), key)
        ledger = {
            r.key: r for r in (*scifact(True), *science_retrieval(), *passage_routes())
        }
        reports = [
            data["claims"],
            *data["science"]["arms"].values(),
            *(arm for lang in data["bilingual"].values() for arm in lang.values()),
        ]
        self.assertEqual(len(reports), 9)
        seen = set()
        for r in reports:
            pairs = marginal.DecisionPairs.model_validate_json(json.dumps(r["pairs"]))
            control = ledger[pairs.transitions.control]
            candidate = ledger[pairs.transitions.candidate]
            self.assertNotIn(pairs.key, seen)
            seen.add(pairs.key)
            result = marginal.escalation(control, candidate, 10, pairs)
            self.assertEqual(result, r["cli"])
            for name in (
                "replace_on_accept",
                "fallback_on_withheld",
                "require_agreement",
            ):
                measured = r["replay"][name]
                self.assertLessEqual(measured["max_steps"], control.scope.budget.steps)
                for key in (
                    "accepted",
                    "correct",
                    "wrong",
                    "coverage",
                    "precision",
                    "candidate_cases",
                    "loss",
                    "withheld",
                ):
                    self.assertEqual(result[name][key], measured[key])
                self.assertEqual(
                    measured["savings_per_case"]["delta"],
                    result[name]["savings_vs_control"] / control.cases,
                )

    def test_shared_mistakes_are_not_always_identical(self):
        data = self.report["science"]
        e5 = data["arms"]["e5-small"]
        self.assertEqual(e5["pairs"]["transitions"]["counts"][1][1], 45)
        self.assertEqual(e5["pairs"]["matching_wrong"], 15)
        self.assertEqual(e5["unlabelled_proposals"]["require_agreement"], 23)
        for encoder, arm in (
            ("e5-small", "primary"),
            ("paraphrase-minilm", "secondary"),
        ):
            before = data["arms"][arm]["replay"]["require_agreement"]
            after = data["arms"][encoder]["replay"]["require_agreement"]
            savings = data["dependence"][encoder]["savings_without_reused_vote"]
            self.assertEqual((before["loss"] - after["loss"]) / 887, savings["delta"])
            for row in self.report["bilingual"].values():
                raw = row[arm]["separate_votes"]
                mixed = row[arm]["replay"]["require_agreement"]
                self.assertEqual(raw["encoder"], encoder)
                self.assertEqual(
                    (mixed["loss"] - raw["loss"]) / 48,
                    raw["savings_without_reused_vote"]["delta"],
                )

    def test_claim_reference_and_rationale_limits(self):
        claims = self.report["claims"]
        hits = claims["retrieval"]
        self.assertEqual(
            hits["complete_first"],
            sum(hits["first_complete_" + k] for k in ("neutral", "correct", "wrong")),
        )
        self.assertLessEqual(hits["one_sentence_in_16"], hits["complete_16"])
        for k, r in claims["replay"].items():
            subset = claims["annotated"][k]
            self.assertEqual(
                r["accepted"], subset["accepted"] + claims["unlabelled_proposals"][k]
            )
            self.assertEqual(r["grounded"], subset["grounded"])
            self.assertLessEqual(subset["grounded"], subset["correct"])
        self.assertEqual(claims["annotated"]["require_agreement"]["grounded"], 17)
