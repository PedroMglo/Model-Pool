import json
import os
import tempfile
import unittest
from unittest.mock import patch
from pathlib import Path
from pydantic import ValidationError
from model_pool_mcp.catalog import catalog, installed, candidate
from model_pool_mcp.contracts import Inputs, Request, PoolError
from model_pool_mcp.planner import plan
from model_pool_mcp.service import execute, resolve, execution_slot
from model_pool_mcp.code_analysis import inspect_python

class Core(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {"MODEL_POOL_HOME": self.tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_catalog(self):
        models = catalog()
        self.assertEqual(len(models), 12)
        self.assertEqual(len({m["id"] for m in models}), len(models))
        self.assertTrue(all(m["files"] for m in models if m["installable"]))

    def test_plan_multilingual(self):
        req = Request(prompt="verificar afirmação e reordenar", inputs=Inputs(
            claim="a", evidence="b", query="c", passages=["d"]), language="pt")
        self.assertEqual(plan(req), ["verify_claim", "rerank"])

    def test_prompt_without_intent(self):
        res = execute(Request(prompt="ajuda", inputs=Inputs()))
        self.assertEqual(res["error"]["code"], "ambiguous_request")

    def test_require_inputs(self):
        res = execute(Request(capabilities=["verify_claim"], inputs=Inputs(claim="a")))
        self.assertEqual(res["error"]["code"], "missing_inputs")

    def test_reject_consumer_model(self):
        with self.assertRaises(ValidationError):
            Request.model_validate({"inputs": {}, "model": "qwen"})

    def test_missing_model(self):
        res = execute(Request(capabilities=["classify"], inputs=Inputs(text="a", labels=["b"])))
        self.assertEqual(res["error"]["code"], "model_unavailable")

    def test_research_not_available(self):
        res = execute(Request(capabilities=["extract_entities"], inputs=Inputs(text="a", labels=["b"])))
        self.assertEqual(res["error"]["code"], "model_unavailable")

    def test_actual_subprocess(self):
        res = execute(Request(capabilities=["inspect_python"], inputs=Inputs(code="import os\ndef f():\n    pass")))
        self.assertEqual(res["status"], "ok", res)
        self.assertEqual(res["operations"][0]["result"]["symbols"][0]["name"], "f")

    def test_code_not_executed(self):
        marker = Path(self.tmp.name) / "unexpected"
        self.assertTrue(inspect_python(f"open({str(marker)!r},'w').close()")["syntax_valid"])
        self.assertFalse(marker.exists())
        self.assertFalse(inspect_python("def :")["syntax_valid"])

    def test_resource_rejection(self):
        m = candidate("nli-minilm")
        base = Path(self.tmp.name) / "models" / m["id"]
        for file in m["files"]:
            p = base / "snapshot" / file
            p.parent.mkdir(parents=True, exist_ok=True)
            p.touch()
        (base / "manifest.json").write_text(json.dumps({"source": m["source"],
            "revision": "a" * 40, "engine": m["engine"], "files": m["files"]}))
        self.assertTrue(installed(m))
        with patch.dict(os.environ, {"MODEL_POOL_MAX_ESTIMATED_MIB": "256"}):
            with self.assertRaises(PoolError) as error:
                resolve("verify_claim", "pt")
            self.assertEqual(error.exception.code, "resource_budget")
        with patch.dict(os.environ, {"MODEL_POOL_MAX_ESTIMATED_MIB": "2500"}), patch(
            "model_pool_mcp.resources.psutil.virtual_memory") as memory:
            memory.return_value.available = 10 * 1024**3
            model, lock = resolve("verify_claim", "pt")
            self.assertEqual(model["id"], "nli-minilm")
            self.assertEqual(lock["revision"], "a" * 40)

    def test_single_slot(self):
        with execution_slot(), self.assertRaises(PoolError) as error:
            with execution_slot():
                pass
        self.assertEqual(error.exception.code, "busy")

    def test_embedding_role_required(self):
        res = execute(Request(capabilities=["embed"], inputs=Inputs(texts=["a"])))
        self.assertEqual(res["error"]["code"], "missing_inputs")

if __name__ == "__main__":
    unittest.main()
