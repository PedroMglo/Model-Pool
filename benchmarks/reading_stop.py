"""Predeclared lexical early exit on previously unselected SQuAD questions."""

import asyncio
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import squad_context as s
import squad_context_score as old
from check import HERE, call, digest, require

from model_pool_mcp.qualification import seal
from model_pool_mcp.retrieval import stop_policy

PLAN = HERE / "reading-stop-plan.json"
ROOT = s.BASE / "stop"
JOBS = 4
ARMS = ["lexical", "pool", "stop"]
LIMIT = 660


def population(labels=False):
    first = s.sample()
    excluded = {q.strip().casefold() for q, _ in first.values()}
    data = s.read(s.BASE / "dev.json")
    rows = {}
    all_queries = {}
    for article in data["data"]:
        paragraphs = article["paragraphs"]
        candidates = [
            (seal(q["id"]), i, q)
            for i, para in enumerate(paragraphs, 1)
            for q in para["qas"]
        ]
        group = min(k for k, _, _ in candidates)
        _, lines = first[group]
        require(group not in rows, "Group")
        choices = {}
        for key, line, question in sorted(candidates):
            q = question["question"]
            if q.strip().casefold() in excluded:
                continue
            require(key not in all_queries and 0 < len(q.strip()) <= 1000, "Query")
            if labels:
                spans = [
                    (a["answer_start"], a["answer_start"] + len(a["text"]))
                    for a in question["answers"]
                ]
                require(
                    spans
                    and all(
                        0 <= lo < hi <= len(lines[line - 1])
                        and paragraphs[line - 1]["context"][lo:hi] == a["text"]
                        for (lo, hi), a in zip(spans, question["answers"], strict=True)
                    ),
                    "Answers",
                )
                choices[key] = (line, spans)
            else:
                choices[key] = q
            all_queries[key] = group
        require(choices, "Unused questions")
        rows[group] = (lines, choices)
    require(set(rows) == set(first), "Population")
    return dict(sorted(rows.items()))


def selected(rows):
    for group, (lines, queries) in rows.items():
        key = min(queries, key=lambda k: seal(["stop", k]))
        yield group, key, queries[key], lines


def freeze():
    pin = s.freeze()
    require(old.score() == s.read(HERE / "results/squad-context.json"), "Development")
    rows = population()
    return {
        **{
            k: pin[k]
            for k in (
                "protocol",
                "source",
                "sha256",
                "license",
                "pins",
                "policy",
                "hardware",
                "isolation",
                "engine",
                "helpers",
            )
        },
        "adapter": digest(Path(__file__)),
        "base": digest(HERE / "squad_context.py"),
        "development": digest(HERE / "results/squad-context.json"),
        "policy_stop": stop_policy(),
        "articles": len(rows),
        "unused": sum(len(q) for _, q in rows.values()),
        "inventory": seal(rows),
        "sample": seal(list(selected(rows))),
        "arms": ARMS,
        "jobs": JOBS,
        "case_seconds": LIMIT,
        "scope": "SQuAD 1.1 development articles reused. Remove every query matching any previous selected question after strip and casefold. One new question per article by lowest hash of [stop, hashed ID]. No claim of independent domains or model training isolation.",
        "design": "Same article, English question and policy for all three real MCP arms. Cooperative + pool, with embeddings disabled, default escalation, or optional lexical margin stop. Preview each. Rotate order by article. Every twelfth case checks ask PT/EN and CLI parity for stop. Four separate stores, one stdio connection each. No retries. Seal before scoring.",
        "metrics": "Primary count with a complete answer span inside three neighbouring passages. Compare stop to default escalation and lexical. Report first passage, loads, steps, timing, article bootstrap and terminal errors. Require no lost spans or additional failures, parity, fewer loads and lower total latency. Require >=98% precision among automatic lexical stops, with coverage. Secondary screen all unused questions via deterministic function alone for false stops. No promotion.",
    }


async def request(client, token, lines, query, i, arm):
    inputs = {
        "query": query,
        "context_size": 3,
        "retrieval_mode": "cooperative",
        "retrieval_overflow": "pool",
    }
    if arm == "stop":
        inputs["retrieval_stop"] = "lexical_margin"
    args = {
        "file_ref": token,
        "inputs": inputs,
        "policy": {**s.POLICY, **({"exclude": ["embed"]} if arm == "lexical" else {})},
    }
    req = {**args, "language": "en", "capabilities": ["rerank"]}
    pre = await call(client, "preview", {"request": req})
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps"]
        and pre["planning"].get("retrieval_stop")
        == (stop_policy() if arm == "stop" else None),
        "Plan",
    )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    elapsed = time.monotonic() - start
    require(token not in json.dumps([pre, out]), "Reference disclosure")
    row = {**s.extract(out, lines), "seconds": elapsed}
    if arm == "lexical":
        require(row["loads"] == 0, "Lexical")
    if arm == "stop":
        review = (out.get("result") or {}).get("lexical_review")
        row["review"] = review
        if review and review["stop"]:
            require(
                row["loads"] == 0
                and row["steps"] == 1
                and row["rank"][0][0] == review["winner"]
                and set(row["skipped"].values()) == {"lexical_margin"},
                "Stop",
            )
        if i % 12 == 0:
            checks = [
                await call(
                    client,
                    "ask",
                    {**args, "instruction": q, "presentation": "diagnostic"},
                )
                for q in s.PROMPTS
            ]
            checks.append(await asyncio.to_thread(s.cli, req))
            row["parity"] = []
            for other in checks:
                record = s.extract(other, lines)
                row["parity"].append(
                    all(
                        record.get(k) == row.get(k)
                        for k in (
                            "status",
                            "error",
                            "rank",
                            "context",
                            "models",
                            "loads",
                            "steps",
                        )
                    )
                    and (other.get("result") or {}).get("lexical_review") == review
                )
    return row


async def run(part):
    pin = s.read(PLAN)
    rows = population()
    with s.research() as directory:
        require(
            s.fingerprint() == pin["engine"] and s.network() == pin["isolation"],
            "Environment",
        )
        async with s.server() as (client, protocol):
            info = await call(client, "capabilities", {})
            require("retrieval_stop" in info["contracts"]["rerank"], "Discovery")
            for i, (_, key, q, lines) in enumerate(selected(rows)):
                if i % JOBS != part:
                    continue
                path = directory.parent / "reading.txt"
                path.write_text("\n".join(lines))
                start = time.monotonic()
                token = s.grant(path, ttl=LIMIT)["file_ref"]
                try:
                    n = i % len(ARMS)
                    results = {
                        a: await request(client, token, lines, q, i, a)
                        for a in ARMS[n:] + ARMS[:n]
                    }
                finally:
                    s.revoke(token)
                elapsed = time.monotonic() - start
                require(elapsed < LIMIT, "Deadline")
                with (ROOT / f"{key}.json").open("x") as f:
                    json.dump(
                        {"arms": results, "seconds": elapsed, "protocol": protocol},
                        f,
                        allow_nan=False,
                    )
                print("case", i, round(elapsed, 2), file=sys.stderr, flush=True)
        require(s.fingerprint() == pin["engine"], "Drift")


def batch(part):
    asyncio.run(run(part))


def receipt():
    return {
        "plan": digest(PLAN),
        "files": {
            key: digest(ROOT / f"{key}.json") for _, key, _, _ in selected(population())
        },
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        pin = freeze()
        with PLAN.open("x") as f:
            json.dump(pin, f, sort_keys=True, indent=2)
            f.write("\n")
    elif sys.argv[1:] == ["run"]:
        require(freeze() == s.read(PLAN), "Plan mismatch")
        ROOT.mkdir()
        with ProcessPoolExecutor(JOBS) as pool:
            list(pool.map(batch, range(JOBS)))
        require(freeze() == s.read(PLAN), "Engine changed")
        with (ROOT / "seal").open("x") as f:
            json.dump(receipt(), f)
    else:
        raise ValueError("Action")
