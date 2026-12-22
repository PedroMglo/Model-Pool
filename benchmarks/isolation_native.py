"""Repeat the inference soak with only native admission changed."""

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

from check import digest, require
from isolation_inference import run

from model_pool_mcp.policy import admission_limits, fingerprint

if __name__ == "__main__":
    require(sys.argv[1:] in (["0"], ["1"]), "Mode")
    with patch.dict(os.environ, MODEL_POOL_NATIVE_SLOT="0"):
        control = fingerprint()
    with patch.dict(os.environ, MODEL_POOL_NATIVE_SLOT=sys.argv[1]):
        enabled = admission_limits()["native_slot"]
        require(enabled is bool(int(sys.argv[1])), "Policy")
        report = asyncio.run(run())
        report.update(
            native_slot=enabled, controller=digest(Path(__file__)), control=control
        )
        print(json.dumps(report, indent=2, allow_nan=False))
