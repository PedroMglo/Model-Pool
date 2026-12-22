"""Critical UTF-8 count and literal proofs. Reject any unsupported result."""

import json
import os
import random
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from model_pool_mcp import daily, native
from model_pool_mcp.contracts import AskRequest, Inputs, Request
from model_pool_mcp.graph import verify_recount
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import execute, preview


class Recount(unittest.TestCase):
    def setUp(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.root = Path(home)
        self.enterContext(
            patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home)
        )
        self.worker = self.enterContext(patch("model_pool_mcp.service._run_step"))
        self.addCleanup(self.worker.assert_not_called)

    def request(
        self,
        goals=("count", "literal"),
        text="A A\r\n🌐 A",
        query="A",
        ref=None,
        **policy,
    ):
        data = {"text_recount": True}
        if text is not None:
            data["text"] = text
        if "literal" in goals:
            data["query"] = query
        return Request(
            capabilities=list(goals),
            inputs=data,
            file_ref=ref,
            policy={"risk": "critical", **policy},
        )

    def test_discovery_and_order(self):
        for goals in (("count", "literal"), ("literal", "count")):
            req = self.request(goals, max_steps=4)
            plan = preview(req)
            self.assertEqual(plan["status"], "preview")
            self.assertFalse(plan["execution"]["steps"])
            self.assertEqual(
                [x["id"] for x in plan["planning"]["graph"]],
                [k for g in goals for k in (g, "verify:" + g)],
            )
            out = execute(req)
            self.assertEqual(out["status"], "ok")
            self.assertEqual(out["result"]["literal"]["count"], 3)
            self.assertEqual(out["result"]["count"]["words"], 4)
            ex = out["execution"]
            self.assertEqual(
                (ex["steps_used"], ex["models_loaded"], ex["generative_calls"]),
                (4, 0, 0),
            )
            self.assertEqual([x["goal"] for x in ex["critical_checks"]], list(goals))
            self.assertEqual(
                {x["method"] for x in ex["critical_checks"]},
                {"character_scan", "substring_recount"},
            )
            for i, g in enumerate(goals):
                self.assertEqual(
                    out["result_evidence"][g], [f"e{2 * i}", f"e{2 * i + 1}"]
                )
                self.assertEqual(
                    out["evidence"][2 * i + 1]["depends_on"], [f"e{2 * i}"]
                )
                self.assertTrue(out["result"][g]["verification"]["verified"])

    def test_bilingual_critical_and_conflict(self):
        for lang, prompt in (
            ("pt", 'Conta as palavras e procura o texto literal "A"'),
            ("en", 'Count words and find the literal "A"'),
        ):
            for style in ("normal", "diagnostic", "structured"):
                with (
                    self.subTest(lang=lang, style=style),
                    patch.dict(os.environ, MODEL_POOL_MIN_RISK="critical"),
                ):
                    req = AskRequest(
                        instruction=prompt,
                        inputs=self.request().inputs,
                        presentation=style,
                    )
                    out = daily.ask(req)
                    self.assertEqual(out["status"], "ok")
                    self.assertEqual(len(out["execution"]["critical_checks"]), 2)
                    req.instruction = prompt.replace('"A"', '"B"')
                    self.assertEqual(daily.ask(req)["error"]["code"], "conflict")

    def test_admission(self):
        for extra in (
            {"literal_with": ["B"], "query": "A"},
            {"values": [2, 1]},
            {"code": "pass"},
        ):
            self.assertRaises(ValueError, Inputs, text_recount=True, **extra)
        self.assertRaises(ValueError, Inputs, text_recount=1)
        for req in (
            self.request(risk="standard"),
            self.request(("invoice",)),
            self.request(query="A\n"),
            self.request(query=" "),
            self.request(max_steps=3),
            self.request(exclude=["literal"]),
        ):
            for fn in (preview, execute):
                out = fn(req)
                self.assertIn(out["status"], ("abstain", "error", "clarify"))
                self.assertFalse(out.get("result"))
                self.assertEqual(out["execution"]["steps_used"], 0)
        for goal in ("count", "literal"):
            req = self.request((goal,))
            req.inputs.text_recount = False
            self.assertEqual(
                execute(req)["error"]["code"], "independent_verification_unavailable"
            )

    def test_native_unicode_reference(self):
        rng = random.Random(274)
        breaks = "\r\n\v\f\x1c\x1d\x1e\x85\u2028\u2029"
        for text in [
            "A\r\n",
            breaks + "abc\r\n\r",
            "x" * 350 + ".*" + "y" * 230,
            *(
                "".join(
                    rng.choices(
                        "ABC.*[] \t\u00a0\u0301🌐" + breaks, k=rng.randrange(1, 1111)
                    )
                )
                for _ in range(75)
            ),
        ]:
            payload = {
                "words": len(text.split()),
                "lines": len(text.splitlines()),
                "characters": len(text),
            }
            self.assertEqual(
                verify_recount("count", text, None, payload, lambda: None),
                "character_scan",
            )
            for query in ("AA", "🌐", ".*", "[", "not present"):
                out = native.literal([(None, text)], query)
                self.assertEqual(
                    verify_recount("literal", text, query, out, lambda: None),
                    "substring_recount",
                )

    def test_literal_boundary(self):
        for n in (0, 1, 500, 501):
            out = execute(self.request(("literal",), "AA" * n + "Z", "AA", max_steps=2))
            if n > 500:
                self.assertEqual(out["status"], "abstain")
                self.assertFalse(out.get("result"))
            else:
                self.assertEqual(out["status"], "ok")
                self.assertEqual(out["result"]["count"], n)
                self.assertEqual(len(out["result"]["matches"]), n)

    def test_forgery_discards_whole_request(self):
        original = daily.Run.solve
        for goal, key, value in [
            ("count", "words", True),
            ("count", "characters", 13),
            ("count", "lines", True),
            ("literal", "count", True),
            ("literal", "truncated", 0),
            ("literal", "excerpt", "altered"),
            ("literal", "column", 2),
            ("literal", "line", True),
            ("literal", "page", 0),
        ]:

            def forged(run, task, goal=goal, key=key, value=value):
                r = original(run, task)
                if goal == task:
                    target = r if key in r else r["matches"][0]
                    target[key] = value
                return r

            with (
                self.subTest(goal=goal, key=key),
                patch.object(daily.Run, "solve", forged),
            ):
                req = self.request(text="private-A", include_intermediate=True)
                req.allow_partial = True
                out = execute(req)
                self.assertEqual(out["status"], "abstain")
                self.assertEqual(out["error"]["code"], "verification_conflict")
                self.assertFalse(out.get("result"))
                self.assertNotIn("private-A", json.dumps(out))

    def test_file_bom_and_ceiling(self):
        path = self.root / "private.txt"
        for length in (400000, 400001):
            path.write_bytes(b"\xef\xbb\xbf" + b"x" * (length - 6) + b"\r\nA")
            token = grant(path)["file_ref"]
            try:
                out = execute(self.request(text=None, ref=token))
                if length == 400000:
                    self.assertEqual(out["status"], "ok")
                    self.assertEqual(out["result"]["count"]["characters"], length - 3)
                    self.assertEqual(out["result"]["literal"]["matches"][0]["line"], 2)
                else:
                    self.assertFalse(out.get("result"))
                    self.assertEqual(out["error"]["code"], "input_limit")
            finally:
                revoke(token)

    def test_no_inferred_text(self):
        for suffix in ("pdf", "wav", "png", "mp4", "docx"):
            path = self.root / ("private." + suffix)
            path.write_bytes(b"A")
            ref = grant(path)["file_ref"]
            try:
                for fn in (execute, preview):
                    reply = fn(self.request(text=None, ref=ref))
                    self.assertFalse(reply.get("result"))
                    self.assertEqual(reply["execution"]["steps_used"], 0)
            finally:
                revoke(ref)

    def test_revoke_during_proof(self):
        path = self.root / "private.txt"
        path.write_text("A confidential")
        token = grant(path)["file_ref"]

        def revoke_once(*args):
            result = verify_recount(*args)
            revoke(token)
            return result

        with patch.object(daily, "verify_recount", revoke_once):
            out = execute(
                self.request(
                    ("literal",), text=None, ref=token, include_intermediate=True
                )
            )
        self.assertEqual(out["error"]["code"], "invalid_reference")
        self.assertFalse(out.get("result"))
        self.assertNotIn("confidential", json.dumps(out))
