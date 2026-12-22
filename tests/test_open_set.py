import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from test_qualification import experiment

from model_pool_mcp.cli import main
from model_pool_mcp.open_set import open_set, open_set_report
from model_pool_mcp.qualification import Decisions, seal


def records(correct=98, accepted=100, false=3, m=30):
    data = experiment(
        direction="min",
        metric="loss_per_source_10",
        score=(10 * (accepted - correct) + 120 - accepted) / 120,
        decisions=Decisions(accepted=accepted, correct=correct, failures=0),
    )
    data = data.model_copy(
        update={"scope": data.scope.model_copy(update={"universe": 120 + m})}
    )
    other = data.model_copy(
        update={
            "scope": data.scope.model_copy(
                update={"partition": seal("other"), "eligible": m}
            ),
            "cases": m,
            "metric": "unsupported_false_rate",
            "score": false / m,
            "decisions": None,
        }
    )
    return data, other


class OpenSet(unittest.TestCase):
    def test_pooled_errors_count_rejections_do_not_earn_credit(self):
        report = open_set(*records(), 10)
        self.assertEqual(report["supported"]["precision"], 0.98)
        self.assertEqual(report["unsupported"]["withheld"], 27)
        self.assertEqual(report["pooled"]["precision"], 98 / 103)
        self.assertEqual(report["pooled"]["coverage"], 103 / 150)
        self.assertFalse(report["pooled"]["observed_precision_ge_98"])
        self.assertEqual(report["loss"]["total"], 70)
        stress = report["sensitivity"]
        self.assertEqual(stress["unsupported_share_supremum_at_98"], 0)
        self.assertEqual(stress["precision_by_unsupported_percent"]["20"], 98 / 103)
        self.assertEqual(open_set(*records(), 0)["loss"]["total"], 20)

    def test_threshold_and_zero_support(self):
        for good, n, false, expected, limit in [
            (98, 100, 0, True, 1),
            (99, 100, 1, True, 3000 / (3000 + 98 * 120)),
            (97, 100, 0, False, None),
            (0, 0, 0, False, None),
            (0, 0, 1, False, None),
        ]:
            report = open_set(*records(good, n, false), 1)
            self.assertEqual(report["pooled"]["observed_precision_ge_98"], expected)
            self.assertEqual(
                report["sensitivity"]["unsupported_share_supremum_at_98"], limit
            )
            self.assertEqual(
                report["pooled"]["precision"], good / (n + false) if n + false else None
            )

    def test_identity_failures_and_metrics(self):
        a, b = records()
        for attr in (
            "configuration",
            "configuration_sha256",
            "engine",
            "evidence",
            "evaluator",
            "preregistration",
        ):
            with self.assertRaises(ValueError):
                open_set(a, b.model_copy(update={attr: seal("foreign")}), 10)
        for changes in (
            {"partition": a.scope.partition},
            {"language": "en"},
            {"eligible": 31},
            {"channel": "joint"},
        ):
            with self.assertRaises(ValueError):
                open_set(
                    a,
                    b.model_copy(update={"scope": b.scope.model_copy(update=changes)}),
                    10,
                )
        for changes in (
            {"score": None},
            {"score": 0.15},
            {"score": 1.1},
            {"score": -1.0},
            {"direction": "max"},
            {"cases": 29},
            {"metric": "accuracy"},
            {"decisions": a.decisions},
        ):
            with self.assertRaises(ValueError):
                open_set(a, b.model_copy(update=changes), 10)
        for changes in (
            {"score": 0.0},
            {"decisions": None},
            {"decisions": a.decisions.model_copy(update={"failures": 1})},
        ):
            with self.assertRaises(ValueError):
                open_set(a.model_copy(update=changes), b, 10)
        with self.assertRaises(ValueError):
            open_set(*records(false=2**60, m=2**60), 10)
        for cost in (-1, True, 1.0):
            with self.assertRaises(ValueError):
                open_set(a, b, cost)

    def test_cli_seals_order_and_privacy(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = records()
            paths = []
            for row in (a, b):
                path = Path(tmp) / (row.key + ".json")
                path.write_text(row.model_dump_json())
                paths.append(path)
            with self.assertRaises(ValueError):
                open_set_report(paths[:1], 10)
            with self.assertRaises(ValueError):
                open_set_report(paths[::-1], 10)
            for tampered in (False, True):
                if tampered:
                    paths[1].write_text(
                        b.model_copy(
                            update={"configuration": "secret"}
                        ).model_dump_json()
                    )
                out, err = io.StringIO(), io.StringIO()
                with (
                    patch.object(
                        sys,
                        "argv",
                        [
                            "model-pool",
                            "qualification",
                            "--open-set",
                            "10",
                            *map(str, paths),
                        ],
                    ),
                    contextlib.redirect_stdout(out),
                    contextlib.redirect_stderr(err),
                ):
                    self.assertEqual(main(), int(tampered))
                if tampered:
                    self.assertFalse(out.getvalue())
                    self.assertNotIn("secret", err.getvalue())
                    self.assertNotIn(tmp, err.getvalue())
                else:
                    self.assertEqual(json.loads(out.getvalue()), open_set(a, b, 10))
