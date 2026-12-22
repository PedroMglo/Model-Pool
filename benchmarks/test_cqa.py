"""Offline QA for the joint duplicate experiment and marginal decision reports."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cqa_savings
import cqa_score
from additional_records import (
    HERE,
    LOCK,
    RESULTS,
    duplicate_questions,
    read,
    science_retrieval,
)
from check import digest
from cqa_trial import ARMS, PLAN
from passage_trial import A, B

from model_pool_mcp.marginal import Transitions, marginal


class DuplicateStudy(unittest.TestCase):
    def test_pins(self):
        plan = read(PLAN)
        self.assertEqual(plan["protocol"], LOCK)
        self.assertEqual(plan["n"], 1570)
        self.assertEqual(plan["corpus"], 40221)
        self.assertEqual(plan["development"], digest(RESULTS / "sciq.json"))
        for k, v in plan["helpers"].items():
            self.assertEqual(digest(HERE.parent / k), v)
        self.assertEqual(plan["arms"]["local"], {"retrieval_support_limit": 1})

    def test_labels_are_connected_transitively(self):
        ids = {"b": {"e", "f"}, "a": {"d", "e"}, "c": {"f", "g"}, "h": {"i"}}
        self.assertEqual(
            cqa_score.clusters(ids), {"a": "a", "b": "a", "c": "a", "h": "h"}
        )

    def test_missing_and_unknown_ids_fail_closed(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.tsv"
            head = "query-id\tcorpus-id\tscore\n"
            for body in ("a\td\t1\n", "a\td\t1\nb\te\t1\n", "a\td\t1\nb\td\t0\n"):
                path.write_text(head + body)
                with self.assertRaises(ValueError):
                    cqa_score.judgments(path, {"a", "b"}, {"d"})
            path.write_text(head + "a\td\t1\nb\td\t1\n")
            self.assertEqual(
                cqa_score.judgments(path, {"a", "b"}, {"d"}), {"a": {"d"}, "b": {"d"}}
            )

    def test_multiple_positives_and_shortlist_misses(self):
        guesses = {
            "local": 0,
            "index": 0,
            "adaptive": 1,
            A: 1,
            B: 1,
            "full": 1,
            "withhold": None,
        }
        rows = [
            ("a", ["x", "y"], guesses, False),
            ("b", ["x", "z"], {**guesses, "local": None}, True),
        ]
        labels = {"a": {"x", "z"}, "b": {"w"}}
        with self.assertRaisesRegex(ValueError, "Loss direction"):
            cqa_score.measure(rows, labels)
        data = cqa_savings.measure(rows, labels)
        self.assertEqual(data["groups"]["absent"]["n"], 1)
        self.assertEqual(data["methods"]["local"]["precision"], 1)
        self.assertEqual(data["methods"]["local"]["coverage"], 0.5)
        self.assertEqual(data["exclusive"]["local.only_team"], 1)
        self.assertEqual(data["methods"]["adaptive"]["wrong"], 2)
        self.assertEqual(data["savings"]["adaptive"]["delta"], 9.5)

    def test_loss_sign_is_the_only_change_after_measure(self):
        source = (HERE / "cqa_score.py").read_text().split("def measure(", 1)[1]
        replay = (HERE / "cqa_savings.py").read_text().split("def measure(", 1)[1]
        self.assertEqual(replay, source.replace("peer.loss(", "-peer.loss("))
        self.assertEqual(replay.count("-peer.loss("), 2)

    def test_literal_bypass_controls(self):
        x = {"query": "abc", "passages": ["abc", "xyz"]}
        base = {
            "models": [],
            "steps": 1,
            "top": [0],
            "status": "ok",
            "preview": {"encoder_order": []},
        }
        replies = {k: base.copy() for k in ARMS}
        replies["local"] = {
            "output": {"top": 0, "loads": 0, "decision": "exact"},
            "preview": {"encoder_order": []},
        }
        self.assertEqual(cqa_score.choices(x, replies, None)[0]["local"], 0)
        replies["adaptive"]["models"] = [A]
        with self.assertRaises(ValueError):
            cqa_score.choices(x, replies, None)

    def test_synthetic_receipt_cannot_turn_misses_into_hits(self):
        pin = read(PLAN)
        n = pin["n"]
        methods = {
            k: {
                "correct": n,
                "wrong": 0,
                "withheld": 0,
                "coverage": 1.0,
                "precision": 1.0,
                "cost": {"1": 0, "10": 0, "50": 0},
            }
            for k in [*ARMS, A, B, "full", "semantic_pair", "index", "withhold"]
        }
        methods["withhold"] = {
            "correct": 0,
            "wrong": 0,
            "withheld": n,
            "coverage": 0.0,
            "precision": None,
            "cost": {"1": n, "10": n, "50": n},
        }
        costs = {
            k: {
                "p50": 0.1,
                "p95": 0.2,
                "max": 0.3,
                "seconds": n,
                "peak_kib": 200,
                "loads": 0 if k == "native" else n,
            }
            for k in (
                "native",
                "primary",
                "secondary",
                "adaptive",
                "analyze",
                "pt",
                "en",
                "cli",
            )
        }
        data = {
            "plan": digest(PLAN),
            "promotion": False,
            "queries": n,
            "parity": n,
            "positives": n,
            "units": n,
            "preparation": 1,
            "case_max": 2,
            "decisions": {"bm25": n},
            "methods": methods,
            "costs": costs,
            "groups": {
                k: {"n": n, "methods": methods}
                for k in ("semantic", "present", "offered")
            },
            "savings": {
                "adaptive": {
                    "n": n,
                    "units": n,
                    "improved": 0,
                    "worse": 0,
                    "unchanged": n,
                    "delta": 0.0,
                    "interval": [0.0, 0.0],
                }
            },
            "checks": {"precision": True, "loss": False, "loads": True},
        }
        path = RESULTS / "cqa.json"
        with (
            patch(
                "additional_records.read",
                side_effect=lambda p: data if p == path else read(p),
            ),
            patch(
                "additional_records.digest",
                side_effect=lambda p: "1" * 64 if p == path else digest(p),
            ),
        ):
            rows = list(duplicate_questions())
            self.assertEqual(len(rows), 11)
            self.assertTrue(
                all(r.scope.channel == "joint" and r.blockers() for r in rows)
            )
            data["groups"]["absent"] = data["groups"].pop("present")
            with self.assertRaises(ValueError):
                list(duplicate_questions())

    def test_sciq_marginal_report_matches_ledger(self):
        report = read(RESULTS / "sciq-marginal.json")
        records = {r.configuration: r for r in science_retrieval()}
        self.assertEqual(report["cases"], 887)
        self.assertEqual(report["adapter"], digest(HERE / "paired_decisions.py"))
        for name, entry in report["comparisons"].items():
            old, new = records[name], records["local"]
            t = entry["transitions"]
            table = Transitions(
                control=old.key,
                candidate=new.key,
                pairing=t["pairing"],
                counts=tuple(tuple(r) for r in t["control_rows_candidate_columns"]),
            )
            result = marginal(old, new, 10, table)
            for k in ("transitions", "cost", "movements"):
                self.assertEqual(result[k], entry[k])
