"""Audit one private prefix over MCP without sending labels or document texts."""

import asyncio
import json
import os
import sys
import time
from pathlib import Path

import bitext
from check import HERE, LOCK, call, digest, require, verify
from delivery import tree
from disconnected_trial import network
from entity_validation import cli
from minds_replay import POLICY, PROMPTS
from squad_context import read

import model_pool_mcp
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/rankbound"
MODEL = "e5-small"
FILES = (
    "bound_check.py",
    "check.py",
    "delivery.py",
    "disconnected_trial.py",
    "entity_validation.py",
    "minds_replay.py",
    "hint_trial.py",
    "hint_vectors.py",
    "horizon_trial.py",
    "title_vectors.py",
    "title_rank.py",
    "squad_context.py",
    "bitext.py",
    "faquad_score.py",
    "../examples/unanimous_review.py",
    "../examples/example_vote.py",
    "../examples/semantic_index.py",
    "../examples/field_search.py",
    "../examples/passage_index.py",
)


def pin(names, live):
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "vote-review", "Consumer")
    install = HERE / "results/offline-rankbound.json"
    package = Path(model_pool_mcp.__file__).parent
    require(package.is_relative_to(Path(sys.prefix)), "Installation")
    with bitext.store([MODEL] if live else []):
        if live:
            a = verify_artifacts(MODEL)
            require(
                a["status"] == "ok" and a["revision"] == bitext.PINS[MODEL], "Model"
            )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "engine": engine,
        "package": seal(tree(package)),
        "network": network(),
        "installation": digest(install),
        "wheel": read(install)["installation"]["candidate"]["wheel"],
        "model": bitext.PINS[MODEL] if live else None,
        "policy": POLICY,
        "prompts": PROMPTS,
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "helpers": {k: digest(HERE / k) for k in (*FILES, *names)},
    }


def reference(groups, size):
    # Enumerate every existing group and one fresh group. Any kth new item
    # ranks behind every known rival strictly above k.
    candidates = []
    for group in {*groups, None}:
        for missing in range(min(8, size - len(groups)) + 1):
            if all(g == group for g in groups[: max(0, missing - 1)]):
                candidates.append(missing + groups.count(group))
    return min(8, max(candidates))


def audit(voter, response, key, expected):
    skip = voter.should_stop(response, key)
    ex = response["execution"]
    (e,) = response["evidence"]
    (op,) = response["operations"]
    p = e["provenance"]
    require(
        response["result"]["prefix_upper_bound"] == expected
        and ex["steps_used"] == 1
        and ex["steps"] == ["rerank"]
        and ex["models_loaded"]
        == ex["generative_calls"]
        == ex["peak_tree_rss_kib"]
        == 0
        and op["capability"] == e["capability"] == "rerank"
        and e["id"] == op["evidence_id"]
        and not e["depends_on"]
        and response["result_evidence"] == {"rerank": [e["id"]]}
        and p == op["provenance"]
        and p["source"] == "consumer"
        and p["method"] == "unanimity_bound"
        and p["engine"] == "rank_fusion"
        and p["scope"] == key
        and p["skip_second"] is skip
        and "unanimity_groups" not in json.dumps(response),
        "Bound or trace",
    )
    return skip


async def check(session, voter, lex, key, edge=False):
    begin = time.monotonic()
    inputs = voter.check_inputs(lex, key)
    expected = reference(inputs["rank_fusion"]["unanimity_groups"], len(voter.keys))
    req = {
        "language": "en",
        "policy": POLICY,
        "capabilities": ["rerank"],
        "inputs": inputs,
    }
    preview = await call(session, "preview", {"request": req})
    require(
        preview["status"] == "preview"
        and preview["planning"]["steps"] == ["rerank"]
        and preview["planning"]["rank_fusion"]["method"] == "unanimity_bound"
        and preview["execution"]["steps_used"]
        == preview["execution"]["models_loaded"]
        == 0
        and key not in json.dumps(preview),
        "Preview",
    )
    out = await call(session, "analyze", {"request": req})
    skip = audit(voter, out, key, expected)
    elapsed = time.monotonic() - begin
    if edge:
        for prompt in [*PROMPTS, None]:
            other = (
                await call(
                    session,
                    "ask",
                    {
                        "instruction": prompt,
                        "inputs": inputs,
                        "policy": POLICY,
                        "presentation": "diagnostic",
                    },
                )
                if prompt
                else await asyncio.to_thread(cli, req)
            )
            require(
                audit(voter, other, key, expected) == skip
                and other["result"] == out["result"]
                and (
                    prompt is None or (other["answer"] and key not in other["answer"])
                ),
                "Parity",
            )
    require(time.monotonic() - begin < 60, "Timeout")
    return skip, {
        "bound": expected,
        "trace": seal([req, out["result"]]),
        "seconds": elapsed,
    }
