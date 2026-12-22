"""An isolated calculation does not initialize MCP request schemas again."""

import json
import subprocess
import sys
import unittest
from importlib.util import find_spec

from model_pool_mcp.contracts import PoolError
from model_pool_mcp.errors import PoolError as WorkerError
from model_pool_mcp.statistics import forecast


class WorkerImports(unittest.TestCase):
    def test_isolated_forecast(self):
        for size in (72, 71):
            inputs = {
                "forecast_mode": "seasonal_pair",
                "values": list(range(size)),
                "period": 4,
                "horizon": 2,
            }
            job = {"capability": "forecast", "engine": "builtin", "inputs": inputs}
            process = subprocess.run(
                [
                    sys.executable,
                    "-c",
                    """
import sys
sys.modules["pydantic"] = None
from model_pool_mcp.worker import main
main()
assert "model_pool_mcp.contracts" not in sys.modules
""",
                ],
                input=json.dumps(job),
                text=True,
                capture_output=True,
                check=True,
                timeout=15,
            )
            result = json.loads(process.stdout)
            if size == 72:
                self.assertEqual(result["result"], forecast(inputs))
            else:
                self.assertEqual(result["error"]["code"], "invalid_input")
        self.assertIs(PoolError, WorkerError)

    def test_imports_keep_worker_error_type(self):
        names = [
            "alerts",
            "native",
            "seasonal",
            "pdf_page",
            "onnx_adapter",
            "temporal",
            "seasonal_pairs",
            "prequential",
        ]
        if find_spec("numpy"):
            names.append("media")
            if find_spec("PIL"):
                names.append("vision")
        subprocess.run(
            [
                sys.executable,
                "-c",
                """
import sys
from importlib import import_module

from model_pool_mcp.errors import PoolError
for name in sys.argv[1:]:
    module=import_module("model_pool_mcp."+name)
    if name!="temporal":
        assert module.PoolError is PoolError
    elif "media" in sys.argv:
        try:
            module.temporal_anomalies([])
        except PoolError as exc:
            assert exc.code=="invalid_input"
        else:
            raise AssertionError("Required an invalid input refusal")
    assert "model_pool_mcp.contracts" not in sys.modules, name
""",
                *names,
            ],
            check=True,
            timeout=30,
        )
