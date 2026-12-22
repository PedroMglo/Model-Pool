"""Exercise unknown intents without reading private requests or loading models."""

import unittest
from unittest.mock import patch

import banking_trial as bank
import clinc_score as score
import clinc_trial as trial
from additional_records import RESULTS, clinc_support, missing_support
from check import HERE, digest
from squad_context import read

from examples.example_vote import ExampleVote
from model_pool_mcp.open_set import open_set


def sample(key, intent, guess):
    return {"id": key, "intent": intent, "labels": {"method": guess}}


class Unsupported(unittest.TestCase):
    def test_outside_vote_forces_abstention_even_if_unanimous(self):
        voter = ExampleVote([str(i) for i in range(16)], [42] * 8 + [0] * 8)
        ranks = bank.rank_lists({key: list(range(16)) for key in bank.NAMES}, 16)
        vote = trial.ballot(voter, ranks)
        self.assertEqual(set(vote["labels"]), set(bank.DECIDERS))
        self.assertEqual(set(vote["labels"].values()), {None})
        self.assertEqual(vote["top"]["bm25"], [42] * 8)
        ranks = bank.rank_lists(
            {key: list(reversed(range(16))) for key in bank.NAMES}, 16
        )
        self.assertEqual(trial.ballot(voter, ranks)["labels"]["cascade"], 0)

    def test_receipt_precedes_opening_test_targets(self):
        with (
            patch.object(trial, "verify", return_value={}),
            patch.object(trial, "load", side_effect=ValueError("seal")),
            patch.object(trial, "targets") as targets,
        ):
            with self.assertRaisesRegex(ValueError, "seal"):
                score.report()
            targets.assert_not_called()

    def test_withheld_outside_is_free(self):
        inside = [sample(0, 0, 0), sample(1, 1, None), sample(2, 1, 0)]
        outside = [sample(3, 42, None), sample(4, 42, 1)]
        cost = score.measure(inside, outside, "method")
        self.assertEqual(cost["pooled_precision"], 1 / 3)
        self.assertEqual(cost["pooled_coverage"], 3 / 5)
        self.assertEqual(cost["cost"], {"1": 3, "10": 21, "50": 101})
        self.assertEqual(score.utility(outside[0], "method"), 0)
        self.assertEqual(score.utility(outside[1], "method"), -10)
        self.assertFalse(
            score.qualifies(score.measure(inside[1:2], outside[:1], "method"))
        )

    def test_savings_reject_misaligned_cases(self):
        left = [sample(0, 1, 1), sample(1, 42, 1)]
        right = [sample(0, 1, 1), sample(1, 42, None)]
        self.assertEqual(
            score.savings(left, right, "method", "method", 10, 0)["delta"], 5
        )
        with self.assertRaisesRegex(ValueError, "Order"):
            score.savings(left, right[::-1], "method", "method", 10, 0)

    def test_audit_and_ledger(self):
        self.assertEqual(trial.plan(), read(trial.PLAN))
        rows = list(clinc_support())
        self.assertEqual(len(rows), 76)
        self.assertEqual(len({r.key for r in rows}), 76)
        self.assertTrue(all(r.blockers() for r in rows))
        self.assertEqual(sum(r.scope.channel == "joint" for r in rows), 64)
        data = read(RESULTS / "clinc.json")
        data["views"]["full"]["arms"]["known"]["methods"]["cascade"][
            "unsupported_false"
        ] += 1
        with (
            patch(
                "additional_records.read",
                side_effect=lambda p: data if p.name == "clinc.json" else read(p),
            ),
            self.assertRaisesRegex(ValueError, "CLINC proposal counts"),
        ):
            list(clinc_support())

    def test_replay_does_not_authorize_promotion(self):
        audit = read(RESULTS / "open-set.json")
        self.assertFalse(audit["promotion"])
        self.assertEqual(audit["adapter"], digest(HERE / "open_set_replay.py"))
        self.assertEqual(
            audit["implementation"],
            digest(HERE.parent / "src/model_pool_mcp/open_set.py"),
        )
        for key, source in (("banking", missing_support()), ("clinc", clinc_support())):
            records = {r.key: r for r in source}
            self.assertEqual(len(audit[key]) * 2, len(records))
            for method, result in audit[key].items():
                a, b = (records[k] for k in result["records"])
                self.assertEqual(a.configuration, method)
                self.assertEqual(result, open_set(a, b, 10))
                self.assertEqual(result["mode"], "offline_only")


class ProjectedMix(unittest.TestCase):
    def test_blind_selection(self):
        import clinc_transfer as transfer

        pin = transfer.plan()
        self.assertEqual(pin, read(transfer.PLAN))
        central = pin["selection"]["10"]
        self.assertEqual(central["supported_only"]["rule"], "cascade")
        self.assertEqual(central["all"]["rule"], trial.PRIMARY)
        self.assertEqual(central["single"]["rule"], "bm25.unanimous")
        self.assertNotEqual(pin["selection"]["50"]["all"]["rule"], trial.PRIMARY)

    def test_choice_rejects_population_drift_and_empty_inputs(self):
        import clinc_transfer as transfer

        from examples.review_choice import choose

        rows = transfer.group(missing_support())
        first = rows["cascade"]
        second = rows["withhold"]
        different = tuple(r.model_copy(update={"evidence": "a" * 64}) for r in second)
        for pairs in ([], [first, first], [first, different]):
            with self.assertRaises(ValueError):
                choose(pairs, supported=20, unsupported=1, error_cost=1)
        for n, m, w in ((0, 0, 10), (-1, 5, 0), (1, True, 10), (1, 0, 1.5)):
            with self.assertRaises(ValueError):
                choose([first], supported=n, unsupported=m, error_cost=w)
        for pair in (first, second):
            self.assertIsNone(
                choose([pair], supported=0, unsupported=100, error_cost=1)["rule"]
            )
        self.assertIsNone(
            choose([first], supported=20, unsupported=20, error_cost=10)["rule"]
        )

    def test_transfer_is_reproducible(self):
        import clinc_transfer as transfer

        report = transfer.report()
        self.assertFalse(report["promotion"])
        self.assertEqual(report, read(RESULTS / "clinc-transfer.json"))
