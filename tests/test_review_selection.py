import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_open_set import records

from model_pool_mcp.cli import main
from model_pool_mcp.qualification import seal
from model_pool_mcp.review_selection import ReviewLimits, review_options, review_report


def option(
    name="rule", *, good=100, accepted=100, false=0, risk="standard", channel="joint"
):
    return tuple(
        r.model_copy(
            update={
                "configuration": name,
                "configuration_sha256": seal(name),
                "scope": r.scope.model_copy(update={"risk": risk, "channel": channel}),
            }
        )
        for r in records(good, accepted, false)
    )


def compare(*pairs, price=10, coverage=0.3, **limits):
    return review_options(
        pairs, ReviewLimits(error_cost=price, minimum_coverage=coverage, **limits)
    )


class ReviewSelection(unittest.TestCase):
    def test_population_shift_veto(self):
        broad = option("broad", false=1)
        narrow = option("narrow", good=70, accepted=70)
        original = compare(broad, narrow)
        self.assertEqual(original["choice"], "broad")
        self.assertNotIn("max_unsupported_percent", original["limits"])
        self.assertNotIn("stress", original["options"]["broad"])
        result = compare(broad, narrow, max_unsupported_percent=40)
        self.assertEqual(result["choice"], "narrow")
        item = result["options"]["broad"]
        self.assertEqual(item["issues"], ["stress_precision"])
        self.assertEqual(item["stress"]["40"]["precision"], 300 / 308)
        self.assertEqual(item["stress"]["0"]["precision"], 1)
        self.assertEqual(result, compare(narrow, broad, max_unsupported_percent=40))
        self.assertFalse(result["promotion"])

    def test_projected_coverage_and_no_proposals(self):
        p = option(good=60, accepted=60)
        self.assertEqual(compare(p, max_unsupported_percent=40)["choice"], "rule")
        result = compare(p, max_unsupported_percent=41)
        self.assertIsNone(result["choice"])
        self.assertEqual(result["options"]["rule"]["issues"], ["stress_coverage_limit"])
        stress = compare(p, max_unsupported_percent=100)["options"]["rule"]["stress"]
        self.assertIsNone(stress["100"]["precision"])
        self.assertFalse(stress["100"]["beats_withholding"])
        self.assertIn("stress_precision", stress["100"]["issues"])

    def test_no_gain_at_tie_and_observed_gate_retained(self):
        p = option(false=1)
        result = compare(p, price=75, max_unsupported_percent=25)
        self.assertIsNone(result["choice"])
        self.assertEqual(
            result["options"]["rule"]["issues"], ["stress_no_gain_over_withholding"]
        )
        result = compare(option(good=98, false=1), max_unsupported_percent=0)
        self.assertIsNone(result["choice"])
        self.assertEqual(result["options"]["rule"]["stress"]["0"]["issues"], [])
        self.assertIn("precision", result["options"]["rule"]["issues"])
        for value in (True, 1.5, "1", -1, 101):
            with self.assertRaises(ValueError):
                compare(p, max_unsupported_percent=value)

    def test_integer_precision_boundary(self):
        p = option(good=49, accepted=49, false=1)
        result = compare(p, max_unsupported_percent=20)
        self.assertEqual(result["choice"], "rule")
        self.assertEqual(result["options"]["rule"]["stress"]["20"]["precision"], 0.98)
        self.assertIsNone(compare(p, max_unsupported_percent=21)["choice"])

    def test_precision_includes_outside(self):
        self.assertEqual(compare(option(good=98))["choice"], "rule")
        result = compare(option(good=98, false=1))
        self.assertIsNone(result["choice"])
        self.assertIn("precision", result["options"]["rule"]["issues"])

    def test_never_select_tiny_or_empty(self):
        for count in (0, 12, 44):
            row = compare(option(good=count, accepted=count))
            self.assertIsNone(row["choice"])
            self.assertIn("coverage_limit", row["options"]["rule"]["issues"])
        self.assertEqual(compare(option(good=45, accepted=45))["choice"], "rule")

    def test_price_and_ties(self):
        a = option("broad", good=98)
        b = option("precise", good=70, accepted=70, channel="reference")
        self.assertEqual(compare(a, b)["choice"], "broad")
        self.assertEqual(compare(a, b, price=50)["choice"], "precise")
        self.assertEqual(compare(a, b, price=15), compare(b, a, price=15))
        self.assertEqual(compare(a, b, price=15)["choice"], "precise")
        self.assertIsNone(compare(a, price=50)["choice"])

    def test_runtime_caps_on_both_populations(self):
        a, b = option()
        self.assertEqual(
            compare((a, b), max_p95_ms=25, max_peak_mib=1)["choice"], "rule"
        )
        self.assertIsNone(compare((a, b), max_p95_ms=24)["choice"])
        b = b.model_copy(update={"resources": None})
        self.assertIsNone(compare((a, b), max_peak_mib=1)["choice"])
        self.assertIsNone(compare((a, b), max_p95_ms=1000)["choice"])
        self.assertIn(
            "missing_cost", compare((a, b))["options"]["rule"]["qualification_blockers"]
        )

    def test_scope_and_structure(self):
        for pairs in (
            (),
            (option(), option()),
            (option(risk="critical"),),
            (option(channel="ask"),),
            (
                option(),
                tuple(
                    r.model_copy(update={"engine": seal("other")})
                    for r in option("other")
                ),
            ),
        ):
            with self.assertRaises(ValueError):
                compare(*pairs)
        for args in (
            {"coverage": 0},
            {"coverage": 1.1},
            {"price": True},
            {"max_peak_mib": -1},
            {"x": 1},
        ):
            with self.assertRaises(ValueError):
                compare(option(), **args)
        with self.assertRaises(ValueError):
            review_report([Path("none")], {})

    def test_known_violation_blocks_review(self):
        a, b = option()
        for field in ("downloads", "leaks", "traced", "forbidden_operations"):
            bad = a.model_copy(
                update={"decisions": a.decisions.model_copy(update={field: 1})}
            )
            self.assertIsNone(compare((bad, b))["choice"])

    def test_cli_and_sanitized_error(self):
        with tempfile.TemporaryDirectory() as tmp:
            paths = []
            for row in option():
                path = Path(tmp) / (row.key + ".json")
                path.write_text(row.model_dump_json())
                paths.append(str(path))
            for invalid in (False, True):
                out, err = io.StringIO(), io.StringIO()
                limits = {"minimum_coverage": 0.3, "error_cost": 10}
                if invalid:
                    limits["private"] = "confidential"
                with (
                    patch.object(
                        sys,
                        "argv",
                        [
                            "model-pool",
                            "qualification",
                            "--review",
                            json.dumps(limits),
                            *paths,
                        ],
                    ),
                    contextlib.redirect_stdout(out),
                    contextlib.redirect_stderr(err),
                ):
                    self.assertEqual(main(), int(invalid))
                if invalid:
                    self.assertFalse(out.getvalue())
                    self.assertNotIn("confidential", err.getvalue())
                    self.assertNotIn(tmp, err.getvalue())
                else:
                    self.assertEqual(json.loads(out.getvalue()), compare(option()))
                    self.assertFalse(json.loads(out.getvalue())["promotion"])
