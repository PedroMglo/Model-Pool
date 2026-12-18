import importlib.util
import tempfile
import os
import unittest
from unittest.mock import patch
from model_pool_mcp.contracts import Request
from model_pool_mcp.service import execute
from model_pool_mcp.planner import plan, eligible_intents

class ExtendedTests(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)
        env = patch.dict(os.environ, {"MODEL_POOL_HOME":self.home.name})
        env.start()
        self.addCleanup(env.stop)
    def run_cap(self, cap, inputs):
        return execute(Request.model_validate({"capabilities":[cap],"inputs":inputs}))
    def test_numeric_contracts(self):
        self.assertEqual(self.run_cap("solve_linear",{})["error"]["code"],"missing_inputs")
        self.assertEqual(plan(Request(capabilities=["optimize_selection"],inputs={"weights":[1],"values":[1],"capacity":0})),["optimize_selection"])
    @unittest.skipUnless(importlib.util.find_spec("sympy"),"math extra")
    def test_real_math(self):
        result=self.run_cap("solve_linear",{"matrix":[[2,1],[1,-1]],"values":[7,2]})
        self.assertEqual(result["status"],"ok",result)
        self.assertEqual(result["operations"][0]["result"]["solution"],"{(3, 1)}")
    @unittest.skipUnless(importlib.util.find_spec("sklearn"),"math extra")
    def test_real_forecast(self):
        result=self.run_cap("forecast",{"values":[1,2,3,4,5],"horizon":2})
        self.assertEqual(result["status"],"ok",result)
        self.assertAlmostEqual(result["operations"][0]["result"]["forecast"][0],6)
    @unittest.skipUnless(importlib.util.find_spec("sklearn"),"math extra")
    def test_real_anomalies(self):
        result=self.run_cap("detect_anomalies",{"matrix":[[10],[11],[9],[10],[11],[10],[12],[9],[10],[100]]})
        self.assertEqual(result["status"],"ok",result)
        self.assertIn(9,result["operations"][0]["result"]["anomalies"])
    def test_intent_candidates_use_inputs(self):
        req=Request(prompt="encontra a informação",inputs={"file_b64":"abc","file_type":"pdf"})
        self.assertEqual(set(eligible_intents(req).values()),{"analyze_document"})
    def test_no_model_override(self):
        req=Request(capabilities=["extract_entities"],inputs={"text":"x","labels":["company"]})
        self.assertEqual(execute(req)["error"]["code"],"model_unavailable")

    def test_unavailable_external_store_fails(self):
        with patch.dict(os.environ, {"MODEL_POOL_HOME":os.path.join(self.home.name,"missing")}):
            self.assertEqual(self.run_cap("inspect_python",{"code":"pass"})["error"]["code"],"invalid_storage")
