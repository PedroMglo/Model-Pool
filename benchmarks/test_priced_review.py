"""Audit time-value choices, held-out denominators and rejection through the CLI."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import audited_records
import priced_records
import priced_review as review
from additional_records import read

from model_pool_mcp.tradeoff import TradeoffLimits


class PriceReview(unittest.TestCase):
    def test_interruption_never_replaces_missing_block(self):
        import priced_validation as validation
        from check import HERE, digest

        trial = read(HERE / "results/priced-interruption.json")
        interrupted = read(validation.INTERRUPTED)
        current = read(priced_records.PLAN)
        self.assertEqual(trial["receipt"], digest(validation.INTERRUPTED))
        self.assertEqual(trial["script"], digest(HERE / "priced_interruption.py"))
        self.assertIsNone(trial["primary"])
        self.assertFalse(trial["promotion"])
        self.assertEqual(trial["observed_complete_blocks"]["ask"], 99)
        self.assertEqual(interrupted["completed_calls"], 106)
        self.assertEqual(
            trial["results"]["gsettings-desktop-schemas"]["partial"]["blocks"], 1
        )
        frozen = read(validation.old.PLAN)
        self.assertEqual(current["profiles"], frozen["profiles"])
        self.assertEqual(current["criterion"], frozen["criterion"])
        self.assertTrue(set(frozen["sources"]).isdisjoint(current["sources"]))

    def test_abstention_requires_alignment_trace(self):
        import priced_validation as validation

        code = "insufficient_alignment_support"
        trace = {
            "phase": "execution",
            "code": code,
            "charged_steps": ["align"] + ["embed"] * 10,
            "worker_attempts": 2,
            "worker_errors": [],
        }
        out = {
            "status": "abstain",
            "error": {"code": code},
            "failure_trace": trace,
            "execution": {
                "generative_calls": 0,
                "steps_used": 11,
                "models_loaded": 2,
                "peak_tree_rss_kib": 1188320,
            },
        }

        def validate(response):
            return validation.validate(
                response, {}, "e5-small-centered", ["left"] * 80, ["right"] * 80, "pt"
            )

        row = validate(out)
        self.assertEqual(row["links"], [])
        self.assertEqual(row["abstention"], code)
        for bad in (
            {"result": {"alignments": [1]}},
            {"evidence": [{}]},
            {"result_evidence": {"align": ["e1"]}},
            {"failure_trace": trace | {"phase": "planning"}},
            {"failure_trace": trace | {"charged_steps": ["embed"] * 11}},
            {"failure_trace": trace | {"worker_errors": [{"code": "busy"}]}},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                validate(out | bad)

    def test_receipt(self):
        actual = review.report()
        saved = read(review.OUTPUT)
        packages = saved.pop("packages")
        self.assertEqual(actual, saved)
        self.assertEqual(
            packages["changed"], ["model_pool_mcp/cli.py", "model_pool_mcp/tradeoff.py"]
        )
        self.assertEqual(packages["old"], read(audited_records.PLAN)["wheel"])
        self.assertEqual(packages["new"], read(priced_records.PLAN)["wheel"])
        self.assertFalse(actual["promotion"])

    def test_frozen_options(self):
        pin = read(priced_records.PLAN)
        self.assertEqual(
            set(pin["profiles"]), {"6s-1000ms", "6s-5000ms", "15s-1000ms", "15s-5000ms"}
        )
        for key, p in pin["profiles"].items():
            self.assertEqual(p["fastest_choice"], review.BASELINE)
            self.assertEqual(
                p["choice"], review.TEAM if key == "15s-5000ms" else review.BASELINE
            )
            self.assertEqual(set(p["origins"]), set(audited_records.APPS))
            self.assertTrue(set(p["origins"]).isdisjoint(priced_records.APPS))
            self.assertEqual(p["limits"]["max_p95_ms"], int(key.split("s-")[0]) * 1000)
            self.assertEqual(
                p["limits"]["ms_per_loss_unit"], int(key.split("-")[1][:-2])
            )

    def test_reconciled_records(self):
        rows = priced_records.records()
        direct = [r for r in rows if r.scope.channel == "ask"]
        self.assertEqual(len(rows), 60)
        self.assertEqual(len(direct), 54)
        self.assertEqual(len({r.scope.dataset for r in rows}), 3)
        self.assertEqual(sum(r.decisions.unambiguous for r in direct), 108)
        self.assertTrue(all(r.decisions.traced == r.cases == 160 for r in direct))
        self.assertTrue(all("missing_audit" not in r.blockers() for r in direct))
        self.assertTrue(
            all(r.blockers() for r in rows if r.scope.split != "evaluation")
        )

    def test_actual_latency(self):
        r = next(r for r in review.training_rows() if r.scope.split == "evaluation")
        profile = read(priced_records.PLAN)["profiles"]["6s-1000ms"]
        limits = TradeoffLimits(**profile["limits"])
        for latency, flag in ((6000, False), (6000.1, True)):
            sample = r.model_copy(
                update={"resources": r.resources.model_copy(update={"p95_ms": latency})}
            )
            self.assertEqual("latency_limit" in review.issues(sample, limits), flag)

    def test_marginal_when_missing(self):
        # One false link avoided and two additional available links omitted.
        group = {
            "methods": {
                review.BASELINE: {"wrong": 1, "skipped": 0, "loss": 10},
                review.TEAM: {"wrong": 0, "skipped": 2, "loss": 2},
            },
            "efficiency": {
                review.BASELINE: {"total_ms": 10},
                review.TEAM: {"total_ms": 90},
            },
        }
        boundary = review.deltas(group, 10)
        self.assertEqual(boundary["break_even_ms"], 10)
        self.assertTrue(boundary["acceptable"])
        self.assertFalse(review.deltas(group, 9)["acceptable"])
        group["methods"][review.TEAM]["loss"] = 3
        with self.assertRaises(ValueError):
            review.deltas(group, 10)

    def test_cli_malformed_and_duplicate(self):
        profile = read(priced_records.PLAN)["profiles"]["15s-5000ms"]
        rows = review.training_rows()
        with tempfile.TemporaryDirectory() as root:
            paths = []
            for row in rows:
                path = Path(root) / (row.key + ".json")
                path.write_text(row.model_dump_json())
                paths.append(str(path))
            for bad, files in (
                ({"ms_per_loss_unit": 0}, paths),
                ({"mean_loss_metric": "not_loss"}, paths),
                ({}, paths[:-1]),
                ({}, paths + paths[:1]),
                ({"ms_per_loss_unit": "secret_marker"}, paths),
            ):
                result = subprocess.run(
                    [
                        sys.executable,
                        "-m",
                        "model_pool_mcp.cli",
                        "qualification",
                        "--tradeoff",
                        json.dumps(profile["limits"] | bad),
                        *files,
                    ],
                    capture_output=True,
                    timeout=60,
                    text=True,
                    check=False,
                )
                self.assertEqual(result.returncode, 1)
                self.assertFalse(result.stdout)
                self.assertEqual(
                    json.loads(result.stderr),
                    {"error": "invalid_request", "message": "Invalid request"},
                )
                self.assertNotIn(root, result.stderr)
                self.assertNotIn("secret_marker", result.stderr)
