"""Small fixed diagnostic for order sensitivity. Never counted as external evidence."""

import asyncio
import json
from pathlib import Path

from check import call, digest, require, server

from model_pool_mcp.policy import fingerprint


def examples():
    # New periods, with zero and nonzero offsets. Swap complete rows, preserving
    # every marginal and joint point count exactly while changing transitions.
    for period in (5, 7, 9, 11, 13, 16):
        clean = [[float(i % period), float((i + 3) % period)] for i in range(256)]
        changed = clean.copy()
        changed[75], changed[172] = changed[172], changed[75]
        require(changed != clean and sorted(clean) == sorted(changed), "Invalid swap")
        yield period, clean, changed


async def run():
    report = {
        "engine": fingerprint(),
        "evaluator": digest(Path(__file__)),
        "results": [],
    }
    async with server() as (session, version):
        report["protocol"] = version
        info = await call(session, "capabilities", {})
        require(
            "temporal" in info["contracts"]["detect_anomalies"]["anomaly_mode"],
            "Mode missing",
        )
        for period, clean, changed in examples():
            for mode in ("retrospective", "temporal"):
                row = {"period": period, "mode": mode}
                for key, matrix in (("clean", clean), ("swapped", changed)):
                    args = {
                        "request": {
                            "capabilities": ["detect_anomalies"],
                            "inputs": {"matrix": matrix, "anomaly_mode": mode},
                            "policy": {
                                "max_steps": 1,
                                "max_mib": 1024,
                                "max_seconds": 60,
                                "max_threads": 1,
                            },
                        }
                    }
                    plan = await call(session, "preview", args)
                    require(
                        plan["status"] == "preview"
                        and plan["execution"]["steps"] == [],
                        "Preview",
                    )
                    out = await call(session, "analyze", args)
                    require(
                        out["status"] == "ok"
                        and out["execution"]["generative_calls"] == 0
                        and out["operations"][0]["evidence_id"],
                        "Execution",
                    )
                    alerts = set(out["result"]["anomalies"])
                    expected = set() if key == "clean" else {75, 172}
                    row[key] = {
                        "tp": len(alerts & expected),
                        "fp": len(alerts - expected),
                        "fn": len(expected - alerts),
                        "elapsed_ms": out["execution"]["elapsed_ms"],
                    }
                report["results"].append(row)
    require(fingerprint() == report["engine"], "Different engine")
    return report


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
