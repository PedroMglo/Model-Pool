"""Portable controls for the article shortlist and the science retrieval study."""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import article_cap
import article_cap_score
import sciq_score
import sciq_trial
from additional_records import (
    HERE,
    LOCK,
    RESULTS,
    article_candidates,
    digest,
    read,
    science_retrieval,
)

from examples.index_review import ReviewIndex, confirm
from model_pool_mcp.qualification import seal


class IndexReview(unittest.TestCase):
    def test_tied_full_index_winner_is_not_a_confirmation(self):
        index = ReviewIndex(["port east", "port west", "train route"])
        self.assertEqual(index.candidates("port", limit=1), ([0], None))
        self.assertEqual(index.candidates("train"), ([2], 2))
        self.assertEqual(index.candidates("airplane"), ([], None))

    def test_shortlist_indices_differ_from_rank_positions(self):
        votes = [{"specialist": 2}, {"specialist": 1}]
        self.assertEqual(confirm(votes, 1, primary="specialist"), 1)
        self.assertIsNone(confirm(votes, 0, primary="specialist"))
        self.assertIsNone(confirm(votes, None, primary="specialist"))
        self.assertIsNone(confirm([{"specialist": 1.5}] * 2, 0, primary="specialist"))
        for k in (-1, 2, True, 0.5):
            with self.assertRaises(ValueError):
                confirm(votes, k, primary="specialist")

    def test_science_inventory_and_pins(self):
        plan = read(sciq_trial.PLAN)
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual((plan["n"], plan["known"]), (1000, 887))
        self.assertEqual(plan["sha256"], sciq_trial.SHA)
        self.assertEqual(plan["revision"], sciq_trial.REVISION)
        self.assertEqual(plan["previous"], digest(HERE / "global-plan.json"))
        for k, v in plan["helpers"].items():
            self.assertEqual(digest(HERE.parent / k), v)
        self.assertEqual(plan["arms"]["primary"]["exclude_models"], [sciq_trial.B])
        self.assertEqual(plan["arms"]["secondary"]["exclude_models"], [sciq_trial.A])
        self.assertEqual(plan["arms"]["native"], {"exclude": ["embed"]})

    def test_withholding_and_errors_have_distinct_costs(self):
        methods = (
            "local",
            "preferred_supported",
            "withhold",
            sciq_trial.A,
            sciq_trial.B,
            "index",
        )
        values = [
            ("alpha", dict.fromkeys(methods, "wrong") | {"confirmed": "withheld"}),
            ("beta", dict.fromkeys(methods, "withheld") | {"confirmed": "correct"}),
        ]
        outcome = sciq_score.compare(values)
        self.assertEqual(outcome["savings"]["local"]["delta"], 5)
        self.assertEqual(outcome["methods"]["confirmed"]["coverage"], 0.5)

    def test_science_receipt_rejects_relabelled_unknowns(self):
        plan = read(sciq_trial.PLAN)
        names = {
            *plan["arms"],
            *plan["models"],
            "full",
            "semantic_pair",
            "unique",
            "supported",
            "unanimous",
            "preferred",
            "preferred_lexical",
            "preferred_supported",
            "withhold",
            "index",
            "confirmed",
            "local",
            "reviewer_confirmed",
        }
        methods = {
            k: {
                "correct": 0,
                "wrong": 0,
                "withheld": 887,
                "coverage": 0,
                "precision": None,
                "cost": {"1": 887, "10": 887, "50": 887},
            }
            for k in names
        }
        costs = {}
        for arm in (*plan["arms"], "pt", "en", "cli"):
            factor = int(arm != "native")
            costs[arm] = {
                "first": {"loads": 4 * factor},
                "later": {"loads": 996 * factor},
                "all": {
                    "loads": 1000 * factor,
                    "p50": 1,
                    "p95": 2,
                    "max": 3,
                    "peak_kib": factor * 512,
                },
            }
        data = {
            "plan": digest(sciq_trial.PLAN),
            "promotion": False,
            "case_max": 30,
            "preparation": 1,
            "costs": costs,
            "known": {"n": 887, "methods": methods},
            "bounds": {
                k: {
                    "confirmed": 0,
                    "negative": 0,
                    "unknown": 0,
                    "withheld": 1000,
                    "precision": None,
                    "coverage": 0,
                }
                for k in names
            },
            "groups": {
                "absent": {"n": 0},
                "present": {"n": 887, "methods": methods},
                "consensus": {"n": 887, "methods": methods},
                "escalated": {"n": 0},
            },
        }
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("additional_records.RESULTS", Path(tmp)),
        ):
            (Path(tmp) / "global.json").symlink_to(RESULTS / "global.json")
            path = Path(tmp) / "sciq.json"
            path.write_text(json.dumps(data))
            records = list(science_retrieval())
            self.assertEqual(len(records), 19)
            self.assertTrue(
                all(
                    r.cases == 887
                    and r.scope.universe == 1000
                    and r.scope.channel == "joint"
                    for r in records
                )
            )
            data["bounds"]["confirmed"]["confirmed"] = 1
            path.write_text(json.dumps(data))
            with self.assertRaisesRegex(ValueError, "Science source coverage"):
                list(science_retrieval())

    def test_index_must_match_source_identity(self):
        from index_snapshot import validate

        with (
            patch("index_snapshot.digest", return_value="0" * 64),
            self.assertRaisesRegex(ValueError, "original"),
        ):
            validate(HERE.parent / "src")


class ArticleCap(unittest.TestCase):
    def test_reconstruct_selection_for_ties(self):
        chunks, eligible, leader = article_cap.expectation(
            "train schedule", ["train schedule west"] + ["train east"] * 9
        )
        self.assertEqual((len(chunks), eligible, leader), (10, [0], 0))

    def test_article_receipt_binds_coordinates_and_transport(self):
        lines = ["Ferry to port", "Ferry schedule west", "Return times"]
        expected = article_cap.expectation("ferry schedule", lines)
        self.assertEqual(expected[2], 1)
        output = {
            "status": "ok",
            "steps": 2,
            "loads": 1,
            "candidates": 3,
            "encoded": 2,
            "reason": "accepted",
            "first": [[1, 2, 0, len(lines[1])]],
            "context": [[i, i + 1, 0, len(t)] for i, t in enumerate(lines)],
        }

        def check():
            return article_cap_score.assess(
                {
                    "output": output,
                    "checks": {
                        name: {"receipt": seal(output), "seconds": 1.0, "peak": 400}
                        for name in ("analyze", "pt", "en", "cli")
                    },
                },
                "eight",
                (1, [(0, 5)]),
                expected,
                {"policy": article_cap.s.POLICY},
            )

        actual = check()
        self.assertEqual((actual["first"], actual["context"]), (0, 1))
        output["first"][0][-1] -= 1
        with self.assertRaisesRegex(ValueError, "coordinate"):
            check()

    def test_article_counts_stay_diagnostic(self):
        pin = read(article_cap.PLAN)
        self.assertEqual(
            pin["history"],
            {
                "context": 0,
                "stop": 48,
                "support": 47,
                "index": 764,
                "global": 95,
                "cap": 48,
            },
        )
        self.assertEqual(pin["protocol"], LOCK)
        self.assertEqual(pin["package"], digest(RESULTS / "offline-candidatecap.json"))
        for k, v in pin["helpers"].items():
            self.assertEqual(v, digest(HERE / k))
        records = list(article_candidates())
        self.assertEqual(len(records), 3)
        ledger = read(RESULTS / "ledger.json")
        for r in records:
            self.assertIn("no_independent_evaluation", r.blockers())
            self.assertIn(r.key, ledger["records"])
