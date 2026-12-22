"""Audit bilingual review budgets with actual encoders, no quality scoring."""

import asyncio
import json
import sys
from collections import Counter
from pathlib import Path

from bitext import ENCODERS, PINS, store
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from math_titles import observe
from wheel_inventory import command

from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.references import grant, revoke

CASES = (
    ("pt", 20, False, "step_budget"),
    ("en", 21, False, "reviewed"),
    ("pt", 21, True, "model_excluded"),
    ("en", 20, False, "step_budget"),
    ("pt", 21, False, "reviewed"),
    ("en", 21, True, "model_excluded"),
)
PROMPTS = {"pt": "Alinha as passagens.", "en": "Align the passages."}
POLICY = {"max_seconds": 90, "max_threads": 2, "max_mib": 3500}


async def audit(client, refs, private, events, lang, steps, exclude, reason):
    policy = dict(
        POLICY, max_steps=steps, exclude_models=ENCODERS[1:] if exclude else []
    )
    args = {
        "file_refs": refs,
        "inputs": {"alignment_mode": "cascade"},
        "policy": policy,
    }
    query = dict(args, instruction=PROMPTS[lang], presentation="diagnostic")
    cli = command(dict(args, capabilities=["align"], preview=True), private)
    pre = await client.tool("ask", preview=True, **query)
    require(pre["status"] == cli["status"] == "preview", "Plan")
    cost = pre["plan"]["cost_review"]
    require(cost == cli["planning"]["cost_review"], "CLI and MCP preview drift")
    team = cost["with_review"]
    require(
        cost["alignment"]["loads_per_encoder"] == [2, 1]
        and cost["required_steps"] == 11
        and team["additional_steps"] == 10
        and team["steps"] == 21
        and team["fits_steps"] == (steps == 21)
        and team["blockers"] == ([] if reason == "reviewed" else [reason])
        and team["profiled_ms"] is None
        and team["missing_profile"]
        and reason not in cost["blockers"],
        "Budget scenario",
    )
    before = events.read_text().splitlines().count("worker")
    out = await client.tool("ask", **query)
    actual = events.read_text().splitlines().count("worker") - before
    require(all(x not in json.dumps([pre, out]) for x in private), "Disclosure")
    expected = 6 if reason == "reviewed" else 3
    ex = out["execution"]
    require(out["status"] == "ok" and out["result"]["alignments"], "Empty result")
    require(
        ex["models_loaded"] == actual == expected
        and ex["steps_used"] == (21 if expected == 6 else 11)
        and ex["generative_calls"] == 0
        and out["result"]["review"]["reason"] == reason,
        "Execution drift",
    )
    return {
        "language": lang,
        "max_steps": steps,
        "excluded": exclude,
        "review_steps_total": team["steps"],
        "fits_steps": team["fits_steps"],
        "blockers": team["blockers"],
        "decision": reason,
        "steps_used": ex["steps_used"],
        "worker_starts": actual,
    }


async def run(events):
    verify()
    isolation = network()
    require(
        not events.exists() and events.is_relative_to(HERE.parent / "artifacts"),
        "Fresh events",
    )
    with store(ENCODERS) as home:
        for name in ENCODERS:
            item = verify_artifacts(name)
            require(
                item["status"] == "ok" and item["revision"] == PINS[name], "Weights"
            )
        refs = []
        try:
            for i, n in enumerate((129, 3)):
                path = home / f"{i}.txt"
                path.write_text(
                    "A red fox hid under the old wooden bridge.\n"
                    + "The last train arrived late.\n" * (n - 1)
                )
                refs.append(grant(path, ttl=600)["file_ref"])
            private = [str(HERE.parent), str(home), *refs]
            rows = []
            with observe(events):
                async with connect({}, private) as client:
                    for case in CASES:
                        rows.append(await audit(client, refs, private, events, *case))
        finally:
            for ref in refs:
                revoke(ref)
    counts = Counter(events.read_text().splitlines())
    require(
        counts["worker"] == sum(r["worker_starts"] for r in rows)
        and counts["cli"] == len(rows)
        and counts["server"] == 1
        and not counts.keys() - {"worker", "server", "started", "cli", "other"}
        and network() == isolation,
        "Unexpected events",
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "isolation": isolation,
        "revisions": {k: PINS[k] for k in ENCODERS},
        "policy": POLICY,
        "scope": "Synthetic 129 vs 3 passages. CLI analyze and PT/EN MCP ask preview, MCP ask execution. Admission and accounting only. No timing profile or quality promotion.",
        "events": counts,
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run(Path(sys.argv[1]).resolve())), indent=2))
