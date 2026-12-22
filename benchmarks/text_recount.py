"""Audit critical word counts and substring positions in real bilingual text files."""

import asyncio
import fcntl
import json
import os
import re
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path
from statistics import median

import bitext
from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install, seal
from disconnected_trial import network
from horizon_trial import save
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke

BASE = HERE.parent / "artifacts/benchmarks/v1"
WORK = BASE / "recount-audit"
WHEEL = BASE / "textscan/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
PLAN = HERE / "text-recount-plan.json"
REPORT = HERE / "results/text-recount.json"
CACHE = BASE / "natural/flores.json"
POLICY = {"max_steps": 4, "max_threads": 1, "max_seconds": 30, "max_mib": 1024}
PROMPTS = {
    "pt": "Conta as palavras e procura o texto literal",
    "en": "Count words and find the literal text",
}


def read(path):
    return json.loads(path.read_bytes())


def inventory():
    data = read(CACHE)
    require(
        digest(CACHE)
        == "3fdc70212812fd81e39e960137f8bdc3cd224ac7d8d6ecb25922dd95d771dc36"
        and data["reader"] == digest(HERE / "natural_flores.py")
        and data["source"]
        == bitext.SOURCES["flores"]["sha256"]
        == digest(bitext.BASE / "devtest-00000-of-00001.parquet"),
        "FLORES",
    )
    for source, cols in (
        ("tatoeba", bitext.read("tatoeba")),
        ("flores", data["columns"]),
    ):
        for lang, col in zip(("pt", "en"), cols, strict=True):
            require(
                len(col) == bitext.SOURCES[source]["rows"]
                and all(
                    t.splitlines() == [t] and t.strip() and len(t) <= 900 for t in col
                ),
                "Column",
            )
            for n in range(16):
                lines = col[len(col) * n // 16 : len(col) * (n + 1) // 16]
                sep = ("\n", "\r\n", "\u2028", "\x85")[n % 4]
                body = sep.join(lines) + (sep if n % 2 else "")
                raw = (b"\xef\xbb\xbf" if n % 3 == 0 else b"") + body.encode()
                words = re.findall(r"\w+", lines[len(lines) // 2])
                query = max(words, key=len)
                absent = "absent-" + seal([source, lang, n])[:16]
                require(absent not in body and len(raw) <= 400000, "Probe")
                for mode, q in (("hit", query), ("miss", absent)):
                    yield f"{source}-{lang}-{n}-{mode}", raw, lines, body, q


def oracle(lines, body, q):
    matches = []
    for number, line in enumerate(lines, 1):
        next_start = 0
        for pos in range(len(line)):
            if pos >= next_start and line.startswith(q, pos):
                matches.append(
                    {
                        "line": number,
                        "column": pos + 1,
                        "excerpt": line[max(0, pos - 60) : pos + 120],
                        "page": None,
                    }
                )
                next_start = pos + len(q)
    require(len(matches) <= 500, "Unbounded case")
    return {
        "count": {
            "lines": len(lines),
            "characters": sum(1 for _ in body),
            "words": len(re.findall(r"\S+", body)),
        },
        "literal": {
            "matches": matches,
            "count": len(matches),
            "truncated": False,
            "case_sensitive": True,
        },
    }


def plan():
    verify()
    net = network()
    require(os.environ.get("MODEL_POOL_CONSUMER") == "plain-text-audit", "Consumer")
    require(check_install(WHEEL, digest(WHEEL)) == 56, "Wheel")
    return {
        "lock": LOCK,
        "wheel": digest(WHEEL),
        "engine": fingerprint(),
        "network": net,
        "programs": {
            k: digest(HERE / k)
            for k in (
                "text_recount.py",
                "check.py",
                "bitext.py",
                "natural_flores.py",
                "olm_review.py",
                "context_migration.py",
                "disconnected_trial.py",
                "horizon_trial.py",
            )
        },
        "sources": bitext.SOURCES,
        "policy": POLICY,
        "prompts": PROMPTS,
        "cases": {
            key: seal([raw.hex(), q, oracle(lines, body, q)])
            for key, raw, lines, body, q in inventory()
        },
        "design": "Same bilingual licensed texts across both methods. Sixteen consecutive blocks per language per corpus. Alternate line separators, terminal breaks and UTF-8 BOM. One longest word from middle line and one absent query each. Preview and analyze both modes, critical ask PT and EN, CLI first block per group. No weights. Verify public payload, exact excerpts, evidence and budget against an independent oracle. Reject any discrepancy. Diagnostic only, known sources.",
        "cost": "Alternating order. Times only for MCP analyze, excluding preparation, preview, ask, CLI, grant and external verification.",
    }


def inspect(out, expected, critical):
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and not ex["generative_calls"]
        and not ex["models_loaded"]
        and ex["steps_used"] == (4 if critical else 2)
        and set(out["result"]) == set(expected),
        "Delivery",
    )
    result = {k: dict(v) for k, v in out["result"].items()}
    if critical:
        certificates = ex["critical_checks"]
        require(len(certificates) == 2 and len(out["evidence"]) == 4, "Proof count")
        for goal, method in [
            ("count", "character_scan"),
            ("literal", "substring_recount"),
        ]:
            first, last = out["result_evidence"][goal]
            evidence = {e["id"]: e for e in out["evidence"]}
            require(
                result[goal].pop("verification") == {"method": method, "verified": True}
                and {
                    "method": method,
                    "verified": True,
                    "proposal_id": first,
                    "verification_id": last,
                    "goal": goal,
                    "capability": goal,
                }
                in certificates
                and evidence[first]["capability"] == goal
                and evidence[last]["capability"] == method
                and evidence[first]["source"] == evidence[last]["source"] == 0
                and evidence[last]["depends_on"] == [first],
                "Proof binding",
            )
    else:
        require("critical_checks" not in ex, "Unexpected proof")
    require(seal(result) == seal(expected), "Wrong answer")


async def one(client, ref, q, expected, parity, reverse):
    timings = {}
    for critical in (reverse, not reverse):
        policy = dict(POLICY, risk="critical" if critical else "standard")
        args = {
            "file_ref": ref,
            "inputs": {"query": q, "text_recount": critical},
            "policy": policy,
        }
        request = dict(args, capabilities=["count", "literal"])
        preview = await call(client, "preview", {"request": request})
        ex = preview["execution"]
        require(
            preview["status"] == "preview"
            and not ex["steps"]
            and ex["generative_calls"] == ex["models_loaded"] == 0,
            "Preview",
        )
        start = time.monotonic()
        answer = await call(client, "analyze", {"request": request})
        timings[policy["risk"]] = time.monotonic() - start
        inspect(answer, expected, critical)
        responses = [preview, answer]
        if critical:
            for prompt in PROMPTS.values():
                out = await call(
                    client,
                    "ask",
                    dict(args, instruction=prompt, presentation="diagnostic"),
                )
                inspect(out, expected, True)
                responses.append(out)
            if parity:
                out = await asyncio.to_thread(cli, request)
                inspect(out, expected, True)
                responses.append(out)
        for out in responses:
            text = json.dumps(out)
            require(ref not in text and str(HERE.parent) not in text, "Disclosure")
    require(all(0 < s <= POLICY["max_seconds"] for s in timings.values()), "Budget")
    return timings


async def run():
    require(plan() == read(PLAN), "Plan drift")
    rows = {}
    async with server() as (client, protocol):
        discovery = await call(client, "capabilities", {})
        require(
            all(
                "text_recount" in discovery["contracts"][k]
                for k in ("count", "literal")
            ),
            "Discovery",
        )
        with tempfile.TemporaryDirectory(dir=WORK) as tmp:
            path = Path(tmp) / "source.txt"
            for idx, (key, raw, lines, body, q) in enumerate(inventory()):
                path.write_bytes(raw)
                ref = grant(path, ttl=180)["file_ref"]
                try:
                    expected = oracle(lines, body, q)
                    timings = await one(
                        client,
                        ref,
                        q,
                        expected,
                        key.split("-")[2] == "0",
                        bool((idx + idx // 2) % 2),
                    )
                finally:
                    require(revoke(ref)["status"] == "revoked", "Revocation")
                rows[key] = {
                    "seconds": timings,
                    "matches": expected["literal"]["count"],
                    "lines": len(lines),
                }
                if len(rows) % 16 == 0:
                    print(len(rows), flush=True)
    require(
        len(rows) == 128
        and rows.keys() == read(PLAN)["cases"].keys()
        and plan() == read(PLAN),
        "Missing case",
    )
    return {
        "plan": digest(PLAN),
        "protocol": protocol,
        "batches": rows,
        "calls": {
            "preview": 256,
            "analyze": 256,
            "ask_pt": 128,
            "ask_en": 128,
            "cli": 8,
        },
        "seconds": {
            k: {
                "median": median(r["seconds"][k] for r in rows.values()),
                "total": sum(r["seconds"][k] for r in rows.values()),
            }
            for k in ("critical", "standard")
        },
        "critical_results": sum(2 * (3 + int(k.split("-")[2] == "0")) for k in rows),
        "sources": dict(Counter(k.split("-")[0] for k in rows)),
    }


if __name__ == "__main__":
    with (WORK / ".lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1:] == ["plan"]:
            save(PLAN, plan())
        elif sys.argv[1:] == ["run"]:
            save(REPORT, asyncio.run(asyncio.wait_for(run(), timeout=600)))
        else:
            raise SystemExit(2)
