"""Synthetic paired comparisons using an operator-selected, idle local Ollama."""

import json
import os
import threading
import time
from pathlib import Path

from model_pool_mcp.auxiliary import api, generate, select, synthesis_prompt
from model_pool_mcp.contracts import PoolError, Request
from model_pool_mcp.resources import gpu, tree_kib
from model_pool_mcp.service import execute, execution_slot

CASES = [
    ("solve_linear", dict(matrix=[[2, 1], [1, -1]], values=[7, 2]), "What is x in 2*x+y=7, x-y=2?", "3"),
    (
        "optimize_selection",
        dict(weights=[2, 3, 4], values=[3, 5, 7], capacity=5),
        "Maximum total value choosing each item once with weights [2,3,4], values [3,5,7] and capacity 5?",
        "8",
    ),
    (
        "inspect_python",
        dict(code="import os\nfrom pathlib import Path\nprint(os.name)"),
        "Count imported modules in Python code: import os; from pathlib import Path; print(os.name)",
        "2",
    ),
]


def measure(name, prompt, pid, count):
    stop = threading.Event()
    usage = []

    def monitor():
        while not stop.is_set():
            usage.append((tree_kib(pid), gpu()))
            stop.wait(0.15)

    thread = threading.Thread(target=monitor)
    thread.start()
    start = time.monotonic()
    try:
        answer, metrics = generate(name, prompt, numeric=True, count=count)
        text = answer["answer"].strip().rstrip(".")
    except (ValueError, KeyError, TypeError, OSError) as exc:
        text = ""
        metrics = {"failure": type(exc).__name__}
    finally:
        stop.set()
        thread.join()
    return text, dict(
        ms=round(1000 * (time.monotonic() - start)),
        peak_server_tree_kib=max(x for x, _ in usage),
        peak_device_used_mib=max((g["total_mib"] - g["free_mib"] for _, g in usage if g), default=None),
        **metrics,
    )


def main():
    pid = int(os.environ["MODEL_POOL_BENCH_OLLAMA_PID"])
    assert Path(f"/proc/{pid}/comm").read_text().strip() == "ollama"
    tags = api("tags")["models"]
    assert not api("ps")["models"]
    for cap, data, question, truth in CASES:
        req = Request(capabilities=[cap], inputs=data)
        while True:
            out = execute(req)
            if out.get("error", {}).get("code") != "busy":
                break
            time.sleep(0.2)
        op = out["operations"][0]
        result = op.pop("result")
        if cap == "solve_linear":
            value = result["solution"].strip("{(").split(",")[0]
        elif cap == "inspect_python":
            value = str(len(result["imports"]))
        else:
            value = str(int(result["total_value"]))
        print(json.dumps(dict(case=cap, mode="specialist", correct=value == truth, **op)), flush=True)
        for tag in tags:
            if tag["name"] not in ("qwen3:0.6b", "smollm2:360m", "qwen2.5-coder:0.5b"):
                continue
            for mode in ("alone", "paired"):
                evidence = [] if mode == "alone" else [dict(id=0, capability=cap, result=result)]
                prompt = (
                    synthesis_prompt(question + " Return just one integer in answer.", evidence, "English")
                    if evidence
                    else question + " Return just one integer in answer and an empty evidence array."
                )
                while True:
                    try:
                        with execution_slot():
                            if not select([tag], True, "en", 6000, 2048) or api("ps")["models"]:
                                raise RuntimeError("Runtime busy or budget insufficient")
                            answer, metrics = measure(tag["name"], prompt, pid, len(evidence))
                            for _ in range(50):
                                if not api("ps")["models"]:
                                    break
                                time.sleep(0.1)
                            print(
                                json.dumps(
                                    dict(
                                        case=cap,
                                        mode=mode,
                                        model=tag["name"],
                                        revision=tag["digest"],
                                        correct=answer == truth,
                                        **metrics,
                                    )
                                ),
                                flush=True,
                            )
                        break
                    except PoolError as exc:
                        if exc.code != "busy":
                            raise
                        time.sleep(0.1)


if __name__ == "__main__":
    main()
