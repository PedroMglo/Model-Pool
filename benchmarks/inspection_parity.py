"""CLI and MCP parity on bounded, synthetic Python diagnostics."""

import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

from check import LOCK, digest, require
from disconnected_trial import network
from isolation_probe import connect
from python_review import QUESTIONS, RUFF, WHEEL


async def run():
    initial = network()
    require(
        not (Path(sys.executable).parent / "ruff").exists(),
        "Expected controllable PATH",
    )
    cases = []
    private = [str(Path.home()), str(Path.cwd())]
    for installed in (False, True):
        env = {"PATH": str(RUFF.parent) if installed else "/nonexistent"}
        async with connect(env, private) as client:
            for lang in ("pt", "en"):
                for name, code, policy in (
                    ("clean", "answer = 42", {}),
                    ("findings", "import os\nprint(unknown_name)", {}),
                    ("many", "print(unknown_name)\n" * 201, {}),
                    ("budget", "pass", {"max_steps": 1}),
                    ("excluded", "pass", {"exclude": ["inspect_code"]}),
                ):
                    prompt = QUESTIONS["diagnostics"][lang]
                    inputs = {"code": code, "code_language": "python"}
                    cli = await asyncio.to_thread(
                        subprocess.run,
                        [
                            sys.executable,
                            "-m",
                            "model_pool_mcp.cli",
                            "ask",
                            prompt,
                            "--inputs",
                            "--diagnostic",
                            "--policy",
                            json.dumps(policy),
                        ],
                        input=json.dumps(inputs),
                        env={**os.environ, **env},
                        capture_output=True,
                        timeout=30,
                        check=False,
                        text=True,
                    )
                    require(
                        all(s not in cli.stdout + cli.stderr for s in private),
                        "CLI disclosure",
                    )
                    output = json.loads(cli.stdout)
                    server = await client.tool(
                        "ask",
                        instruction=prompt,
                        inputs=inputs,
                        presentation="diagnostic",
                        policy=policy,
                    )
                    expected = {"budget": "step_budget", "excluded": "excluded"}.get(
                        name
                    )
                    if not expected and not installed:
                        expected = "dependency_missing"
                    for key in (
                        "status",
                        "answer",
                        "result",
                        "error",
                        "issues",
                        "result_evidence",
                    ):
                        require(
                            output.get(key) == server.get(key), f"Interface drift {key}"
                        )
                    for row in (output, server):
                        if expected:
                            require(
                                row["status"] not in ("ok", "partial")
                                and not row.get("result")
                                and row["error"]["code"] == expected,
                                "Refusal",
                            )
                        else:
                            result = row["result"]
                            status = "partial" if name == "many" else "ok"
                            require(
                                row["status"] == status
                                and result["ruff_status"]
                                == ("truncated" if name == "many" else "complete"),
                                "Incomplete report",
                            )
                            issues = result["ruff_diagnostics"]
                            require(
                                len(issues)
                                == {"clean": 0, "findings": 3, "many": 200}[name]
                                and all(d["filename"] == "input.py" for d in issues),
                                "Diagnostics",
                            )
                            if name == "findings":
                                require(
                                    {i["code"] for i in issues}
                                    == {"I001", "F401", "F821"},
                                    "Unexpected rules",
                                )
                        ex = row["execution"]
                        require(
                            ex["steps_used"] == (0 if policy else 2)
                            and ex["models_loaded"] == ex["generative_calls"] == 0,
                            "Accounting",
                        )
                    require(
                        cli.returncode == (0 if output["status"] == "ok" else 2),
                        "CLI status",
                    )
                    cases.append(
                        {
                            "language": lang,
                            "ruff": installed,
                            "case": name,
                            "status": output["status"],
                            "error": expected,
                        }
                    )
    require(initial == network(), "Network drift")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "wheel": digest(WHEEL),
        "binary": digest(RUFF),
        "network": initial,
        "cases": cases,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
