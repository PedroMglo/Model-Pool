"""Agreement, stopping, disjoint splits and score reconciliation without customer data."""

import unittest
from unittest.mock import patch

import banking_score as score
import banking_trial as trial
from check import HERE, digest
from squad_context import read

from examples.example_vote import ExampleVote


class VotingTest(unittest.TestCase):
    def setUp(self):
        self.items = [f"item {i}" for i in range(16)]
        self.labels = [0] * 8 + [1] * 8
        self.voter = ExampleVote(self.items, self.labels)
        self.zero = list(range(8))
        self.one = list(range(8, 16))
        self.partial = self.zero[:5] + self.one[:3]

    def test_majority_is_not_unanimity(self):
        self.assertEqual(self.voter.ballot(self.zero), (0, 0))
        self.assertEqual(self.voter.ballot(self.partial), (0, None))
        self.assertEqual(self.voter.ballot(self.one[:4] + self.zero[:4]), (None, None))
        self.assertEqual(self.voter.ballot(self.zero[:-1]), (None, None))

    def test_partial_or_repeated_evidence(self):
        self.assertEqual(self.voter.ballot([]), (None, None))
        self.items[7] = "  Item  6 "
        self.assertEqual(
            ExampleVote(self.items, self.labels).ballot(self.zero), (None, None)
        )
        self.items[8] = "ITEM 0"
        self.assertEqual(
            ExampleVote(self.items, self.labels).ballot(self.one), (None, None)
        )

    def test_malformed_inputs(self):
        for items, labels in (
            ([], []),
            ([""], [1]),
            (["a"], []),
            (["a"], [True]),
            (["a"], [None]),
        ):
            with self.assertRaises(ValueError):
                ExampleVote(items, labels)
        for row in ([0, 0], [True], [-1], [16], list(range(9))):
            with self.assertRaises(ValueError):
                self.voter.ballot(row)
        with self.assertRaises(ValueError):
            self.voter.cascade([])

    def test_stops_before_requesting_another_list(self):
        def lazy():
            yield self.zero
            self.fail("An extra provider ran after unanimity")

        self.assertEqual(self.voter.cascade(lazy()), (0, 1, "unanimous"))
        self.assertEqual(
            self.voter.cascade([self.partial, self.one, self.zero]),
            (None, 2, "conflict"),
        )
        self.assertEqual(
            self.voter.cascade([self.partial, self.zero]), (0, 2, "unanimous")
        )
        self.assertEqual(self.voter.cascade([self.partial]), (None, 1, "insufficient"))

    def test_proposals_require_all_lists_for_consensus(self):
        rows = trial.rank_lists(dict.fromkeys(trial.NAMES, self.zero + self.one), 16)
        self.assertEqual(trial.predict(self.voter, rows)["labels"]["consensus"], 0)
        rows["bm25"] = []
        decision = trial.predict(self.voter, rows)
        self.assertIsNone(decision["labels"]["consensus"])
        self.assertEqual(decision["steps"], 2)
        self.assertEqual(decision["labels"]["cascade"], 0)

    def test_no_label_load_before_rank_check(self):
        with (
            patch.object(trial, "load_ranks", side_effect=ValueError("Invalid seal")),
            patch.object(trial.build, "column") as load,
        ):
            with self.assertRaisesRegex(ValueError, "Invalid seal"):
                trial.decide({})
            load.assert_not_called()

    def test_hit_does_not_count_as_correct_decision(self):
        rows = []
        for i in range(3):
            values = dict.fromkeys(trial.DECIDERS)
            values["cascade"] = [0, 0, None][i]
            row = {
                "intent": i,
                "id": i,
                "labels": values,
                "steps": 2,
                "reason": "unanimous" if i < 2 else "insufficient",
                "positions": dict.fromkeys(trial.METHODS, 8),
            }
            rows.append(row)
        data = score.summarize(rows)
        self.assertEqual(data["hits"]["reserved"]["8"], 3)
        self.assertEqual(data["decisions"]["cascade"]["precision"], 0.5)
        self.assertEqual(data["decisions"]["cascade"]["coverage"], 2 / 3)
        self.assertEqual(data["decisions"]["cascade"]["cost"]["10"], 11)
        self.assertIsNone(data["decisions"]["withhold"]["precision"])
        self.assertEqual(data["cascade_savings"]["withhold"]["delta"], -8 / 3)
        self.assertFalse(data["replication_signal"])
        with self.assertRaises(ValueError):
            score.summarize([*rows, rows[0]])

    def test_source_pins(self):
        self.assertEqual(trial.plan(), read(trial.PLAN))
        pin = read(trial.build.PLAN)
        for key, value in pin["helpers"].items():
            self.assertEqual(digest(HERE / key), value)
        self.assertEqual(pin["overlap"], 7)
        self.assertEqual(pin["sizes"], {"query": 3080, "passage": 10003})

    def test_removed_examples_cannot_cast_votes(self):
        import banking_missing as missing

        self.assertEqual(read(missing.PLAN), missing.plan())
        self.assertEqual(len(set(missing.removed())), 15)

        def batch(i, expected):
            return {"result": {"vectors": [[i], [i + 1]], "role": "passage"}}

        packs = [(0, "sha"), (2, "sha"), (4, "sha")]
        flags = [False, False, True, False, False, True]
        with patch.object(missing, "checked", side_effect=batch):
            rows = list(missing.filter_batches(packs, flags))
            self.assertEqual([x["vectors"] for x in rows], [[[2]], [[5]]])
            with self.assertRaises(ValueError):
                list(missing.filter_batches(packs, flags + [True]))

    def test_no_gold_before_both_receipts(self):
        import banking_missing as missing

        with (
            patch.object(missing, "read", return_value={"sha256": "mock"}),
            patch.object(missing, "checked", side_effect=ValueError("Invalid seal")),
            patch.object(trial, "observations") as truth,
        ):
            with self.assertRaisesRegex(ValueError, "Invalid seal"):
                missing.report({})
            truth.assert_not_called()

    def test_ledger_keeps_unsupported_requests_apart(self):
        from additional_records import RESULTS, example_search, missing_support

        first = list(example_search())
        second = list(missing_support())
        self.assertEqual(len(first), 54)
        self.assertEqual(len(second), 38)
        self.assertTrue(all(x.blockers() for x in first + second))
        report = read(RESULTS / "banking-missing.json")
        for item in second:
            row = report["methods"][item.configuration]
            if item.metric == "unsupported_false_rate":
                self.assertEqual(item.cases, 600)
                self.assertIsNone(item.decisions)
                self.assertEqual(item.score, row["unsupported_false"] / 600)
            else:
                self.assertEqual(item.cases, 2480)
                self.assertEqual(
                    item.decisions.precision, row["supported"]["precision"]
                )
        report["methods"]["cascade"]["unsupported_false"] += 1
        with (
            patch(
                "additional_records.read",
                side_effect=lambda p: (
                    report if p.name == "banking-missing.json" else read(p)
                ),
            ),
            self.assertRaisesRegex(ValueError, "Pooled precision"),
        ):
            list(missing_support())

    def test_paired_cascade_changes(self):
        from additional_records import RESULTS, example_search, missing_support

        from model_pool_mcp.marginal import Transitions, marginal

        audit = read(RESULTS / "banking-marginal.json")
        self.assertEqual(audit["adapter"], digest(HERE / "banking_marginal.py"))
        for view, records in (
            ("full", example_search()),
            ("supported", missing_support()),
        ):
            study = audit[view]
            entries = {row.key: row for row in records}
            target = entries[study["candidate"]]
            self.assertEqual(target.cases, study["cases"])
            for name, entry in study["comparisons"].items():
                base = entries[entry["control"]]
                self.assertEqual(base.configuration, name)
                t = entry["transitions"]
                table = Transitions(
                    control=base.key,
                    candidate=target.key,
                    pairing=t["pairing"],
                    counts=tuple(tuple(r) for r in t["control_rows_candidate_columns"]),
                )
                data = marginal(base, target, 10, table)
                for key in ("cost", "transitions", "movements"):
                    self.assertEqual(data[key], entry[key])
