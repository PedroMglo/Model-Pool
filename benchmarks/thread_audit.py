"""Summarise the original failing package and both sides of the OpenMP experiment."""

import json
import re
from collections import Counter
from pathlib import Path
from statistics import median

from check import HERE, LOCK, digest, require

ROOT = HERE.parent / "artifacts/benchmarks"
DATA = ROOT / "v1/rows"


def report():
    failed = ROOT / "offline-full-_4_cicm6"
    log = failed / "live.log"
    text = log.read_text()
    require(
        "Ran 250 tests" in text
        and "FAILED (failures=1)" in text
        and re.search(r"'invoice' not found in '\){32,}'", text)
        and (failed / "baseline.json").read_bytes()
        == (failed / "rollback.json").read_bytes(),
        "Failed installation",
    )
    records = {}
    sources = set()
    for name in ("before", "default", "after", "post-default"):
        path = DATA / f"speech-{name}.json"
        d = json.loads(path.read_text())
        sources.add(d["input"])
        outcomes = d["outcomes"]
        require(
            d["protocol"] == LOCK
            and d["adapter"] == digest(HERE / "speech_probe.py")
            and d["isolation"]
            == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
            and Counter((r["mode"], r["max_threads"]) for r in outcomes)
            == Counter({(m, t): 5 for m in ("adaptive", "fixed") for t in (1, 16)}),
            "Control design",
        )
        groups = {}
        for m in ("adaptive", "fixed"):
            for t in (1, 16):
                subset = [
                    r for r in outcomes if (r["mode"], r["max_threads"]) == (m, t)
                ]
                groups[f"{m}-{t}"] = {
                    "n": len(subset),
                    "ok": sum(r["status"] == "ok" for r in subset),
                    "traced": sum(r["traced"] for r in subset),
                    "target": sum(r["contains_target"] for r in subset),
                    "empty_success": sum(
                        r["status"] == "ok" and not r["has_alphanumeric"]
                        for r in subset
                    ),
                    "signatures": dict(Counter(r["signature"] for r in subset)),
                    "p50_ms": median(r["elapsed_ms"] for r in subset),
                }
        records[name] = {
            "source": digest(path),
            "engine": d["engine"],
            "groups": groups,
        }
    require(len(sources) == 1, "Input drift")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "probe": digest(HERE / "speech_probe.py"),
        "input": sources.pop(),
        "scope": "Repeated synthetic prompt, not a population test. Before and after were launched with OMP_THREAD_LIMIT, OMP_NUM_THREADS and OPENBLAS_NUM_THREADS set to 1. Default and post-default had no such overrides. The worker always sets OMP_NUM_THREADS and OPENBLAS_NUM_THREADS from admission. The server defaults to two threads and the request caps are 1 and 16.",
        "first_installation": {
            "tests": 250,
            "failures": 1,
            "log": digest(log),
            "rollback": digest(failed / "rollback.json"),
            "candidate": json.loads((failed / "candidate.json").read_text())["wheel"],
        },
        "results": records,
    }


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, allow_nan=False))
