"""Audit row layout, package identity and the external thread regression."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import additional_records as ledger
import candidate_offline_trial as candidate
import spatial_audit as audit
import spatial_trial as trial
from check import HERE, LOCK, digest


class Spatial(unittest.TestCase):
    def test_equal_shapes(self):
        native = "1 Second 3.0 1\n1 First 2.0 1\nTable 1. I\nTable 2. II"
        ordered = "Table 1. I\n1 First 2.0 1\nTable 2. II\n1 Second 3.0 1"
        p = {
            "page": 2,
            "native": {"status": "ok", "text": native},
            "rows": {"status": "ok", "text": ordered},
        }
        results, escalate = trial.predictions([p], {"1": [1, 1], "2": [1, 1]})
        self.assertEqual(escalate, [2])
        self.assertFalse(results["wrapped"])
        self.assertEqual(results["rows"], results["conditional"])
        self.assertEqual(results["rows"]["1", 1, 1], [(2, [2, 2], "2.0")])
        p["rows"]["status"] = "error"
        self.assertFalse(
            trial.predictions([p], {"1": [1, 1], "2": [1, 1]})[0]["conditional"]
        )

    def test_continuation(self):
        def page(number, year, n):
            text = (
                f"Table 1. Revisions\n{year}\n"
                + " ".join(audit.MONTHS[:n])
                + "\n1 Measure "
                + "2.0 " * n
                + "1"
            )
            return {"page": number, "rows": {"status": "ok", "text": text}}

        first = page(1, 2020, 12)
        shapes = {"1": [1, 14]}
        for rest in ([], [page(2, 2022, 2)], [page(2, 2021, 3)], [page(2, 2020, 2)]):
            self.assertFalse(audit.continuations([first, *rest], shapes))
        extra = audit.continuations([first, page(2, 2021, 2)], shapes)
        self.assertEqual(len(extra), 14)
        self.assertEqual(extra["1", 1, 13], (2, 2))

    def test_ledger(self):
        rows = list(ledger.spatial())
        self.assertEqual(len(rows), 8)
        self.assertTrue(all("not_mcp" in r.blockers() for r in rows))
        self.assertEqual({r.scope.origin for r in rows}, {"bea"})
        totals = {
            m: sum(r.decisions.correct for r in rows if r.configuration == m)
            for m in trial.MODES
        }
        self.assertEqual(
            totals,
            {"wrapped": 3112, "native_sections": 0, "rows": 3216, "conditional": 3672},
        )
        report = ledger.read(HERE / "results/spatial-audit.json")
        self.assertEqual(
            report["results"]["aug"]["exploratory"],
            {"added": 1206, "correct": 1206, "confirmed": 1206, "pages": [11, 12, 13]},
        )

    def test_missing_cost_stays_unknown(self):
        original = ledger.read

        def tamper(path):
            data = original(path)
            if path == audit.RESULT:
                data["results"]["sep"]["costs"]["rows"]["peak_kib"] = 1234
            return data

        with (
            patch.object(ledger, "read", side_effect=tamper),
            self.assertRaisesRegex(ValueError, "Spatial calls"),
        ):
            list(ledger.spatial())

    def test_controlled_transcripts(self):
        data = ledger.read(HERE / "results/thread-audit.json")
        self.assertEqual(data["protocol"], LOCK)
        self.assertEqual(data["adapter"], digest(HERE / "thread_audit.py"))
        self.assertEqual(data["probe"], digest(HERE / "speech_probe.py"))
        runs = data["results"]
        self.assertEqual(runs["before"]["engine"], runs["default"]["engine"])
        self.assertNotEqual(runs["after"]["engine"], runs["post-default"]["engine"])
        self.assertEqual(runs["after"]["engine"], ledger.read(trial.PLAN)["engine"])
        for key, row in runs.items():
            for method, r in row["groups"].items():
                fail = key == "before" and method.endswith("-16")
                self.assertEqual((r["n"], r["ok"], r["traced"]), (5, 5, 5))
                self.assertEqual(
                    (r["target"], r["empty_success"]), (0, 5) if fail else (5, 0)
                )

    def test_installations(self):
        limited = ledger.read(HERE / "results/offline-rows-limited.json")
        isolated = ledger.read(HERE / "results/offline-rows.json")
        self.assertTrue(isolated["different_namespace"])
        self.assertEqual(isolated["adapter"], digest(HERE / "disconnected_trial.py"))
        for x in limited, isolated["installation"]:
            self.assertEqual(x["adapter"], digest(HERE / "offline_trial.py"))
            self.assertEqual(x["baseline"], x["rollback"])
            self.assertEqual(x["tests"], 252)
            self.assertEqual(x["candidate"]["wheel"], limited["candidate"]["wheel"])

    def test_candidate_metadata_is_local(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder)
            package = source / "src/model_pool_mcp"
            package.mkdir(parents=True)
            files = [source / "pyproject.toml", package / "__init__.py"]
            for field, path in zip(("version", "__version__"), files, strict=True):
                path.write_text(f'{field} = "0.5.1"\n')
            with self.assertRaises(ValueError):
                candidate.label_candidate(source, "0.6.0")
            candidate.label_candidate(source, "0.6.0rc1")
            self.assertTrue(all("0.6.0rc1" in p.read_text() for p in files))
