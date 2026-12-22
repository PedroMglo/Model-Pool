"""Run the pinned stdio checks and report a bounded diagnostic on failure."""

import argparse
import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import check

CODES = {
    "busy",
    "invalid_storage",
    "invalid_config",
    "step_budget",
    "timeout",
    "model_excluded",
    "cancelled",
    "invalid_reference",
}
PHASES = {"admission", "execution", "planning", "validation"}


def classify(response):
    trace = response.get("failure_trace") or {}
    code = (response.get("error") or {}).get("code")
    phase = trace.get("phase")
    return {
        "code": code if isinstance(code, str) and code in CODES else "unclassified",
        "phase": phase if isinstance(phase, str) and phase in PHASES else "unknown",
        "trace_matches": bool(code) and trace.get("code") == code,
    }


async def run():
    # Keep the frozen checks in charge of every assertion. Observe the
    # actual response before the transport wraps the exception.
    diagnosis = {"stage": "protocol"}
    call = check.call

    async def observe(session, tool, args):
        diagnosis.clear()
        diagnosis["stage"] = (
            tool if tool in {"preview", "analyze", "capabilities"} else "protocol"
        )
        response = await call(session, tool, args)
        if tool == "analyze":
            diagnosis.update(classify(response))
        return response

    try:
        with patch.object(check, "call", observe):
            return await check.preflight(check.verify())
    except (ExceptionGroup, ValueError, RuntimeError, OSError, ImportError):
        print(json.dumps({"preflight": "failed", **diagnosis}), file=sys.stderr)
        return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--shared",
        action="store_true",
        help="Use the explicitly configured project store and launcher settings",
    )
    args = parser.parse_args()
    if args.shared:
        home = os.getenv("MODEL_POOL_HOME")
        if not home or not Path(home).is_dir():
            parser.error("--shared requires an existing MODEL_POOL_HOME")
        result = asyncio.run(run())
    else:
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            result = asyncio.run(run())
    if result is None:
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
