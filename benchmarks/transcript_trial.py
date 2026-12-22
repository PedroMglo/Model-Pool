"""Pre-register complete, partial and disjoint local transcript searches via MCP."""

import asyncio
import fcntl
import json
import os
import sys
import time

import bitext
from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install, seal
from disconnected_trial import network
from horizon_trial import save
from transcript_sources import DATA, PLAN, WORK, collect, manifests, read

from examples.transcript_review import review
from model_pool_mcp.references import grant, revoke

WHEEL = DATA / "grantwatch/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
DELIVERY = HERE / "results/delivery-grantwatch.json"
COUNTER = ("full", "partial", "none")
ENCODERS = dict(zip(("e5", "mini"), bitext.ENCODERS, strict=True))
BUDGET = {"max_seconds": 120, "max_mib": 3500, "max_steps": 36, "max_threads": 2}
LIMIT = 240


def pin():
    verify()
    require(os.environ["MODEL_POOL_CONSUMER"] == "transcript-review", "Consumer")
    archive = read(DELIVERY)["archive"]
    require(check_install(WHEEL, archive) == len(read(DELIVERY)["package"]), "Package")
    with bitext.store(bitext.ENCODERS):
        for name in bitext.ENCODERS:
            provider = bitext.verify_artifacts(name)
            require(
                provider["status"] == "ok"
                and provider["revision"] == bitext.PINS[name],
                "Model",
            )
        engine = bitext.fingerprint()
    return {
        "protocol": LOCK,
        "wheel": archive,
        "delivery": digest(DELIVERY),
        "engine": engine,
        "network": network(),
        "sources": manifests(),
        "programs": {
            k: digest(HERE / k)
            for k in (
                "transcript_trial.py",
                "transcript_sources.py",
                "../examples/transcript_review.py",
                "bitext.py",
                "falar_audio.py",
                "falar_inventory.py",
                "ami_clock.py",
                "media_inventory.py",
                "check.py",
                "disconnected_trial.py",
                "context_migration.py",
                "retrieval_diagnostic.py",
                "horizon_trial.py",
            )
        },
        "encoders": {alias: bitext.PINS[k] for alias, k in ENCODERS.items()},
        "arms": list(review(["a b"], ["c d"], set(), set())),
        "policy": BUDGET,
        "combined_seconds": LIMIT,
        "design": "Same-language source identification. FalAR 223 archived standalone hypotheses, six connected speaker groups. AMI 20 archived 120 s central windows, five meeting groups. Assign reference words and ASR segments by midpoint to four 30 s windows per meeting. Count empty sides separately. One complete excerpt per line, whitespace collapsed. No text truncation.",
        "cases": "Split each group by deterministic hash into two equal folds, dropping a final odd row. Each fold supplies queries once per condition. Include all, floor(half) or none of their references. Fill the rest from the opposite fold. Independently hash-order references. Equal lengths within every comparison. Exact original clip or window identity is the only correct match.",
        "methods": "Reciprocal E5 and research MiniLM through analyze, alternated, pooling on overflow. Word bigram Dice reciprocal maxima, positive unique ties only. Weak requires two bigrams and Dice >=0.08. Strong requires three and >=0.16. Review fills free endpoints after strong links using weakly supported agreement. Include individual extensions and individual vetoes. Use only list contents for decisions.",
        "evaluation": "Seal predictions before scoring. Report TP, FP, recall on present, precision among proposed, coverage per query and unsupported links per absent query. Utility TP minus 49 FP. A gain needs >=98% precision, >=80% recall on present items and higher utility than every control within each language and overlap condition with positives. Require zero false links in disjoint lists. Also report component counts. No automatic promotion on reused data. Times exclude shared prior transcription, grants and preview. Count serial model times and shared lexical work. Report raw MCP costs separately.",
        "scope": "Diagnostic on previously used local samples. No v1 score, release or change of defaults. No assumption of independent rows across conditions or within groups.",
    }


def cases(groups):
    for number, ((language, group), rows) in enumerate(sorted(groups.items())):
        ordered = sorted(rows, key=lambda row: seal(["split", language, group, row[0]]))
        n = len(rows) // 2
        require(n >= 2, "Small group")
        halves = ordered[:n], ordered[n : 2 * n]
        for fold, left in enumerate(halves):
            other = halves[1 - fold]
            for condition, k in zip(COUNTER, (n, n // 2, 0), strict=True):
                right = sorted(
                    left[:k] + other[: n - k], key=lambda row: seal(["target", row[0]])
                )
                truth = {
                    (i, j)
                    for i, a in enumerate(left)
                    for j, b in enumerate(right)
                    if a[0] == b[0]
                }
                require(len(truth) == k, "Bad reference mix")
                yield (
                    f"{language}-{number}-{fold}-{condition}",
                    [r[1] for r in left],
                    [r[2] for r in right],
                    truth,
                )


async def invoke(client, refs, arm, left, right):
    provider = ENCODERS[arm]
    request = {
        "capabilities": ["align"],
        "file_refs": refs,
        "inputs": {"alignment_unit": "line", "alignment_overflow": "pool"},
        "policy": {
            **BUDGET,
            "exclude_models": [k for k in bitext.ENCODERS if k != provider],
        },
    }
    preview = await call(client, "preview", {"request": request})
    require(
        preview["status"] == "preview"
        and not preview["execution"]["steps"]
        and preview["execution"]["models_loaded"]
        == preview["execution"]["generative_calls"]
        == 0,
        "Preview",
    )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": request})
    seconds = time.monotonic() - start
    require(
        all(ref not in json.dumps(out) for ref in refs)
        and str(HERE.parent) not in json.dumps(out),
        "Path or token leak",
    )
    detail = bitext.check(out, left, right, [provider], "reciprocal")
    require(
        "error" not in detail and seconds <= BUDGET["max_seconds"],
        f"Alignment {arm}: {detail.get('error')}",
    )
    return {**detail, "seconds": seconds, "evidence": seal(out["evidence"])}


async def predict(client, home, left, right, reverse):
    refs = []
    try:
        for i, col in enumerate((left, right)):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(grant(path, ttl=600)["file_ref"])
        calls = {}
        for arm in list(ENCODERS)[:: -1 if reverse else 1]:
            calls[arm] = await invoke(client, refs, arm, left, right)
    finally:
        for ref in refs:
            require(revoke(ref)["status"] == "revoked", "Revocation")
    pairs = {k: {tuple(pair) for pair in v["links"]} for k, v in calls.items()}
    start = time.monotonic()
    proposals = review(left, right, **pairs)
    native = time.monotonic() - start
    require(
        native + sum(v["seconds"] for v in calls.values()) <= LIMIT
        and sum(v["steps"] for v in calls.values()) <= BUDGET["max_steps"],
        "Combined budget",
    )
    return {
        "calls": calls,
        "lexical_and_review_seconds": native,
        "input": seal([left, right]),
        "rows": len(left),
        "decisions": {k: sorted(v) for k, v in proposals.items()},
    }


async def run():
    require(pin() == read(PLAN), "Plan drift")
    groups, missing = collect()
    inventory = {
        "missing": missing,
        "groups": [
            [lang, len(v), len(v) % 2] for (lang, _), v in sorted(groups.items())
        ],
    }
    folder = WORK / "predictions"
    folder.mkdir(exist_ok=True)
    truth, hashes = {}, {}
    with bitext.store(bitext.ENCODERS) as home:
        async with server() as (client, version):
            discovery = await call(client, "capabilities", {})
            require(
                set(discovery["families"]["retrieval"]["embed"]["ready"])
                == set(bitext.ENCODERS),
                "Availability",
            )
            for n, (name, left, right, labels) in enumerate(cases(groups)):
                path = folder / (name + ".json")
                if not path.exists():
                    row = await predict(client, home, left, right, n % 2)
                    save(path, dict(row, plan=digest(PLAN)))
                row = read(path)
                require(
                    row["plan"] == digest(PLAN) and row["input"] == seal([left, right]),
                    "Stale result",
                )
                hashes[name] = digest(path)
                truth[name] = sorted(labels)
                print(n + 1, name, len(left), flush=True)
    require(len(hashes) == 66 and pin() == read(PLAN), "Incomplete trial or drift")
    save(
        WORK / "sealed.json",
        {
            "plan": digest(PLAN),
            "protocol": version,
            "inventory": inventory,
            "predictions": hashes,
            "truth": seal(truth),
        },
    )
    save(WORK / "truth.json", truth)


if __name__ == "__main__":
    with (WORK / ".lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1:] == ["plan"]:
            save(PLAN, pin())
        elif sys.argv[1:] == ["run"]:
            asyncio.run(asyncio.wait_for(run(), timeout=3600))
        else:
            raise SystemExit(2)
