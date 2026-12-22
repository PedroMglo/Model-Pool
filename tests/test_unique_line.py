"""Literal co-occurrence, disclosure, source limits and independent recounts."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp import native
from model_pool_mcp.contracts import AskRequest, Inputs, Request
from model_pool_mcp.daily import ask
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import execute, preview


class UniqueLine(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(home)
        self.enterContext(
            patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home)
        )
        self.worker = self.enterContext(patch("model_pool_mcp.service._run_step"))
        self.addCleanup(self.worker.assert_not_called)

    def request(self, text="file A 3.2", **policy):
        return Request(
            capabilities=["literal"],
            inputs={"text": text, "query": "A", "literal_with": ["3.2"]},
            policy=policy,
        )

    def test_contract(self):
        for extra in (
            [],
            ["A"],
            [" x"],
            ["x\nz"],
            ["x", "x"],
            ["x" * 161],
            [1],
            list("12345678"),
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                Inputs(query="A", literal_with=extra)
        for kwargs in (
            {},
            {"query": "a" * 161},
            {"query": "A", "code": "X"},
            {"query": "A", "passages": ["x"]},
        ):
            with self.assertRaises(ValueError):
                Inputs(literal_with=["X"], **kwargs)

    def test_one_step_and_offsets(self):
        req = self.request("prefix A 3.22\n🌐 3.2 A A secret", max_steps=1)
        plan = preview(req)
        self.assertEqual(
            plan["planning"]["literal_lookup"],
            {"method": "unique_line", "references": 2},
        )
        self.assertNotIn("secret", json.dumps(plan))
        out = execute(req)
        self.assertEqual(out["status"], "ok")
        self.assertEqual(out["execution"]["steps_used"], 1)
        self.assertEqual(out["execution"]["models_loaded"], 0)
        self.assertEqual(out["execution"]["generative_calls"], 0)
        (hit,) = out["result"]["matches"]
        self.assertEqual((hit["line"], hit["column"]), (2, 7))
        self.assertEqual(hit["spans"], [{"start": 6, "end": 7}, {"start": 2, "end": 5}])
        self.assertEqual(out["evidence"][0]["location"], hit)
        self.assertNotIn("secret", json.dumps(out))

    def test_no_silent_fallback(self):
        req = self.request()
        req.capabilities = ["count"]
        self.assertEqual(execute(req)["error"]["code"], "unsupported_combination")
        req.capabilities = ["literal", "count"]
        self.assertEqual(preview(req)["error"]["code"], "unsupported_combination")
        conflict = ask(AskRequest(instruction='Find "B"', inputs=req.inputs))
        self.assertEqual(conflict["error"]["code"], "conflict")
        self.assertEqual(
            execute(self.request(exclude=["literal"]))["error"]["code"], "excluded"
        )

    def test_abstain_has_no_payload(self):
        for text, reason in (
            ("secret A\n3.2", "no_matching_line"),
            ("secret a 3.2", "no_matching_line"),
            ("secret A 3.2.1", "no_matching_line"),
            ("secret A\u0301 3.2", "no_matching_line"),
            ("secret A 3.2\nA 3.2", "ambiguous_line"),
        ):
            req = self.request(text, risk="critical", include_intermediate=True)
            out = execute(req)
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(out["failure_trace"]["code"], reason)
            self.assertEqual(out["failure_trace"]["charged_steps"], ["literal"])
            self.assertEqual(out["failure_trace"]["worker_attempts"], 0)
            for key in ("result", "operations", "evidence", "result_evidence"):
                self.assertFalse(out.get(key))
            self.assertNotIn("secret", json.dumps(out))
            self.assertNotIn("critical_checks", out["execution"])

    def test_critical_binding(self):
        req = self.request(risk="critical", max_steps=1)
        self.assertEqual(preview(req)["error"]["code"], "verification_budget")
        self.assertEqual(execute(req)["status"], "abstain")
        req.policy.max_steps = 2
        self.assertEqual(
            preview(req)["planning"]["graph"][-1]["capability"], "unique_line_recount"
        )
        out = execute(req)
        self.assertEqual(out["result_evidence"]["literal"], ["e0", "e1"])
        self.assertTrue(out["result"]["verification"]["verified"])
        self.assertEqual(out["execution"]["steps_used"], 2)
        self.assertEqual(out["evidence"][1]["depends_on"], ["e0"])
        (check,) = out["execution"]["critical_checks"]
        self.assertEqual(
            (check["method"], check["proposal_id"], check["verification_id"]),
            ("unique_line_recount", "e0", "e1"),
        )
        req.inputs.literal_with = None
        self.assertEqual(
            execute(req)["error"]["code"], "independent_verification_unavailable"
        )

    def test_independent_recount_rejects_bad_proposal(self):
        for text, mutation in (
            ("A 3.2\nA 3.2", None),
            ("AA 3.2", None),
            ("A 3.2", {"line": True}),
            ("A 3.2", {"column": 2}),
            ("A 3.2", {"spans": [{"start": 0, "end": 1}]}),
        ):
            forged = native.unique_line("A 3.2", ["A", "3.2"], lambda: None)
            if mutation:
                forged["matches"][0].update(mutation)
            with patch.object(native, "unique_line", return_value=forged):
                out = execute(self.request(text, risk="critical"))
            self.assertEqual(out["status"], "abstain")
            self.assertEqual(out["error"]["code"], "verification_conflict")
            self.assertEqual(
                out["failure_trace"]["charged_steps"], ["literal", "verify:literal"]
            )
            self.assertFalse(out.get("result"))

    def test_bilingual_normal_and_line_breaks(self):
        for prompt, word in (
            ("Procura o texto literal", "Linha"),
            ("Find the literal text", "Line"),
        ):
            prefix = "".join(
                "x" + sep for sep in "\n\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"
            )
            req = self.request(prefix + "a\r\nA 3.2", risk="critical")
            out = ask(
                AskRequest(
                    instruction=prompt,
                    inputs=req.inputs,
                    policy=req.policy,
                    presentation="normal",
                )
            )
            self.assertEqual(out["status"], "ok")
            self.assertIn(word + " 12", out["answer"])
            self.assertEqual(len(out["execution"]["critical_checks"]), 1)

    def test_entire_grant_and_byte_ceiling(self):
        path = self.root / "table.txt"
        for end, error in (
            (b"Z 3.2", None),
            (b"A 3.2", "ambiguous_line"),
            (b"A 3.22", "input_limit"),
        ):
            path.write_bytes(b"\xef\xbb\xbfA 3.2\r\n" + b"x" * 399984 + b"\n" + end)
            token = grant(path)["file_ref"]
            try:
                req = Request(
                    capabilities=["literal"],
                    inputs={"query": "A", "literal_with": ["3.2"]},
                    file_ref=token,
                    policy={"risk": "critical", "max_steps": 2},
                )
                out = execute(req)
                if error:
                    self.assertEqual(out["error"]["code"], error)
                    self.assertFalse(out.get("result"))
                else:
                    self.assertEqual(out["result"]["matches"][0]["line"], 1)
            finally:
                revoke(token)

    def test_legacy_substring_contract(self):
        req = Request(inputs={"text": "AA AX", "query": "A"}, capabilities=["literal"])
        out = execute(req)
        self.assertEqual([m["column"] for m in out["result"]["matches"]], [1, 2, 4])
        self.assertNotIn("literal_lookup", out["planning"])
