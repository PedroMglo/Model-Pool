"""Prospective bilingual support lookup. Keep keys, labels and text off public reports."""

import asyncio
import itertools
import math
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import bitext
import center_transfer
import link_cost_trial
import route_matrix
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from squad_context import read

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.retrieval import lexical

ROOT = HERE.parent / "artifacts/benchmarks/v1/shortlist"
PLAN = HERE / "shortlist-plan.json"
DELIVERY = HERE / "results/delivery-costplan.json"
WHEEL = ROOT.parent / "rebuilt-costplan/model_pool_mcp-0.5.1-py3-none-any.whl"
PRIOR = (
    *center_transfer.PRIOR,
    (center_transfer.PLAN, center_transfer.ROOT / "inputs"),
)
APPS = ["make", "gparted", "gnome-shell"]
A, B = bitext.ENCODERS
C = "mmarco-minilm"
MODELS = {"e5": [A], "mini": [B], "duo": [A, B], "cross": [C]}
POLICY = {"max_seconds": 60, "max_threads": 1, "max_steps": 4, "max_mib": 3500}
CONSUMER = "shortlist-probe"


def words(s):
    return set(re.findall(r"[^\W_]+", s.casefold()))


def inventory():
    with patch.multiple(link_cost_trial, ROOT=ROOT, NAMES=APPS, PREVIOUS=PRIOR):
        spec, rows = link_cost_trial.inventory()
    jobs = []
    for app, pairs in rows.items():
        clean = {
            k: v
            for k, v in pairs.items()
            if 11 <= min(map(len, v))
            and max(map(len, v)) <= 125
            and not words(v[0]) & words(v[1])
            and all(words(t) for t in v)
        }
        keys = sorted(clean, key=lambda k: seal(["ui-help", k]))
        require(len(keys) >= 40, "Eligible texts")
        spec[app]["short_disjoint"] = len(keys)
        for i, k in enumerate(keys[:16]):
            side = i % 2
            lang = ["en", "pt"][side]
            query = clean[k][side]
            terms = words(query)

            def distance(j, clean=clean, side=side, terms=terms, k=k):
                same = words(clean[j][side])
                return (-len(terms & same) / len(terms | same), seal([k, j]))

            # Reserve all queries, including the absent partners, from distractors.
            others = sorted(
                (j for j in keys[16:] if not terms & words(clean[j][1 - side])),
                key=distance,
            )
            ids = others[:8] if i // 2 % 4 == 0 else [k, *others[:7]]
            ids.sort(key=lambda j: seal(["panel", j, k]))
            passages = [clean[j][1 - side] for j in ids]
            require(
                len(ids) == len(set(passages)) == 8
                and not any(lexical(query, passages)),
                "Panel",
            )
            jobs.append(
                (app, lang, query, passages, ids.index(k) if k in ids else None)
            )
    return spec, jobs


def attach(home):
    (home / "models" / C).symlink_to(
        (bitext.ROOT / "store/models" / C).resolve(strict=True)
    )


def plan():
    verify()
    require(os.environ.get("MODEL_POOL_CONSUMER") == CONSUMER, "Consumer")
    check_install(WHEEL, read(DELIVERY)["archive"])
    spec, jobs = inventory()
    prior = [a for f, _ in PRIOR for a in read(f)["sources"]]
    require(len(set(prior)) == 54 and not set(APPS) & set(prior), "Source overlap")
    with bitext.store([A, B]) as home:
        attach(home)
        for model in (A, B, C):
            record = verify_artifacts(model)
            require(
                record["status"] == "ok" and record["revision"] == bitext.PINS[model],
                "Weights",
            )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "network": network(),
        "consumer": CONSUMER,
        "engine": engine,
        "wheel": digest(WHEEL),
        "hardware": seal(
            [
                next(
                    x
                    for x in Path("/proc/cpuinfo").read_text().splitlines()
                    if x.startswith("model name")
                ),
                sorted(os.sched_getaffinity(0)),
                Path("/proc/meminfo").read_text().splitlines()[0],
            ]
        ),
        "sources": spec,
        "partition": seal(jobs),
        "previous": len(prior),
        "models": bitext.PINS,
        "programs": {
            f: digest(HERE / f)
            for f in (
                "shortlist_trial.py",
                "link_cost_trial.py",
                "localization.py",
                "center_transfer.py",
                "route_matrix.py",
                "squad_context.py",
                "bitext.py",
                "retrieval_diagnostic.py",
                "horizon_trial.py",
                "context_migration.py",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "results/delivery-costplan.json",
                *(p.name for p, d in PRIOR),
            )
        },
        "arms": MODELS,
        "policy": POLICY,
        "design": "Each application has 16 disjoint queries in alternating EN/PT direction, two absent out of eight per direction. Remove overlap with 54 catalogues and repeated translations. Hash order. No lexical overlap across languages. Eight candidates, distractors from nearest same-language Jaccard within each app, no query key reused as a distractor. Constructed lists with access to hidden pairs, not end-to-end search. Rotate four arms sequentially in one MCP session. No retries. Verify all arm ranks against individual calls. Seal before scoring.",
        "decision": "Primary consumer accepts the unique first choice only when both encoders and the default reranker agree. Compare to each unique individual, fusion, agreement of encoders only, margin-only cross and abstain-all. Calibrate strict cross logit gap above largest wrong unique winner (floor zero) on make only. No calibration on evaluation. Charge 10 per wrong and one per available omission. Require strictly lower loss than every control, precision >=98%, coverage >=50%, zero proposals on missing in each of gparted and gnome-shell. Report marginal gains and reversals. No promotion.",
        "cost": "For primary, charge duo plus cross including both previews and transport. Same cumulative ceiling for each method. Max worker peak and summed steps. Fit median analyze wall time per arm and language on make. Compare absolute time error on the two other apps against preview where all selected profiles exist. No timing exclusions. No runtime changes. Report p50 and nearest rank p95. One host and tiny samples.",
    }


async def ask(client, home, lang, q, passages, arm):
    models = MODELS[arm]
    req = {
        "language": lang,
        "capabilities": ["rerank"],
        "inputs": {
            "query": q,
            "passages": passages,
            "retrieval_mode": "rerank" if arm == "cross" else "cooperative",
        },
        "policy": {
            **POLICY,
            "exclude_models": [k for k in (A, B, C) if k not in models],
        },
    }
    start = time.monotonic()
    pre = await client.tool("preview", request=req)
    require(
        pre["status"] == "preview"
        and not any(
            pre["execution"][k]
            for k in ("models_loaded", "steps_used", "generative_calls")
        ),
        "Preview",
    )
    cost = pre["planning"]["cost_review"]
    if arm == "cross":
        projected = cost["selected"]
        require(cost["required_steps"] == 1, "Rerank steps")
    else:
        projected = cost["with_encoders"]
        require(
            pre["planning"]["retrieval_selection"]["encoder_order"] == models
            and projected["steps"] == len(models) + 1,
            "Order",
        )
    require(
        not projected["unavailable"]
        and len(projected["missing_profile"]) + len(projected["participants"])
        == len(models),
        "Timing",
    )
    before = time.monotonic()
    out = await client.tool("analyze", request=req)
    end = time.monotonic()
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and not ex["generative_calls"]
        and ex["models_loaded"] == len(models)
        and 0 < ex["peak_tree_rss_kib"] <= 1024 * POLICY["max_mib"],
        "Execution",
    )
    if arm != "cross":
        row = route_matrix.observation(out, req, home)
        require(row["models"] == models and row["steps"] == 1 + len(models), "Trace")
    else:
        require(
            ex["steps_used"] == 1
            and len(out["evidence"]) == 1
            and out["result_evidence"]["rerank"] == [out["evidence"][0]["id"]],
            "Cross trace",
        )
    ops = out["operations"][: len(models)]
    for op, k in zip(ops, models, strict=True):
        prov = op["provenance"]
        require(
            prov["model"] == k
            and prov["revision"] == bitext.PINS[k]
            and op["elapsed_ms"] > 0,
            "Model",
        )
    hits = out["result"]["ranking"]
    require(
        sorted(h["index"] for h in hits) == list(range(8))
        and all(
            h["text"] == passages[h["index"]] and math.isfinite(h["score"])
            for h in hits
        )
        and all(a["score"] >= b["score"] for a, b in itertools.pairwise(hits)),
        "Ranking",
    )
    first = hits[0]
    gap = first["score"] - hits[1]["score"]
    return {
        "top": first["index"] if gap > 1e-12 else None,
        "gap": gap,
        "ranks": {
            k: [h["ranks"][k] for h in sorted(hits, key=lambda h: h["index"])]
            for k in models
            if k != C
        },
        "steps": ex["steps_used"],
        "peak": ex["peak_tree_rss_kib"],
        "elapsed_ms": (end - before) * 1000,
        "total_ms": (end - start) * 1000,
        "timing": projected["profiled_ms"],
        "missing": len(projected["missing_profile"]),
        "answer": seal(out["result"]),
        "trace": seal(out["evidence"]),
    }


async def run():
    pin = plan()
    require(pin == read(PLAN), "Plan drift")
    work = ROOT / "predictions"
    work.mkdir(mode=0o700)
    events = work / "events"
    settings = {
        "PYTHONPATH": str(HERE / "observation") + os.pathsep + os.environ["PYTHONPATH"],
        "MODEL_POOL_TEST_EVENTS": str(events),
    }
    files = []
    with bitext.store([A, B]) as home:
        attach(home)
        async with connect(settings, [str(HERE.parent)]) as client:
            for i, (app, lang, q, passages, _) in enumerate(inventory()[1]):
                arms = list(MODELS)
                # Balance rank position separately for each direction.
                offset = (i // 2 + i % 2) % len(arms)
                rows = {}
                for arm in arms[offset:] + arms[:offset]:
                    rows[arm] = await ask(client, home, lang, q, passages, arm)
                require(
                    rows["duo"]["ranks"] == rows["e5"]["ranks"] | rows["mini"]["ranks"],
                    "Ballot drift",
                )
                require(
                    sum(rows[k]["steps"] for k in ("cross", "duo"))
                    <= POLICY["max_steps"]
                    and max(
                        rows["cross"]["total_ms"] + rows["duo"]["total_ms"],
                        rows["e5"]["total_ms"],
                        rows["mini"]["total_ms"],
                    )
                    <= 1000 * POLICY["max_seconds"],
                    "Cost",
                )
                path = work / f"{i}.json"
                save(path, {"job": seal([app, lang, q, passages]), "arms": rows})
                files.append(digest(path))
                print(i, app, lang, flush=True)
    observed = Counter(events.read_text().splitlines())
    require(
        len(files) == 48 and observed == {"started": 241, "server": 1, "worker": 240},
        "Events",
    )
    save(work / "seal", {"plan": digest(PLAN), "files": files, "events": observed})


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        save(PLAN, plan())
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    else:
        raise SystemExit(2)
