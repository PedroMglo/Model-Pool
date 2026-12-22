"""Evaluate per-session latency advice on fresh UI catalogs, without scoring translations."""

import asyncio
import os
import sys
import time
from collections import Counter, defaultdict
from statistics import median
from unittest.mock import patch

import shortlist_trial as prior
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from squad_context import read

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = prior.ROOT.parent / "sessiontime"
PLAN = HERE / "session-timing-plan.json"
WHEEL = ROOT.parent / "rebuilt-sessiontime/model_pool_mcp-0.5.1-py3-none-any.whl"
OFFLINE = HERE / "results/offline-sessiontime.json"
OLD = HERE / "results/shortlist-observations.json"
APPS = ["gettext-tools", "gtk40", "libc"]
HISTORY = (*prior.PRIOR, (prior.PLAN, prior.ROOT / "inputs"))
SIZES = (4, 8, 16)
ARMS = ("cross", "duo")
CONSUMER = "session-clock"


def inventory():
    with patch.multiple(prior.link_cost_trial, ROOT=ROOT, NAMES=APPS, PREVIOUS=HISTORY):
        spec, rows = prior.link_cost_trial.inventory()
    jobs = []
    for app, pairs in rows.items():
        clean = {
            k: v
            for k, v in pairs.items()
            if 11 <= min(map(len, v))
            and max(map(len, v)) <= 125
            and not prior.words(v[0]) & prior.words(v[1])
            and all(prior.words(t) for t in v)
        }
        keys = sorted(clean, key=lambda k: seal(["time", k]))
        n = 8 if app == APPS[0] else 2
        spec[app]["short_disjoint"] = len(keys)
        spec[app]["per_size_per_language"] = n
        pool = keys[6 * n :]
        for j, k in enumerate(keys[: 6 * n]):
            side = j % 2
            lang = ["en", "pt"][side]
            size = SIZES[(j // 2) % 3]
            q = clean[k][side]
            spare = [
                h for h in pool if not prior.words(q) & prior.words(clean[h][1 - side])
            ]
            choices = sorted(
                [k, *sorted(spare, key=lambda h, k=k: seal([k, h]))[: size - 1]],
                key=lambda h, k=k: seal([h, k]),
            )
            candidates = [clean[h][1 - side] for h in choices]
            require(
                len(choices) == len(set(candidates)) == size
                and not any(prior.lexical(q, candidates)),
                "Panel",
            )
            jobs.append((app, lang, q, candidates))
    require(len(jobs) == len({q for app, lang, q, p in jobs}) == 72, "Queries")
    return spec, jobs


def plan():
    verify()
    check_install(WHEEL, read(OFFLINE)["installation"]["candidate"]["wheel"])
    require(
        os.getenv("MODEL_POOL_CONSUMER") == CONSUMER
        and os.getenv("MODEL_POOL_SESSION_TIMING") == "1",
        "Scope",
    )
    with prior.bitext.store([prior.A, prior.B]) as home:
        prior.attach(home)
        for k, v in prior.bitext.PINS.items():
            item = verify_artifacts(k)
            require(item["status"] == "ok" and item["revision"] == v, "Model")
        engine = fingerprint()
    spec, jobs = inventory()
    history = set().union(*(set(read(f)["sources"]) for f, d in HISTORY))
    require(len(history) == 57 and not history.intersection(APPS), "History")
    return {
        "protocol": LOCK,
        "network": network(),
        "engine": engine,
        "wheel": digest(WHEEL),
        "consumer": CONSUMER,
        "arms": {k: prior.MODELS[k] for k in ARMS},
        "policy": prior.POLICY,
        "models": prior.bitext.PINS,
        "previous": len(history),
        "sources": spec,
        "partition": seal(jobs),
        "GNU_make": digest(OLD),
        "files": {
            f: digest(HERE / f)
            for f in (
                "session_timing.py",
                "shortlist_trial.py",
                "shortlist-plan.json",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "link_cost_trial.py",
                "localization.py",
                "bitext.py",
                "retrieval_diagnostic.py",
                "horizon_trial.py",
                "context_migration.py",
                *(f.name for f, d in HISTORY),
            )
        },
        "design": "One fresh scoped stdio session with session timing on. Exclude both languages from 57 previous catalogs. Alternate the order of mMARCO and the two-encoder route within each direction and size. Eight gettext-tools queries per size and language. Follow with two new queries per cell on GTK and two on glibc. Compute forecasts before analyze. Verify matching route, full permutation, revisions, trace, steps, worker peak and session median. No scoring by answer, no retries. Probe budget risks in preview only, another named process, same consumer restart and opt-out.",
        "criterion": "Compare mean absolute error against elapsed analyze wall time excluding preview, on the 48 later calls. Require lower error than the previous GNU Make median per arm and language (8 options, previous session) on each application and each size. Compare also to complete pilot times where available. Always report errors and underestimates per route. No automatic policy change. Same machine, short UI messages, no induced load, small cells, changing time and load.",
    }


def req(job, arm):
    _, lang, q, candidates = job
    return {
        "capabilities": ["rerank"],
        "language": lang,
        "inputs": {
            "query": q,
            "passages": candidates,
            "retrieval_mode": "rerank" if arm == "cross" else "cooperative",
        },
        "policy": {
            **prior.POLICY,
            "exclude_models": [
                k for k in (prior.A, prior.B, prior.C) if k not in prior.MODELS[arm]
            ],
        },
    }


async def preview(client, r, history, arm):
    pre = await client.tool("preview", request=r)
    require(
        pre["status"] == "preview"
        and not any(
            pre["execution"][k]
            for k in ("models_loaded", "steps_used", "generative_calls")
        ),
        "Preview",
    )
    plan = pre["planning"]
    cost = plan["cost_review"]
    route = (
        [plan["graph"][0]["provider"]["id"]]
        if arm == "cross"
        else plan["retrieval_selection"]["encoder_order"]
    )
    require(route == prior.MODELS[arm] and plan["threads"] == 1, "Route")
    timing = cost.get("session_timing")
    if len(history) < 8:
        require(timing is None, "Premature timing")
    else:
        require(
            timing
            == {
                "advisory_only": True,
                "providers": route,
                "successful_requests": len(history),
                "median_elapsed_ms": median(history),
                "deadline_risk": median(history) > 1000 * r["policy"]["max_seconds"],
            },
            "Estimate drift",
        )
    chosen = cost["selected" if arm == "cross" else "with_encoders"]
    require(
        not chosen["unavailable"] and cost["measured_model_ms"] is None, "Promotion"
    )
    return timing, chosen["profiled_ms"] if not chosen["missing_profile"] else None


async def observe(client, job, arm, history):
    r = req(job, arm)
    estimate, pilot = await preview(client, r, history, arm)
    start = time.monotonic()
    out = await client.tool("analyze", request=r)
    elapsed = 1000 * (time.monotonic() - start)
    ex = out["execution"]
    models = prior.MODELS[arm]
    require(
        out["status"] == "ok"
        and 0 < elapsed <= 60000
        and ex["elapsed_ms"] > 0
        and ex["models_loaded"] == len(models)
        and not ex["generative_calls"]
        and ex["steps_used"] == (1 if arm == "cross" else 3)
        and 0 < ex["peak_tree_rss_kib"] <= 3500 * 1024,
        "Costs",
    )
    evidence = out["evidence"]
    require(
        len(evidence) == len(set(out["result_evidence"]["rerank"]))
        and {e["id"] for e in evidence} == set(out["result_evidence"]["rerank"]),
        "Trace",
    )
    require(
        len(evidence) == ex["steps_used"]
        and evidence[-1]["capability"] == "rerank"
        and evidence[-1]["depends_on"] == [e["id"] for e in evidence[:-1]],
        "Graph",
    )
    for e, k in zip(evidence[: len(models)], models, strict=True):
        p = e["provenance"]
        require(p["model"] == k and p["revision"] == prior.bitext.PINS[k], "Revision")
    hits = out["result"]["ranking"]
    require(
        sorted(h["index"] for h in hits) == list(range(len(job[3])))
        and all(h["text"] == job[3][h["index"]] for h in hits),
        "Coverage",
    )
    history.append(ex["elapsed_ms"])
    return {
        "app": job[0],
        "lang": job[1],
        "options": len(job[3]),
        "arm": arm,
        "estimate": estimate,
        "pilot": pilot,
        "elapsed_ms": elapsed,
        "internal_ms": ex["elapsed_ms"],
        "steps": ex["steps_used"],
        "peak": ex["peak_tree_rss_kib"],
        "trace": seal(evidence),
        "answer": seal(out["result"]),
    }


async def run():
    pin = plan()
    require(pin == read(PLAN), "Plan changed")
    work = ROOT / "timed"
    work.mkdir(mode=0o700)
    events = work / "events"
    settings = {
        "PYTHONPATH": str(HERE / "observation") + os.pathsep + os.environ["PYTHONPATH"],
        "MODEL_POOL_TEST_EVENTS": str(events),
    }
    _, jobs = inventory()
    private = [str(HERE.parent)]
    history = defaultdict(list)
    files = []
    probes = []
    with prior.bitext.store([prior.A, prior.B]) as home:
        prior.attach(home)
        async with connect(settings, private) as client:
            info = await client.tool("capabilities")
            require(
                info["session_timing"]
                == {
                    "capability": "rerank",
                    "minimum": 8,
                    "window": 32,
                    "capacity": 128,
                },
                "Limits",
            )
            for i, job in enumerate(jobs):
                for arm in ARMS if (i // 6 + i % 2) % 2 == 0 else ARMS[::-1]:
                    row = await observe(
                        client, job, arm, history[job[1], len(job[3]), arm]
                    )
                    path = work / f"{len(files)}.json"
                    save(path, row)
                    files.append(digest(path))
                print(i, job[0], job[1], len(job[3]), flush=True)
            for job in jobs[:6]:
                for arm in ARMS:
                    request = req(job, arm)
                    request["policy"]["max_seconds"] = 1
                    forecast, _ = await preview(
                        client, request, history[job[1], len(job[3]), arm], arm
                    )
                    probes.append(forecast)
            async with connect(
                {**settings, "MODEL_POOL_CONSUMER": "second-clock"}, private
            ) as other:
                await preview(other, req(jobs[0], "cross"), [], "cross")
        for enabled in ("1", "0"):
            async with connect(
                {**settings, "MODEL_POOL_SESSION_TIMING": enabled}, private
            ) as fresh:
                require(
                    ("session_timing" in await fresh.tool("capabilities"))
                    == (enabled == "1"),
                    "Opt-out",
                )
                for arm in ARMS:
                    await preview(fresh, req(jobs[0], arm), [], arm)
    counters = Counter(events.read_text().splitlines())
    require(
        len(files) == 144 and counters == {"started": 220, "server": 4, "worker": 216},
        "Events",
    )
    save(
        work / "seal",
        {"files": files, "probes": probes, "events": counters, "plan": digest(PLAN)},
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        save(PLAN, plan())
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    else:
        raise SystemExit(2)
