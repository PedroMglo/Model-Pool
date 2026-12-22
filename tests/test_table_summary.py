"""Streaming table summaries with exact filtering and no raw rows."""

import hashlib
import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp.contracts import AskRequest, Inputs, PoolError, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import independently_verify
from model_pool_mcp.native import describe
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import execute, preview


class TableSummary(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        env = patch.dict(
            os.environ, MODEL_POOL_HOME=folder.name, XDG_RUNTIME_DIR=folder.name
        )
        env.start()
        self.addCleanup(env.stop)
        self.path = Path(folder.name) / "data.csv"

    def request(self, content, spec):
        self.path.write_text(content)
        token = grant(self.path)["file_ref"]
        self.addCleanup(revoke, token)
        return Request(
            capabilities=["stats"], inputs={"table_summary": spec}, file_ref=token
        )

    def sorted_records(self, prompt):
        self.path.write_text("rows,linhas,price,preço\n1,2,12,12\n3,1,2,2\n2,3,7,7\n")
        token = grant(self.path)["file_ref"]
        self.addCleanup(revoke, token)
        req = Request(prompt=prompt, capabilities=["rows"], inputs={}, file_ref=token)
        self.assertEqual(preview(req)["status"], "preview")
        return execute(req)

    def test_explicit_sort_column_beats_rows_header(self):
        for prompt in ("Sort rows by price", "Ordena as linhas por preço"):
            with self.subTest(prompt=prompt):
                result = self.sorted_records(prompt)
                self.assertEqual(result["status"], "ok")
                self.assertEqual(result["result"]["records"], [2, 3, 1])
                self.assertEqual(result["execution"]["models_loaded"], 0)

    def test_sort_preserves_literal_headers_and_direction(self):
        for prompt, expected in (
            ("Sort by rows", [1, 3, 2]),
            ("Ordena por linhas", [2, 1, 3]),
            ("Sort the rows by price descending", [1, 3, 2]),
            ("Ordenar linhas por preço decrescente", [1, 3, 2]),
        ):
            with self.subTest(prompt=prompt):
                self.assertEqual(
                    self.sorted_records(prompt)["result"]["records"], expected
                )

    def test_sort_never_falls_back_to_rows_on_invalid_column(self):
        for prompt in ("Sort rows by missing", "Sort rows by", "Ordena linhas por"):
            with self.subTest(prompt=prompt):
                self.assertEqual(self.sorted_records(prompt)["error"]["code"], "column")

    def test_large(self):
        req = self.request(
            "a,b,value,secret\n"
            + "x,yes,0.10,private\nx,no,0.22,hidden\ny,yes,0.20,private\n" * 5000,
            {"group_by": ["a"], "sum_column": "value", "equals": {"b": "yes"}},
        )
        plan = preview(req)
        self.assertEqual(plan["status"], "preview")
        self.assertNotIn("yes", json.dumps(plan["planning"]["table_summary"]))
        out = execute(req)
        self.assertEqual(out["status"], "ok", out)
        self.assertEqual(out["execution"]["steps"], ["stats"])
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(out["execution"]["generative_calls"], 0)
        self.assertEqual(
            out["result"]["groups"],
            [
                {"key": ["x"], "count": 5000, "sum": "500.00"},
                {"key": ["y"], "count": 5000, "sum": "1000.00"},
            ],
        )
        self.assertEqual(out["result"]["scanned"], 15000)
        self.assertEqual(out["result"]["matched"], 10000)
        self.assertNotIn("private", json.dumps(out))
        self.assertNotIn("hidden", json.dumps(out))
        self.assertEqual(out["evidence"][0]["location"], {"records": 15000})
        for prompt in ("Calcula as estatísticas", "Calculate statistics"):
            answer = ask(
                AskRequest(instruction=prompt, file_ref=req.file_ref, inputs=req.inputs)
            )
            self.assertEqual(answer.get("result"), out["result"], answer)

    def test_multiline(self):
        req = self.request(
            '\ufeffa;b\n"one\ntwo";1\n"one\ntwo";-0.1\n',
            {"group_by": ["a"], "sum_column": "b", "delimiter": ";"},
        )
        self.assertEqual(
            execute(req)["result"]["groups"],
            [{"key": ["one\ntwo"], "sum": "0.9", "count": 2}],
        )

    def test_failures(self):
        for text, spec, code in [
            ("a,b\nx,1\n", {"equals": {"b": "01"}}, "empty_result"),
            ("a,b\nx,1e30\n", {"sum_column": "b"}, "invalid_number"),
            ("a,b\nx\n", {}, "table"),
            ("a,a\nx,y\n", {}, "table"),
            ("a,b\nx,y\n", {"group_by": ["c"]}, "column"),
            (
                "a,b\n" + "".join(f"{i},x\n" for i in range(1001)),
                {"group_by": ["a"]},
                "group_limit",
            ),
        ]:
            with self.subTest(code=code):
                self.assertEqual(
                    execute(self.request(text, spec))["error"]["code"], code
                )
        with self.assertRaises(ValueError):
            Inputs(table_summary={"group_by": ["a", "a"]})
        req = self.request("a,b\nx,1\n", {})
        req.prompt = "Filter b=1"
        self.assertEqual(preview(req)["error"]["code"], "conflicting_sources")

    def test_population_guard(self):
        spec = {"equals": {"include": "1"}, "expected_matches": 2, "unique_by": "id"}
        for data, code in [
            ("a,1\nb,0\n", "coverage_conflict"),
            ("a,1\na,1\n", "identity_conflict"),
            (",1\na,1\n", "identity_conflict"),
        ]:
            req = self.request("id,include\n" + data, spec)
            out = execute(req)
            self.assertEqual(out["status"], "abstain", out)
            self.assertEqual(out["error"]["code"], code)
            self.assertFalse(out.get("result"))
        req = self.request("id,include\na,1\nb,1\na,0\n", spec)
        self.assertEqual(execute(req)["result"]["matched"], 2)

    def test_matching_membership_after_filter(self):
        # Sorted order, byte lengths and newlines are part of the wire contract.
        raw = b"\x00\x00\x00\x03a\nb\x00\x00\x00\x02\xc3\xa9"
        expected = hashlib.sha256(raw).hexdigest()
        spec = {
            "unique_by": "id",
            "expected_keys_sha256": expected,
            "sum_column": "amount",
            "equals": {"keep": "yes"},
        }
        req = self.request('id,keep,amount\né,yes,2\né,no,9\n"a\nb",yes,-0.01\n', spec)
        for risk in ("standard", "critical"):
            req.policy.risk = risk
            plan = preview(req)
            self.assertTrue(plan["planning"]["table_summary"]["check_keys"])
            out = execute(req)
            self.assertEqual(out["status"], "ok", out)
            self.assertIs(out["result"]["keys_checked"], True)
            self.assertEqual(out["result"]["groups"][0]["sum"], "1.99")
            self.assertNotIn(expected, json.dumps([plan, out]))
            self.assertNotIn(r"a\nb", json.dumps([plan, out]))

    def test_same_size_and_sum_different_members(self):
        expected = hashlib.sha256(b"\0\0\0\1a\0\0\0\2bc").hexdigest()
        for rows in ("ab,1\nc,2\n", "a,1\na,2\n", "a,1\nbd,2\n"):
            req = self.request(
                "id,n\n" + rows,
                {
                    "unique_by": "id",
                    "expected_matches": 2,
                    "sum_column": "n",
                    "expected_keys_sha256": expected,
                },
            )
            for risk in ("standard", "critical"):
                req.policy.risk = risk
                out = execute(req)
                self.assertEqual(out["status"], "abstain", out)
                self.assertEqual(out["error"]["code"], "identity_conflict")
                self.assertNotIn("result", out)
                self.assertNotIn(expected, json.dumps(out))

    def test_critical_membership_independent_of_first_pass(self):
        expected = hashlib.sha256(b"\0\0\0\1a").hexdigest()
        req = self.request(
            "id\nb\n", {"unique_by": "id", "expected_keys_sha256": expected}
        )
        req.policy.risk = "critical"
        with patch("model_pool_mcp.table_summary.key_digest", return_value=expected):
            out = execute(req)
        self.assertEqual(out["error"]["code"], "verification_conflict")
        self.assertNotIn("result", out)
        from model_pool_mcp.table_summary import summarize

        def mutate(stream, ext, spec, check):
            spec.expected_keys_sha256 = hashlib.sha256(b"\0\0\0\1b").hexdigest()
            return summarize(stream, ext, spec, check)

        with patch("model_pool_mcp.table_summary.summarize", side_effect=mutate):
            out = execute(req)
        self.assertEqual(out["error"]["code"], "verification_conflict")
        self.assertEqual(req.inputs.table_summary.expected_keys_sha256, expected)

    def test_membership_requires_valid_digest_and_column(self):
        for spec in (
            {"expected_keys_sha256": "a" * 64},
            *(
                {"unique_by": "id", "expected_keys_sha256": v}
                for v in [True, "a" * 63, "A" * 64, "a" * 64 + "\n", "g" * 64]
            ),
        ):
            with self.assertRaises(ValueError):
                Inputs(table_summary=spec)

    def test_critical_recount(self):
        req = self.request(
            '\ufeffid,dept,keep,value\n0,"a\nb",1,-0.01\n\n1,x,0,discard\n2,"a\nb",1,+0.01000001\n3,z,1,999999999999999999.99999999\n',
            {
                "group_by": ["dept"],
                "equals": {"keep": "1"},
                "sum_column": "value",
                "expected_matches": 3,
                "unique_by": "id",
            },
        )
        req.policy.risk = "critical"
        plan = preview(req)
        self.assertEqual(
            plan["planning"]["graph"][-1]["capability"], "integer_table_recount", plan
        )
        out = execute(req)
        self.assertEqual(out["status"], "ok", out)
        self.assertEqual(out["execution"]["steps_used"], 2)
        self.assertEqual(out["result"]["groups"][0]["sum"], "0.00000001")
        self.assertTrue(out["result"]["verification"]["verified"])
        self.assertEqual(out["evidence"][-1]["depends_on"], ["e0"])
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(out["execution"]["generative_calls"], 0)
        wrong = out["result"]
        wrong.pop("verification")
        wrong["groups"][0]["sum"] = "-0.00000001"
        with patch("model_pool_mcp.table_summary.summarize", return_value=wrong):
            bad = execute(req)
        self.assertEqual(bad["status"], "abstain", bad)
        self.assertEqual(bad["error"]["code"], "verification_conflict")
        self.assertEqual(bad["failure_trace"]["phase"], "verification")
        self.assertEqual(
            bad["failure_trace"]["charged_steps"], ["stats", "verify:stats"]
        )
        self.assertNotIn("999999999", json.dumps(bad))
        self.assertEqual(bad["execution"]["models_loaded"], 0)
        req.policy.max_steps = 1
        self.assertEqual(preview(req)["error"]["code"], "verification_budget")
        self.assertEqual(execute(req)["status"], "abstain")
        basic = Request(
            capabilities=["stats"],
            inputs={"values": [1, 2.5]},
            policy={"risk": "critical"},
        )
        self.assertEqual(execute(basic)["status"], "abstain")

    def test_critical_integer_values(self):
        req = Request(
            capabilities=["stats"],
            inputs={"values": [1, 2]},
            policy={"risk": "critical", "max_steps": 2},
        )
        plan = preview(req)
        self.assertEqual(plan["planning"]["graph"][-1]["capability"], "integer_moments")
        for values in (
            [1, 2],
            [0],
            [-(10**9), 10**9],
            [10**9] * 1023 + [10**9 - 1],
            [-3, 0, 9, 10, 9],
            list(range(100)),
        ):
            req.inputs = Inputs(values=values)
            out = execute(req)
            self.assertEqual(out["status"], "ok", out.get("error"))
            self.assertEqual(
                out["result"]["verification"],
                {"method": "integer_moments", "verified": True},
            )
            first, proof = out["evidence"]
            self.assertEqual(proof["depends_on"], [first["id"]])
            self.assertIn(proof["id"], out["result_evidence"]["stats"])
            self.assertEqual(out["execution"]["steps_used"], 2)
            self.assertEqual(out["execution"]["models_loaded"], 0)
        req.policy.max_steps = 1
        with patch("model_pool_mcp.native.describe") as describe_mock:
            for f in (preview, execute):
                self.assertEqual(f(req)["error"]["code"], "verification_budget")
            describe_mock.assert_not_called()

    def test_reject_corrupt_statistics(self):
        req = Request(
            capabilities=["stats"],
            inputs={"values": [1, 1, 2]},
            policy={"risk": "critical"},
        )
        true = describe(req.inputs.values)
        for key, value in true.items():
            wrong = {**true, key: math.nextafter(value, math.inf)}
            with patch("model_pool_mcp.native.describe", return_value=wrong):
                out = execute(req)
            self.assertEqual(out["error"]["code"], "verification_conflict", key)
            self.assertFalse(out.get("result"))
        for change in (
            {"median": True},
            {"count": 3.0},
            {"extra": 0},
            {"sum": None},
            {"population_stddev": float("nan")},
        ):
            with self.assertRaises(PoolError):
                independently_verify("stats", {**true, **change}, req.inputs)

        def mutate(values):
            values[0] = 10
            return describe(values)

        with patch("model_pool_mcp.native.describe", side_effect=mutate):
            self.assertEqual(execute(req)["error"]["code"], "verification_conflict")
        self.assertEqual(req.inputs.values, [1, 1, 2])

    def test_integer_scope_and_mean_roundtrip(self):
        policy = {"risk": "critical"}
        for prompt, label in (
            ("Calcula a média", "Média"),
            ("Calculate the mean", "Mean"),
        ):
            out = ask(
                AskRequest(
                    instruction=prompt,
                    inputs={"values": [1, 1, 2]},
                    policy=policy,
                    presentation="diagnostic",
                )
            )
            self.assertTrue(out["answer"].startswith(f"{label} {4 / 3} "))
        for fields, prompt in (
            ({}, "Mean [1,2]"),
            ({"values": [1, 2]}, "Mean [3,4]"),
            ({"values": [1.25, 2]}, "Mean"),
            ({"matrix": [[1]], "values": [1]}, "Mean"),
        ):
            out = ask(
                AskRequest(
                    instruction=prompt,
                    inputs=fields,
                    policy=policy,
                    presentation="diagnostic",
                )
            )
            self.assertEqual(out["status"], "abstain", out)
            self.assertFalse(out["execution"]["steps"])

    def test_recount_rejects_malformed_certificates(self):
        req = self.request(
            "item,amount\nx,1\n", {"group_by": ["item"], "sum_column": "amount"}
        )
        req.policy.risk = "critical"
        valid = execute(req)["result"]
        group = valid["groups"][0]
        for change in (
            {"matched": True},
            {"scanned": 1.0},
            {"groups": None},
            {"groups": [{**group, "count": True}]},
            {"groups": [{**group, "key": [["x"]]}]},
        ):
            with (
                self.subTest(change=change),
                patch(
                    "model_pool_mcp.table_summary.summarize",
                    return_value={**valid, **change},
                ),
            ):
                out = execute(req)
                self.assertEqual(out["status"], "abstain")
                self.assertEqual(out["error"]["code"], "verification_conflict")
                self.assertNotIn("result", out)

    def test_recount_validates_input_even_if_first_reader_fails(self):
        from io import BytesIO

        from model_pool_mcp.contracts import PoolError
        from model_pool_mcp.table_summary import verify_summary

        spec = Inputs(table_summary={"sum_column": "a"}).table_summary
        result = {
            "scanned": 1,
            "matched": 1,
            "sum_column": "a",
            "group_by": [],
            "groups": [{"key": [], "count": 1, "sum": "1"}],
        }
        for raw in (b"a,a\n2,1\n", b"a\n1.\n", b"b\n1\n"):
            with self.subTest(raw=raw), self.assertRaises(PoolError) as error:
                verify_summary(BytesIO(raw), "csv", spec, result, lambda: None)
            self.assertEqual(error.exception.code, "verification_conflict")
