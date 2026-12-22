"""Inject memory readings around real isolated workers. Diagnostic only."""

import json
import os
from contextlib import nullcontext
from unittest.mock import patch

import bitext
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network

from model_pool_mcp import resources, service
from model_pool_mcp.contracts import AskRequest, Request
from model_pool_mcp.daily import dispatch
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts

LIMIT = 3500
A, B = bitext.ENCODERS


def exercise(mode):
    # The request is more permissive than the environment, except at admission.
    policy = {
        "max_steps": 3,
        "max_mib": 256 if mode == "admission" else 4000,
        "max_threads": 1,
    }
    inputs = {
        "query": "ferry" if mode == "admission" else "noite",
        "passages": ["Ferry schedule", "Morning", "Night"],
        "retrieval_mode": "cooperative",
    }
    if mode == "ask":
        request = AskRequest(
            instruction="Sort the excerpts by relevance",
            presentation="diagnostic",
            inputs=inputs,
            policy=policy,
        )
    else:
        request = Request(
            capabilities=["rerank"],
            inputs=inputs,
            policy=policy,
            allow_partial=mode == "partial",
        )
    real = service.supervise
    calls = []

    def inject(proc, data, timeout, budget, reserve, **options):
        require(budget == LIMIT, "Unexpected worker ceiling")
        calls.append(json.loads(data)["capability"])
        target = len(calls) == (2 if mode == "second" else 1)
        with (
            patch.object(resources, "tree_kib", return_value=LIMIT * 1024 + 1)
            if target and mode == "tree"
            else nullcontext()
        ):
            stdout, stderr, tree = real(proc, data, timeout, budget, reserve, **options)
        payload = json.loads(stdout)
        require(
            "result" in payload and 0 < payload["peak_worker_rss_kib"] <= LIMIT * 1024,
            "Unexpected worker result",
        )
        if target and mode not in ("tree", "recovery"):
            payload["peak_worker_rss_kib"] = LIMIT * 1024 + int(mode != "boundary")
        return json.dumps(payload), stderr, tree

    with patch.object(service, "supervise", side_effect=inject):
        out = dispatch(request)
    usage = out["execution"]
    return {
        "status": out["status"],
        "code": out.get("error", {}).get("code"),
        "calls": calls,
        "steps": usage["steps_used"],
        "loads": usage["models_loaded"],
        "evidence": bool(out.get("evidence")),
        "participants": out.get("result", {}).get("participants", []),
        "memory": usage.get("memory_failure"),
    }


def audit():
    offline = network()
    verify()
    pins = {k: bitext.PINS[k] for k in (A, B)}

    def verify_weights():
        for name, pin in pins.items():
            record = verify_artifacts(name)
            require(record["status"] == "ok" and record["revision"] == pin, "Weights")

    with (
        bitext.store([A, B]),
        patch.dict(os.environ, MODEL_POOL_MAX_ESTIMATED_MIB=str(LIMIT)),
    ):
        verify_weights()
        engine = fingerprint()
        rows = {
            k: exercise(k)
            for k in (
                "admission",
                "boundary",
                "first",
                "partial",
                "ask",
                "second",
                "tree",
                "recovery",
            )
        }
        verify_weights()
    return {
        "protocol": LOCK,
        "isolation": offline,
        "engine": engine,
        "models": pins,
        "script": digest(HERE / "budget_failure.py"),
        "scope": "Offline fault injection, real workers with synthetic memory readings. No actual exhaustion or quality claims.",
        "limit_mib": LIMIT,
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2))
