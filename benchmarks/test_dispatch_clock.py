"""Audit the post-refactor timing repeat and bilingual diagnostics."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from check import HERE, digest
from request_clock_repeat import BUILD, ORIGINAL, PLAN, PRIOR, REPORT, compare

from model_pool_mcp.contracts import AskRequest
from model_pool_mcp.daily import ask
from model_pool_mcp.graph import TEXT_CHARACTERS


class DispatchRepeat(unittest.TestCase):
    def test_exact_repeat(self):
        data = json.loads(REPORT.read_bytes())
        plan = json.loads(PLAN.read_bytes())
        previous = json.loads(PRIOR.read_bytes())
        install = json.loads(
            (HERE / "results/offline-dispatchclock.json").read_bytes()
        )["installation"]
        self.assertEqual(data["reference"], digest(ORIGINAL))
        self.assertEqual(data["adapter"], digest(HERE / "request_clock_repeat.py"))
        self.assertEqual(data["result"]["plan"], digest(PLAN))
        self.assertEqual(
            plan,
            {
                **previous,
                "wheels": {**previous["wheels"], BUILD: install["candidate"]["wheel"]},
            },
        )
        compare(data["result"], json.loads(ORIGINAL.read_bytes())["requestclock"])
        receipt = json.loads(
            (HERE / "results/verified-rebuild-dispatchclock.json").read_bytes()
        )
        self.assertEqual(receipt["guard"], digest(HERE / "verified_rebuild.py"))
        self.assertEqual(
            receipt["rebuild"]["wheels"], [install["candidate"]["wheel"]] * 2
        )

    def test_inspection_of_dispatcher_and_messages(self):
        home = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home)
        )
        for name in ("daily.py", "presentation.py"):
            path = HERE.parent / "src/model_pool_mcp" / name
            source = path.read_text()
            self.assertLessEqual(len(source), TEXT_CHARACTERS)
            for prompt in (
                'Lista os símbolos e procura "QUESTIONS" literalmente.',
                'List the symbols and find "QUESTIONS" literally.',
            ):
                req = AskRequest(
                    instruction=prompt,
                    presentation="diagnostic",
                )
                out = ask(req, path=path)
                self.assertEqual(out["status"], "ok", (name, prompt, out.get("issues")))
                self.assertEqual(out["execution"]["models_loaded"], 0)
                self.assertEqual(
                    out["result"]["literal"]["count"], source.count("QUESTIONS")
                )
                self.assertIn("code", out["result"])
