"""Transfer of context selection to English article reading. Keep all source text private."""

import asyncio
import json
import os
import re
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from mmlong_rank import research
from olm_review import cli
from retrieval_diagnostic import PINS

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

BASE = HERE.parent / "artifacts/benchmarks/v1/squad"
ROOT = BASE / "predictions"
PLAN = HERE / "squad-context-plan.json"
SHA = "95aa6a52d5d6a735563366753ca50492a658031da74f301ac5238b03966972c9"
SOURCE = "https://raw.githubusercontent.com/rajpurkar/SQuAD-explorer/240e165ab706d95bd4323653bb92421f446208cf/dataset/dev-v1.1.json"
POLICY = {"max_seconds": 90, "max_threads": 2, "max_mib": 3500, "max_steps": 3}
ARMS = {
    "lexical": {"exclude": ["embed"]},
    "cross": {},
    "e5": {"exclude_models": ["paraphrase-minilm"]},
    "mini": {"exclude_models": ["e5-small"]},
    "reject": {},
    "pool": {},
}
PROMPTS = ["Ordena as passagens por relevância", "Rank passages by relevance"]
JOBS = 3
LIMIT = 1100


def read(path):
    return json.loads(path.read_text())


def sample(labels=False):
    require(digest(BASE / "dev.json") == SHA, "Source")
    source = read(BASE / "dev.json")
    rows = {}
    total = 0
    for article in source["data"]:
        paragraphs = article["paragraphs"]
        lines = [
            re.sub(r"[\n\r\v\f\x1c-\x1e\x85\u2028\u2029]", " ", p["context"])
            for p in paragraphs
        ]
        require(
            all(p.strip() for p in lines) and len("\n".join(lines)) <= 100000,
            "Text limits",
        )
        qs = [
            (seal(q["id"]), i, q) for i, p in enumerate(paragraphs, 1) for q in p["qas"]
        ]
        total += len(qs)
        key, line, q = min(qs)
        require(key not in rows, "Duplicate")
        if labels:
            answers = q["answers"]
            spans = [
                (a["answer_start"], a["answer_start"] + len(a["text"])) for a in answers
            ]
            require(
                spans
                and all(
                    0 <= lo < hi <= len(lines[line - 1])
                    and paragraphs[line - 1]["context"][lo:hi] == a["text"]
                    for (lo, hi), a in zip(spans, answers, strict=True)
                ),
                "Answer offsets",
            )
            rows[key] = (line, spans)
        else:
            rows[key] = (q["question"], lines)
    require(
        source["version"] == "1.1" and total == 10570 and len(rows) == 48, "Population"
    )
    return dict(sorted(rows.items()))


def freeze():
    verify()
    sample_rows = sample()
    require(digest(BASE / "reference.json") == SHA, "Published bytes")
    with research():
        for name, revision in PINS.items():
            status = verify_artifacts(name)
            require(
                status["status"] == "ok" and status["revision"] == revision, "Weights"
            )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "source": SOURCE,
        "sha256": SHA,
        "size": (BASE / "dev.json").stat().st_size,
        "reference": "https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v1.1.json",
        "license": "SQuAD 1.1 by Rajpurkar et al., CC BY-SA 4.0. Local analysis only. Line breaks replaced by single spaces without changing offsets.",
        "hardware": seal(
            [
                next(
                    line
                    for line in Path("/proc/cpuinfo").read_text().splitlines()
                    if line.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "isolation": network(),
        "engine": engine,
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "squad_context_score.py",
                "check.py",
                "retrieval_diagnostic.py",
                "mmlong_rank.py",
                "olm_review.py",
                "paired.py",
                "disconnected_trial.py",
            )
        },
        "partition": seal(sample_rows),
        "articles": len(sample_rows),
        "questions": 10570,
        "pins": PINS,
        "policy": POLICY,
        "arms": ARMS,
        "case_seconds": LIMIT,
        "prompts": PROMPTS,
        "jobs": JOBS,
        "scope": "Supplement. Official dev set. One question per article, least SHA-256 of JSON-encoded ID. All 48 articles. Article retrieval supplied, no target passage, labels, or title. One paragraph per line, untouched punctuation. Actual MCP preview/analyze for all arms, cyclic order. Context of three fragments around one hit. PT and EN ask and CLI for pool on every eighth article. Three isolated stores. No retries. Unknown model exposure.",
        "methods": "lexical = cooperative without encoders. cross = E5 shortlist and mMARCO. e5 or mini = BM25 plus that encoder with pooling. reject = default cooperative overflow handling. pool = same with candidate pooling. Top three ranked fragments from the same calls serve as the dispersed reading control. No paid second call. No tuning.",
        "metrics": "Primary: fraction of 48 cases with at least one annotated answer span fully covered by the union of selected source fragments. Compare pool to cross and pool vs its own dispersed hits, paired bootstrap by article. Also lexical, encoder ablations, status, top hit, paragraph, non-anchor gains, missing costs, parity and reading volume. No answer generation, verification or promotion.",
    }


def coords(hit, lines):
    i = hit["line"]
    lo = hit["column"] - 1
    text = hit["text"]
    hi = lo + len(text)
    require(
        1 <= i <= len(lines)
        and 0 <= lo < hi <= len(lines[i - 1])
        and lines[i - 1][lo:hi] == text,
        "Source mismatch",
    )
    return [hit["index"], i, lo, hi]


def extract(out, lines):
    ex = out["execution"]
    require(
        not ex["generative_calls"] and ex["steps_used"] <= POLICY["max_steps"], "Budget"
    )
    row = {
        "status": out["status"],
        "steps": ex["steps_used"],
        "loads": ex["models_loaded"],
        "peak": ex.get("peak_tree_rss_kib"),
    }
    if out["status"] != "ok":
        require(not out.get("result"), "Failure content")
        return {**row, "error": out.get("error", {}).get("code", out["status"])}
    result = out["result"]
    context = result["context"]
    hits = [h for h in result["ranking"] if h.get("ranks", True)]
    evidence = out["evidence"]
    last = evidence[-1]
    ctx = [coords(h, lines) for h in context["passages"]]
    rank = [coords(h, lines) for h in hits[:3]]
    idx = [x[0] for x in ctx]
    lead = rank[0][0]
    start = max(0, min(lead - 1, result["candidates"] - 3))
    require(
        context["limit"] == 3
        and context["anchors"] == [lead]
        and idx == list(range(start, min(start + 3, result["candidates"])))
        and rank[0] in ctx
        and last["capability"] == "retrieval_context"
        and last["location"] == {"anchors": [lead], "indices": idx}
        and last["id"] in out["result_evidence"]["rerank"]
        and evidence[-2]["id"] in last["depends_on"]
        and evidence[0]["capability"] == "text"
        and evidence[0]["id"] in last["depends_on"],
        "Lineage",
    )
    models = {}
    splits = 0
    for e in evidence:
        prov = e["provenance"]
        if "model" in prov:
            name = prov["model"]
            require(PINS[name] == prov["revision"], "Provider")
            models[name] = prov["revision"]
            counts = e["location"].get("fragment_counts", [])
            if counts:
                require(
                    len(counts) == result["candidates"]
                    and sum(c > 1 for c in counts) == prov["split_passages"],
                    "Fragments",
                )
                splits += prov["split_passages"]
    require(row["loads"] is None or row["loads"] == len(models), "Load accounting")
    return {
        **row,
        "models": list(models),
        "split_passages": splits,
        "skipped": result.get("skipped", {}),
        "rank": rank,
        "context": ctx,
        "candidates": result["candidates"],
    }


async def request(client, token, lines, query, i, arm):
    mode = "rerank" if arm == "cross" else "cooperative"
    inputs = {
        "query": query,
        "context_size": 3,
        "retrieval_mode": mode,
        "retrieval_overflow": "pool" if arm in ("pool", "mini", "e5") else "reject",
    }
    args = {"file_ref": token, "inputs": inputs, "policy": {**POLICY, **ARMS[arm]}}
    req = {**args, "language": "en", "capabilities": ["rerank"]}
    preview = await call(client, "preview", {"request": req})
    require(
        preview["status"] == "preview"
        and not preview["execution"]["steps"]
        and preview["planning"]["context"]
        == {"limit": 3, "anchors": 1, "order": "source"},
        "Preview",
    )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    elapsed = time.monotonic() - start
    row = {**extract(out, lines), "seconds": elapsed}
    if arm == "lexical":
        require(row["loads"] == 0, "Lexical loaded a model")
    if arm == "pool" and i % 8 == 0:
        others = [
            await call(
                client, "ask", {**args, "instruction": q, "presentation": "diagnostic"}
            )
            for q in PROMPTS
        ]
        others.append(await asyncio.to_thread(cli, req))
        row["parity"] = []
        for other in others:
            actual = extract(other, lines)
            row["parity"].append(
                all(
                    row.get(k) == actual.get(k)
                    for k in (
                        "status",
                        "error",
                        "context",
                        "rank",
                        "models",
                        "loads",
                        "steps",
                    )
                )
            )
    return row


async def run(part):
    pin = read(PLAN)
    rows = sample()
    with research() as directory:
        require(
            fingerprint() == pin["engine"] and network() == pin["isolation"],
            "Worker drift",
        )
        async with server() as (client, _):
            info = await call(client, "capabilities", {})
            require("context_size" in info["contracts"]["rerank"], "Discovery")
            for i, (key, (query, lines)) in enumerate(rows.items()):
                if i % JOBS != part:
                    continue
                start = time.monotonic()
                path = directory.parent / "reading.txt"
                path.write_text("\n".join(lines), encoding="utf-8")
                token = grant(path, ttl=LIMIT)["file_ref"]
                try:
                    arms = list(ARMS)
                    n = i % len(arms)
                    results = {
                        a: await request(client, token, lines, query, i, a)
                        for a in arms[n:] + arms[:n]
                    }
                finally:
                    revoke(token)
                elapsed = time.monotonic() - start
                require(elapsed < LIMIT, "Case time")
                with (ROOT / f"{key}.json").open("x") as f:
                    json.dump(
                        {"case_seconds": elapsed, "arms": results}, f, allow_nan=False
                    )
                print("case", i + 1, part, file=sys.stderr, flush=True)
        require(fingerprint() == pin["engine"], "Drift")


def batch(part):
    asyncio.run(run(part))


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        proof = freeze()
        with PLAN.open("x") as f:
            print(json.dumps(proof, indent=2, sort_keys=True), file=f)
    else:
        require(sys.argv[1:] == ["run"] and read(PLAN) == freeze(), "Plan mismatch")
        ROOT.mkdir()
        with ProcessPoolExecutor(max_workers=JOBS) as pool:
            list(pool.map(batch, range(JOBS)))
        files = {k: digest(ROOT / f"{k}.json") for k in sample()}
        require(freeze() == read(PLAN), "Receipt drift")
        (ROOT / "seal").write_text(
            json.dumps({"plan": digest(PLAN), "files": files}, sort_keys=True)
        )
