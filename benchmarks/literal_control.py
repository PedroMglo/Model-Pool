"""Post-trial control. Intersect two exact MCP lookups with no models available."""

import asyncio
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import median
from unittest.mock import patch

import literal_trial as trial
from check import HERE, LOCK, digest, require, verify
from delivery import tree
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect

import model_pool_mcp
from model_pool_mcp.qualification import seal

POLICY = {**trial.POLICY, "max_steps": 1, "max_seconds": 30}
PROMPTS = {"pt": "Procura o texto literal", "en": "Find the literal text"}
CONTROL = trial.WORK / "control"
STUDY = HERE / "results/literal-proof.json"


def observe(out, req):
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and ex["steps"] == ["literal"]
        and ex["steps_used"] == 1
        and not ex["models_loaded"]
        and not ex["generative_calls"]
        and not ex["peak_tree_rss_kib"]
        and [row["capability"] for row in out["evidence"]] == ["text", "literal"]
        and out["evidence"][1]["depends_on"] == ["e0"]
        and out["result_evidence"] == {"literal": ["e0", "e1"]},
        "Native trace",
    )
    result = out["result"]
    matches = result["matches"]
    require(
        result["case_sensitive"]
        and not result["truncated"]
        and result["count"] == len(matches),
        "Incomplete lookup",
    )
    text = req["inputs"]["text"]
    term = req["inputs"]["query"]
    lines = text.splitlines()
    seen = set()
    for hit in matches:
        i, j = hit["line"] - 1, hit["column"] - 1
        require(
            0 <= i < len(lines)
            and j >= 0
            and lines[i].startswith(term, j)
            and (i, j) not in seen,
            "Incorrect position",
        )
        seen.add((i, j))
    require(len(seen) == sum(line.count(term) for line in lines), "Lost occurrences")
    return {i for i, _ in seen}


async def lookup(client, case):
    started = time.monotonic()
    text = "\n".join(case["passages"])
    require(text.splitlines() == case["passages"], "Ambiguous line mapping")
    common = set(range(len(case["passages"])))
    extra = 0.0
    for term in case["refs"]:
        req = {
            "language": case["language"],
            "capabilities": ["literal"],
            "inputs": {"text": text, "query": term},
            "policy": POLICY,
        }
        pre = await client.tool("preview", request=req)
        require(
            pre["status"] == "preview"
            and not pre["execution"]["steps_used"]
            and not pre["execution"]["models_loaded"],
            "Preview",
        )
        reply = await client.tool("analyze", request=req)
        common.intersection_update(observe(reply, req))
        if case["parity"]:
            check = time.monotonic()
            ask = await client.tool(
                "ask",
                instruction=PROMPTS[case["language"]],
                inputs=req["inputs"],
                policy=POLICY,
                presentation="diagnostic",
            )
            cli = await asyncio.to_thread(trial.routes.transport.cli, req)
            require(
                observe(cli, req) == observe(ask, req)
                and cli["result"] == ask["result"] == reply["result"],
                "Interface drift",
            )
            extra += time.monotonic() - check
    choice = next(iter(common)) if len(common) == 1 else None
    ms = (time.monotonic() - started - extra) * 1000
    require(0 < ms <= 60000, "Joint budget")
    return {"index": choice, "ms": ms}


def report(cases, rows, events):
    checks = 2 * sum(c["parity"] for c in cases)
    require(
        events == {"server": 1, "cli": checks, "started": 1 + checks}
        and set(rows) == {c["id"] for c in cases},
        "Unexpected process or missing case",
    )
    totals = {}
    for c in cases:
        row = rows[c["id"]]
        index = row["index"]
        require(index is None or type(index) is int and 0 <= index < 8, "Position")
        require(0 < row["ms"] <= 60000, "Duration")
        verdict = (
            "withheld"
            if index is None
            else "correct"
            if index == c["gold"]
            else "wrong"
        )
        totals.setdefault(c["language"], {}).setdefault(c["track"], Counter())[
            verdict
        ] += 1
    ms = [r["ms"] for r in rows.values()]
    return {
        "protocol": LOCK,
        "study": digest(STUDY),
        "adapter": digest(Path(__file__)),
        "results": totals,
        "decisions": seal(rows),
        "events": events,
        "analyze": len(rows) * 2,
        "parity_per_interface": checks,
        "median_ms": median(ms),
        "total_ms": sum(ms),
        "max_ms": max(ms),
        "scope": "Post hoc. Two case-sensitive substring lookups per case, one source line per candidate. Accept a unique common line. Includes two previews and local validation. Only suitable for keys with known spelling and boundaries.",
    }


async def main():
    verify()
    network()
    pin = json.loads(trial.PLAN.read_bytes())
    package = Path(model_pool_mcp.__file__).parent
    files, cases = trial.population()
    require(
        pin["population"] == seal(cases)
        and pin["sources"] == files
        and pin["protocol"] == LOCK
        and package.is_relative_to(Path(sys.prefix))
        and pin["package"] == seal(tree(package))
        and all(digest(HERE / k) == v for k, v in pin["code"].items())
        and json.loads(STUDY.read_bytes())["plan"] == digest(trial.PLAN),
        "Study drift",
    )
    path = CONTROL / "events"
    if sys.argv[1] == "run":
        CONTROL.mkdir()
        home = CONTROL / "empty"
        home.mkdir()
        settings = {
            "PYTHONPATH": str(HERE / "observation")
            + os.pathsep
            + os.environ["PYTHONPATH"],
            "MODEL_POOL_TEST_EVENTS": str(path),
            "MODEL_POOL_HOME": str(home),
        }
        with patch.dict(os.environ, settings):
            async with connect(settings, [str(home), str(trial.ROOT)]) as client:
                rows = {case["id"]: await lookup(client, case) for case in cases}
        save(CONTROL / "decisions.json", rows)
    else:
        require(sys.argv[1] == "replay", "Unknown action")
    rows = json.loads((CONTROL / "decisions.json").read_bytes())
    print(
        json.dumps(
            report(cases, rows, Counter(path.read_text().splitlines())),
            sort_keys=True,
            indent=2,
            allow_nan=False,
        )
    )


if __name__ == "__main__":
    asyncio.run(main())
