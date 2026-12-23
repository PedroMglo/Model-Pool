"""Question-to-evidence over scoped files uses the same contracts on CLI and MCP."""

import io
import json
import os
import sys
import tempfile
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pydantic import ValidationError

from model_pool_mcp.cli import main
from model_pool_mcp.errors import PoolError
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.source_question import SourceQuestion, ask_sources
from model_pool_mcp.source_ranking import alignment, match
from model_pool_mcp.source_readers import media_windows

QUESTION = "Que zonas está o arquivo de fotografia autorizado a consultar?"


class SourceTests(unittest.TestCase):
    def test_video_container_tail_preserves_the_final_frame_and_samples(self):
        self.assertEqual(list(media_windows(0, 30061)), [(0, 30061)])
        self.assertEqual(
            list(media_windows(500, 61400)), [(500, 30500), (30500, 61400)]
        )
        self.assertEqual(list(media_windows(50, 31050)), [(50, 30050), (30050, 31050)])
        self.assertEqual(list(media_windows(30000, 30061)), [(30000, 30061)])

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(
            os.environ, XDG_RUNTIME_DIR=temp.name, MODEL_POOL_HOME=temp.name
        )
        env.start()
        self.addCleanup(env.stop)
        self.file = self.root / "private.csv"
        self.file.write_text(
            'Item,Descrição,Zona\nA17,"Arquivo de fotografia\nAcervo de negativos",Oeste\nB90,Rádio,Norte\n'
        )
        self.spec = self.token(self.file)

    def token(self, path):
        ref = grant(path)["file_ref"]
        self.addCleanup(revoke, ref)
        return {"file_ref": ref}

    def query(self, sources=None, question=QUESTION, **kw):
        return SourceQuestion(
            question=question, sources=sources or [self.spec], strategy="lexical", **kw
        )

    def error(self, req, code, **kw):
        with self.assertRaises(PoolError) as err:
            ask_sources(req, **kw)
        self.assertEqual(err.exception.code, code)

    def test_literal_fields_require_exact_labels_and_complete_agreement(self):
        body = (
            "Press release date: 1969-07-06\nEarliest planned launch date: 1969-07-16\n"
        )
        document = self.root / "press.txt"
        document.write_text(body)
        press = self.token(document)
        result = ask_sources(
            self.query([press], literal_field="Earliest planned launch date")
        )
        proof = result["literal_field"]
        self.assertEqual(proof["status"], "verified")
        self.assertEqual(proof["matches"][0]["value"], "1969-07-16")
        citation = proof["matches"][0]
        self.assertEqual(body[citation["start"] : citation["end"]], citation["quote"])
        self.assertEqual(result["execution"]["generative_calls"], 0)
        self.assertEqual(
            ask_sources(self.query([press], literal_field="Actual launch date"))[
                "literal_field"
            ]["status"],
            "insufficient",
        )
        conflicting = self.root / "conflicting.txt"
        conflicting.write_text("Earliest planned launch date: 1969-07-17\n")
        # A limiting response must not hide a second, conflicting value.
        conflict = ask_sources(
            self.query(
                [press, self.token(conflicting)],
                literal_field="Earliest planned launch date",
                limit=1,
            )
        )
        self.assertEqual(conflict["literal_field"]["status"], "conflict")
        incomplete = ask_sources(
            self.query([press, self.spec], literal_field="Earliest planned launch date")
        )
        self.assertEqual(incomplete["literal_field"]["status"], "insufficient")

    def test_scoped_multiline_csv_and_another_source_keep_locations(self):
        other = self.root / "log.md"
        other.write_text("O arquivo está aberto aos sábados.")
        out = ask_sources(self.query([self.spec, self.token(other)]))
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["execution"]["steps_used"], 2)
        self.assertEqual(out["execution"]["generative_calls"], 0)
        hits = {
            x["candidate"]["source"]["source_id"]: x["candidate"] for x in out["hits"]
        }
        self.assertEqual(set(hits), {"source-1", "source-2"})
        self.assertEqual(hits["source-1"]["source"]["locator"], "record=1&lines=2-3")
        self.assertEqual(json.loads(hits["source-1"]["text"])["Zona"], "Oeste")
        self.assertEqual(hits["source-2"]["text"], other.read_text())
        self.assertTrue(out["evidence_only"])
        wire = json.dumps(out)
        for hidden in (
            str(self.file),
            self.file.name,
            self.spec["file_ref"],
            '"vector"',
        ):
            self.assertNotIn(hidden, wire)

    def test_repeated_bytes_are_marked_not_independent(self):
        out = ask_sources(self.query([self.spec, self.token(self.file)]))
        self.assertEqual(out["sources"][1]["identical_content_as"], "source-1")

    def test_requirements_must_share_an_excerpt_in_the_right_source(self):
        charges = self.root / "charges.csv"
        charges.write_text(
            "item,period,amount\nA17-1,2026-03,33.50\nA17,2026-02,44.50\n"
        )
        rates = self.token(charges)
        scope = {**rates, "required_terms": ["A17", "2026-03"]}
        result = ask_sources(
            self.query([self.spec, scope], "A17 arquivo", selection="per_source")
        )
        self.assertTrue(result["contact"]["has_anchor"])
        self.assertEqual(result["contact"]["unmet_source_requirements"], 1)
        self.assertTrue(result["abstained"])
        self.assertEqual(
            result["sources"][1]["text_requirement"]["status"], "not_observed"
        )
        self.assertTrue(
            all(
                h["candidate"]["source"]["source_id"] == "source-1"
                for h in result["hits"]
            )
        )
        for term in ("33", "50", "A17-10"):
            result = ask_sources(
                self.query([{**rates, "required_terms": [term]}], "A17")
            )
            self.assertFalse(result["hits"])
            self.assertTrue(result["abstained"])
        scope = {**rates, "required_terms": ["A17", "2026-02"], "require_unique": True}
        result = ask_sources(
            self.query([self.spec, scope], "A17 2026-02", selection="per_source")
        )
        self.assertFalse(result["abstained"])
        self.assertEqual(result["sources"][1]["text_requirement"]["status"], "matched")
        self.assertTrue(any("44.50" in h["candidate"]["text"] for h in result["hits"]))

    def test_unique_is_checked_before_limit_and_contact_after(self):
        data = self.root / "data.txt"
        data.write_text("Arquivo de fotografia. Arquivo de fotografia.")
        req = {**self.spec, "required_terms": ["Zona"], "require_unique": True}
        result = ask_sources(self.query([req], "Arquivo de fotografia", limit=1))
        check = result["sources"][0]["text_requirement"]
        self.assertEqual(
            (check["matching_chunks"], check["returned_chunks"], check["status"]),
            (2, 1, "ambiguous"),
        )
        self.assertTrue(result["abstained"])
        first = self.token(data)
        req = {**self.spec, "required_terms": ["rádio"]}
        result = ask_sources(self.query([first, req], "arquivo", limit=1))
        self.assertEqual(
            result["sources"][1]["text_requirement"]["status"], "outside_limit"
        )
        self.assertTrue(result["abstained"])
        for invalid in (
            {"require_unique": True},
            {"required_terms": ["rádio", "RADIO"]},
            {"required_terms": [".*"]},
            {"required_terms": [" "]},
            {"required_terms": ["note"], "require_unique": 1},
            {"required_terms": [str(i) for i in range(9)]},
        ):
            with self.assertRaises(ValidationError):
                self.query([{**self.spec, **invalid}])
        with self.assertRaises(ValidationError):
            self.query([req, {**first, "required_terms": ["arquivo"]}], limit=1)

    def test_per_source_budget_avoids_crowding(self):
        big = self.root / "many.csv"
        big.write_text("text\n" + "arquivo\n" * 90)
        sources = [self.token(big), self.spec]
        shared = ask_sources(self.query(sources, "arquivo", limit=2))
        per = ask_sources(
            self.query(sources, "arquivo", limit=2, selection="per_source")
        )

        def ids(out):
            return {h["candidate"]["source"]["source_id"] for h in out["hits"]}

        self.assertEqual(ids(shared), {"source-1"})
        self.assertEqual(ids(per), {"source-1", "source-2"})
        self.assertEqual(per["lexical_fields"], ["text", "source.section"])

    def test_cli_constraint_reports_the_missing_source(self):
        for term, expected in (("fotografia", 0), ("Rádio", 2)):
            command = [
                "model-pool",
                "ask-sources",
                QUESTION,
                "--strategy",
                "lexical",
                "--file",
                str(self.file),
                "--require",
                "1",
                "A17",
                "--require",
                "1",
                term,
                "--unique",
                "1",
                "--selection",
                "per_source",
            ]
            buf = io.StringIO()
            with patch.object(sys, "argv", command), redirect_stdout(buf):
                self.assertEqual(main(), expected)
            self.assertIn("A17" if not expected else "not_observed", buf.getvalue())
            self.assertNotIn(str(self.file), buf.getvalue())

    def test_automatic_cursor_and_explicit_column_projection(self):
        path = self.root / "terms.tsv"
        path.write_text("id\tnote\n" + "Z40\tskipped\n" * 122 + "B88\tlimited\n")
        source = self.token(path)
        out = ask_sources(self.query([source], "B88"))
        self.assertEqual(out["sources"][0]["records"], 123)
        self.assertEqual(
            out["hits"][0]["candidate"]["source"]["locator"], "record=123&lines=124-124"
        )
        spec = {
            **source,
            "record_window": {
                "columns": ["id"],
                "first_record": 122,
                "record_count": 1,
            },
        }
        selected = ask_sources(self.query([spec], "Z40"))
        self.assertEqual(selected["sources"][0]["next_record"], 123)
        self.assertEqual(selected["sources"][0]["scope"], "selected")
        self.assertNotIn("skipped", json.dumps(selected))

    def test_cli_mixed_file_scopes_are_bound_by_source_number(self):
        second = self.root / "other.tsv"
        second.write_text("id\tnote\nB90\texcluded\nA17\taligned\n")
        cmd = [
            "model-pool",
            "ask-sources",
            "Onde consta A17?",
            "--strategy",
            "lexical",
            "--file",
            str(self.file),
            "--file",
            str(second),
            "--json",
            "--scope",
            "2",
            '{"record_window":{"columns":["id","note"],"first_record":2}}',
            "--scope",
            "1",
            '{"record_window":{"columns":["Item"],"record_count":1}}',
            "--require",
            "2",
            "A17",
            "--unique",
            "2",
        ]
        buf = io.StringIO()
        with patch.object(sys, "argv", cmd), redirect_stdout(buf):
            self.assertEqual(main(), 0)
        result = json.loads(buf.getvalue())
        self.assertEqual([s["scope"] for s in result["sources"]], ["selected"] * 2)
        self.assertEqual(len(result["hits"]), 2)
        self.assertNotIn("fotografia", buf.getvalue())
        self.assertNotIn("excluded", buf.getvalue())
        self.assertIn("aligned", buf.getvalue())
        self.assertNotIn(str(second), buf.getvalue())

    def test_cli_rejects_nonselectors_and_repeated_or_misaddressed_scopes(self):
        base = ["model-pool", "ask-sources", QUESTION, "--file", str(self.file)]
        valid = '{"record_window":{"columns":["Item"]}}'
        for args in (
            ["0", valid],
            ["2", valid],
            ["-1", valid],
            ["1", valid, "--scope", "1", valid],
            ["1", "{}"],
            ["1", "[]"],
            ["1", '{"pages":null}'],
            ["1", '{"file_ref":"wrong"}'],
            ["1", '{"sheet_window":{},"pages":[1,1]}'],
            ["1", '{"pages":[1,1],"pages":[4,4]}'],
            ["1", '{"record_window":{"columns":["Item"],"columns":["Zona"]}}'],
        ):
            error = io.StringIO()
            with (
                self.subTest(args=args),
                patch.object(sys, "argv", base + ["--scope", *args]),
                patch("model_pool_mcp.references.grant") as mint,
                redirect_stderr(error),
            ):
                self.assertEqual(main(), 1)
                self.assertNotIn(str(self.file), error.getvalue())
                mint.assert_not_called()

    def test_absence_and_nearby_identifiers_do_not_pass(self):
        for question in (
            "A177 no arquivo?",
            "arquivo B900",
            'arquivo "fotograf"',
            "arquivo «zona 20»",
            "unknown",
            "o que?",
        ):
            with self.subTest(question=question):
                out = ask_sources(self.query(question=question))
                self.assertEqual(out["status"], "insufficient_evidence")
                self.assertTrue(out["abstained"])
        self.assertTrue(
            alignment("EX-200", [{"candidate": {"text": "ex-200."}}])["has_anchor"]
        )
        self.assertFalse(
            alignment("EX-200", [{"candidate": {"text": "ex-2001."}}])["has_anchor"]
        )

    def test_no_paths_urls_multiple_selectors_or_extra_instructions(self):
        for conf in (
            {"file_ref": str(self.file)},
            {"file_ref": "https://example.invalid"},
            {"path": str(self.file)},
            {**self.spec, "pages": [1, 2], "media_window_ms": [0, 1]},
            {**self.spec, "pages": [1, 33]},
            {**self.spec, "media_window_ms": [5, 5]},
            {**self.spec, "model": "other"},
        ):
            with self.assertRaises(ValidationError):
                self.query([conf])
        for pair in (
            [self.spec] * 2,
            [{"file_ref": "local:" + str(i) * 64} for i in range(5)],
        ):
            with self.assertRaises(ValidationError):
                self.query(pair)
        self.error(
            self.query([{**self.spec, "pages": [1, 1]}]), "unsupported_combination"
        )
        with self.assertRaises(ValidationError):
            self.query(question=" ")

    def test_admission_applies_before_file_processing_and_across_sources(self):
        with patch(
            "model_pool_mcp.source_question.selected", side_effect=AssertionError
        ):
            for policy, code in (
                ({"minimum_quality": "qualified"}, "quality_threshold"),
                ({"risk": "critical"}, "independent_verification_unavailable"),
                ({"exclude": ["literal"]}, "excluded"),
            ):
                self.error(self.query(policy=policy), code)
            cancelled = threading.Event()
            cancelled.set()
            self.error(self.query(), "deadline_or_cancelled", cancelled=cancelled)
        other = self.token(self.file)
        with patch.dict(os.environ, MODEL_POOL_MAX_STEPS="1"):
            self.error(self.query([self.spec, other]), "step_budget")
        with patch.dict(os.environ, MODEL_POOL_EXCLUDE="rows"):
            self.error(self.query(), "excluded")

    def test_revocation_at_last_operation_discards_all_results(self):
        second = self.token(self.file)
        req = self.query([self.spec, second])

        def late(run):
            result = match(run)
            self.assertTrue(result["hits"])
            revoke(self.spec["file_ref"])
            return result

        with patch("model_pool_mcp.source_ranking.match", side_effect=late):
            self.error(req, "invalid_reference")

    def test_file_change_and_limit_cannot_return_a_silent_prefix(self):
        self.file.write_text("A,B\n1,Arquivo\n")
        self.error(self.query(), "invalid_reference")
        path = self.root / "mass.csv"
        path.write_text("id,note\n" + "1,Arquivo\n" * 513)
        self.error(self.query([self.token(path)]), "input_limit")

    def test_cli_mints_and_revokes_transient_grants_on_both_paths(self):
        folder = next(self.root.glob("model-pool-grants-*"))
        for valid in (True, False):
            initial = set(folder.iterdir())
            command = [
                "model-pool",
                "ask-sources",
                QUESTION,
                "--strategy",
                "lexical",
                "--file",
                str(self.file),
                "--json",
            ]
            if not valid:
                command += ["--pages", "1", "2"]
            buf = io.StringIO()
            with (
                patch.object(sys, "argv", command),
                redirect_stdout(buf),
                patch("sys.stderr", io.StringIO()),
            ):
                code = main()
            self.assertEqual(code, 0 if valid else 1)
            if valid:
                self.assertEqual(json.loads(buf.getvalue())["sources"][0]["records"], 2)
            self.assertEqual(set(folder.iterdir()), initial)


class StdioSourceQueries(unittest.IsolatedAsyncioTestCase):
    async def test_real_stdio_list_and_grant(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, XDG_RUNTIME_DIR=tmp),
        ):
            path = Path(tmp) / "source.txt"
            path.write_text("Pombal. The dragonfly travels west.")
            token = grant(path)["file_ref"]
            try:
                opts = StdioServerParameters(
                    command=sys.executable,
                    args=["-m", "model_pool_mcp.server"],
                    env={
                        **{
                            k: os.environ[k]
                            for k in ("PATH", "PYTHONPATH", "HOME")
                            if k in os.environ
                        },
                        "XDG_RUNTIME_DIR": tmp,
                        "MODEL_POOL_HOME": tmp,
                    },
                )
                async with (
                    stdio_client(opts) as (read, write),
                    ClientSession(read, write) as session,
                ):
                    await session.initialize()
                    cap = (
                        await session.call_tool("capabilities", {})
                    ).structuredContent
                    self.assertIn("ask_sources_v1", cap["knowledge"]["tools"])
                    req = {
                        "request": {
                            "sources": [{"file_ref": token}],
                            "question": "Where is the dragonfly?",
                            "strategy": "lexical",
                        }
                    }
                    reply = (
                        await session.call_tool("ask_sources_v1", req)
                    ).structuredContent
                    self.assertEqual(reply["status"], "ok")
                    self.assertEqual(
                        reply["hits"][0]["candidate"]["text"], path.read_text()
                    )
                    revoke(token)
                    error = (
                        await session.call_tool("ask_sources_v1", req)
                    ).structuredContent
                    self.assertEqual(error["errors"][0]["code"], "invalid_reference")
                    self.assertNotIn("dragonfly", json.dumps(error))
            finally:
                revoke(token)
