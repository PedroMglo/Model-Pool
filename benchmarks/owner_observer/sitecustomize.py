"""Test-only hold after actual inference, limited to a private worker process."""

import os
import subprocess
import sys
import time
from pathlib import Path


def instrument(path):
    from model_pool_mcp.onnx_adapter import Engine

    original = Engine.run

    def hold(self, capability, data, language):
        result = original(self, capability, data, language)
        if capability == "embed" and not path.exists():
            if len(result["vectors"][0]) != 384:
                raise RuntimeError("Embedding")
            with subprocess.Popen(
                [sys.executable, "-c", "import time; time.sleep(5)"]
            ) as child:
                with path.open("x") as handle:
                    print(os.getpid(), child.pid, file=handle)
                time.sleep(5)
        return result

    Engine.run = hold


if os.environ.get("MODEL_POOL_TEST_HOLD") and sys.orig_argv[1:3] == [
    "-m",
    "model_pool_mcp.worker",
]:
    instrument(Path(os.environ["MODEL_POOL_TEST_HOLD"]))
