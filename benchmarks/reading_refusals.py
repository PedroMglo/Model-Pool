"""Retention audit of previously untraced SQuAD abstentions. No labels or tuning."""

import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path

import article_cap as cap
import bitext
import squad_context as s
from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

PLAN = HERE / "reading-refusals-plan.json"
ROOT = HERE.parent / "artifacts/benchmarks/v1/matrixproof/refusals"
SCOPES = ("context", "cap")


def population(scope):
    context = scope == "context"
    folder = s.ROOT if context else cap.ROOT
    pin = s.PLAN if context else cap.PLAN
    stamp = s.read(folder / "seal")
    report = s.read(
        HERE / "results" / ("squad-context.json" if context else "article-cap.json")
    )
    require(
        digest(folder / "seal") == report["seal" if context else "receipts"]
        and digest(pin) == stamp["plan"] == report["plan"]
        and s.read(pin)["policy"] == s.POLICY,
        "Old receipts",
    )
    source = list(s.sample().items()) if context else cap.selected()
    require(len(source) == len(stamp["files"]) == 48, "Articles")
    rows = []
    for i, (key, (query, lines)) in enumerate(source):
        path = folder / (f"{key}.json" if context else f"{i:02}.json")
        require(digest(path) == stamp["files"][key if context else path.name], "Record")
        prior = s.read(path)
        if not context:
            require(prior["input"] == seal([key, query, lines]), "Changed question")
        for arm, item in sorted(prior["arms"].items()):
            row = item if context else item["output"]
            if row["status"] == "ok":
                continue
            require(
                row["status"] == "abstain"
                and (
                    row.get("error") == "ambiguous_context"
                    if context
                    else row["reason"] == "outside_limit"
                ),
                "Unexpected failure",
            )
            rows.append((arm, query, lines, row["steps"]))
    require(len(rows) == (8 if context else 27), "All historical abstentions")
    return rows


def store(scope):
    return s.research() if scope == "context" else bitext.store(bitext.ENCODERS)


def receipt():
    verify()
    groups = {}
    for scope in SCOPES:
        with store(scope):
            names = s.PINS if scope == "context" else bitext.ENCODERS
            for name in names:
                actual = verify_artifacts(name)
                require(
                    actual["status"] == "ok" and actual["revision"] == s.PINS[name],
                    "Revision",
                )
            rows = population(scope)
            groups[scope] = {
                "engine": fingerprint(),
                "partition": seal(rows),
                "cases": len(rows),
            }
    return {
        "protocol": LOCK,
        "groups": groups,
        "network": network(),
        "policy": s.POLICY,
        "pins": s.PINS,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "squad_context.py",
                "article_cap.py",
                "check.py",
                "bitext.py",
                "mmlong_rank.py",
                "results/article-cap.json",
                "results/squad-context.json",
                "results/offline-matrixproof.json",
            )
        },
        "scope": "Diagnostic replication selected on historical outcome only. All 35 abstentions in six affected English analyze measurements. Repeat original request with fresh grant, check preview, failure_trace, counts, absence of results and private markers and post-revocation denial. 180s per case. Sequential. No labels, tuning, retries, new qualification or change to old results.",
        "criterion": "Retain abstention reason and charged steps. Require one rerank followed by embed attempts, no unexpected worker error and no evidence, result or operation content. Report load and peak availability separately.",
    }


def request(scope, arm, token, query):
    fields = {
        "query": query,
        "context_size": 3,
        "retrieval_mode": "cooperative",
        "retrieval_overflow": "reject" if arm == "reject" else "pool",
    }
    if scope == "cap":
        fields["retrieval_support_limit"] = 1
        if arm == "eight":
            fields["retrieval_candidate_limit"] = 8
    return {
        "language": "en",
        "capabilities": ["rerank"],
        "file_ref": token,
        "inputs": fields,
        "policy": {**s.POLICY, **s.ARMS.get(arm, {})},
    }


def inspect(out, scope, steps):
    reason = "ambiguous_context" if scope == "context" else "insufficient_evidence"
    failure = out.get("failure_trace", {})
    ex = out["execution"]
    errors = failure.get("worker_errors", [])
    charged = ["rerank"] + ["embed"] * (steps - 1)
    return {
        "refused": out["status"] == "abstain"
        and out.get("error", {}).get("code") == reason
        and (
            scope == "context"
            or out.get("errors", [{}])[0].get("support", {}).get("decision")
            == "outside_limit"
        ),
        "traced": failure.get("phase") == "execution"
        and failure.get("code") == reason
        and failure.get("charged_steps") == charged
        and ex["steps_used"] == steps
        and failure.get("worker_attempts") == steps - 1
        and failure.get("step_limit") == s.POLICY["max_steps"]
        and "worker_errors" in failure
        and all(x == {"capability": "embed", "code": "token_limit"} for x in errors)
        and len(errors) == len(ex.get("rejected_encoders", [])),
        "withheld": not any(
            out.get(k) for k in ("operations", "evidence", "result", "result_evidence")
        ),
        "loads_known": ex["models_loaded"] == steps - 1,
        "peak_known": 0
        < (ex.get("peak_tree_rss_kib") or 0)
        <= 1024 * s.POLICY["max_mib"],
        "token_limits": len(errors),
        "ungenerated": ex["generative_calls"] == 0,
    }


async def run():
    pin = receipt()
    require(s.read(PLAN) == pin, "Drift")
    ROOT.mkdir()
    for scope in SCOPES:
        rows = population(scope)
        with store(scope) as loc:
            home = loc.parent if scope == "context" else loc
            require(fingerprint() == pin["groups"][scope]["engine"], "Engine")
            async with server() as (client, _):
                info = await call(client, "capabilities", {})
                require("rerank" in info["contracts"], "Discovery")
                for i, (arm, query, lines, steps) in enumerate(rows):
                    start = time.monotonic()
                    path = home / "reading.txt"
                    path.write_text("\n".join(lines))
                    token = s.grant(path, ttl=180)["file_ref"]
                    req = {"request": request(scope, arm, token, query)}
                    try:
                        pre = await call(client, "preview", req)
                        require(
                            pre["status"] == "preview"
                            and pre["execution"]["steps_used"] == 0,
                            "Preview",
                        )
                        out = await call(client, "analyze", req)
                    finally:
                        s.revoke(token)
                    denied = await call(client, "preview", req)
                    require(
                        denied.get("error", {}).get("code") == "invalid_reference",
                        "Revocation",
                    )
                    for v in (pre, out, denied):
                        wire = json.dumps(v, ensure_ascii=False)
                        require(
                            token not in wire
                            and str(home) not in wire
                            and query not in wire
                            and not any(
                                line in wire for line in lines if len(line) > 32
                            ),
                            "Private marker",
                        )
                    row = inspect(out, scope, steps)
                    elapsed = time.monotonic() - start
                    require(elapsed < 180, "Timeout")
                    with (ROOT / f"{scope}-{i}.json").open("x") as f:
                        json.dump({"arm": arm, "seconds": elapsed, "checks": row}, f)
    require(pin == receipt(), "Post-run drift")


def report():
    pin = receipt()
    require(s.read(PLAN) == pin, "Drift")
    seals = {}
    groups = {}
    for scope in SCOPES:
        for i, (arm, _, _, _) in enumerate(population(scope)):
            p = ROOT / f"{scope}-{i}.json"
            row = s.read(p)
            require(row["arm"] == arm and 0 < row["seconds"] < 180, "Case drift")
            seals[p.name] = digest(p)
            group = groups.setdefault(arm, Counter())
            group.update(row["checks"])
            group["cases"] += 1
    require(len(seals) == 35, "Missing")
    return {
        "plan": digest(PLAN),
        "receipts": seals,
        "arms": groups,
        "promotion": False,
        "scope": pin["scope"],
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["--pin"]:
        with PLAN.open("x") as f:
            print(json.dumps(receipt(), indent=2, sort_keys=True), file=f)
    elif sys.argv[1:] == ["--run"]:
        asyncio.run(run())
    elif not sys.argv[1:]:
        print(json.dumps(report(), indent=2, sort_keys=True))
    else:
        raise SystemExit(2)
