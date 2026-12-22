"""Direct independent builds on small public help forums, with abstention before inference."""

import asyncio
import hashlib
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import snips_score as score
import snips_trial as trial
from check import HERE, LOCK, digest, require, verify
from delivery import tree
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

import model_pool_mcp
from examples.support_vote import SupportVote
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/supporttransfer"
PLAN = HERE / "support-transfer-plan.json"
DELIVERY = HERE / "results/delivery-pagelimits.json"
REV = "9bac08b980f0f570c4166e2d7243c2971df50d8f"
FILES = {
    "AskUbuntuCorpus.json": "59eab89d083673c84b666da91dcaae3cb89bae4f",
    "WebApplicationsCorpus.json": "2fda3d1c8a922d51fc1370ac1c1830abd3b07dd2",
    "LICENSE": "1636be2a2833211f114dee179449c7c9c6e8c3e5",
    "README.md": "6152747b385c6b899d1863e5125991559ab8d4a2",
}
SETS = {
    "ubuntu": ("AskUbuntuCorpus.json", 50, 109, 5),
    "webapps": ("WebApplicationsCorpus.json", 28, 59, 4),
}
LIMIT = 240
JOBS = 2
THRESHOLDS = (8, 3)


def population(site):
    name, n, q, out = SETS[site]
    rows = read(ROOT / "inputs" / name)["sentences"]
    train = []
    test = []
    for i, r in enumerate(rows):
        label = r["intent"]
        require(
            type(r["training"]) is bool
            and label.strip()
            and 0 < len(r["text"].strip()) <= 900,
            "Record",
        )
        if r["training"] and label == "None":
            continue
        target = train if r["training"] else test
        target.append((seal([REV, name, i]), r["text"].strip(), label))
    _, docs, support = zip(*sorted(train), strict=True)
    _, queries, labels = zip(*sorted(test), strict=True)
    require(
        (len(train), len(test), labels.count("None")) == (n, q, out)
        and set(labels) - set(support) == {"None"},
        "Population",
    )
    return list(docs), list(support), list(queries), list(labels)


def pin():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "support-transfer", "Consumer")
    installed = Path(model_pool_mcp.__file__).parent
    require(
        installed.is_relative_to(Path(sys.prefix))
        and tree(installed) == read(DELIVERY)["package"],
        "Package",
    )
    files = {}
    for name, expected in FILES.items():
        raw = (ROOT / "inputs" / name).read_bytes()
        require(
            hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() == expected,
            "Git file",
        )
        files[name] = hashlib.sha256(raw).hexdigest()
    engines = {}
    for name in trial.bitext.ENCODERS:
        with trial.bitext.store([name]):
            r = verify_artifacts(name)
            require(
                r["status"] == "ok" and r["revision"] == trial.bitext.PINS[name],
                "Weights",
            )
            engines[name] = fingerprint()
    return {
        "protocol": LOCK,
        "delivery": digest(DELIVERY),
        "network": network(),
        "engines": engines,
        "weights": {name: trial.bitext.PINS[name] for name in engines},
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
        "source": "Braun et al. SIGDIAL 2017, sebischair/NLU-Evaluation-Corpora, CC BY-SA 3.0. English Ask Ubuntu and Web Applications. Local study of intent routing, no entity task or execution of requests.",
        "revision": REV,
        "files": files,
        "partitions": {site: seal(population(site)) for site in SETS},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "support_transfer.py",
                "snips_trial.py",
                "snips_score.py",
                "check.py",
                "delivery.py",
                "bitext.py",
                "disconnected_trial.py",
                "entity_validation.py",
                "hint_trial.py",
                "minds_replay.py",
                "title_vectors.py",
                "title_rank.py",
                "squad_context.py",
                "horizon_trial.py",
                "paired.py",
                "faquad_score.py",
                "observation/sitecustomize.py",
                "../examples/example_vote.py",
                "../examples/sparse_vote.py",
                "../examples/support_vote.py",
                "../examples/field_search.py",
                "../examples/passage_index.py",
                "../examples/semantic_index.py",
            )
        },
        "arms": [[k, v] for k, v in trial.ARMS.items()],
        "jobs": JOBS,
        "seconds_per_arm": LIMIT,
        "votes": list(THRESHOLDS),
        "policy": [trial.vectors.POLICY, trial.minds_replay.POLICY],
        "prompts": [trial.vectors.PROMPTS, trial.minds_replay.PROMPTS],
        "population": "Keep all official test requests, including None. Remove only None from support. Stable order by source index digest. Only text sent to MCP. Report full and disjoint from casefold/whitespace-normalized training. One benchmark family, two services, no tuning.",
        "design": "Same independent builds as Snips per site and rule. BM25 local, E5, MiniLM, pair BM25+E5 via MCP RRF and adaptive BM25 then pair unless lexical unanimity. Fixed 8 vs fixed 3. First k distinct uncontested texts must agree. Skip every provider if no eligible label. Never discard an ineligible label from the retrieval index. Explicit preview and analyze all batches, CLI and PT/EN ask at endpoints. Costs include parity and startup.",
        "primary": "Pair at 3 vs each individual at 3 on both services and both views. Require >=98% precision, >=30% coverage, loss at price 10 below withholding, positive lower 95% paired savings bound vs all singles and at least one passing neural single. Cluster by intent, 2000 replicates. Report 1 and 50 sensitivity. No promotion.",
        "secondary": "Adaptive at 3 must pass, not increase mistakes or loss vs pair, and encode fewer queries and batches. Eight-vote reference assessed separately. If all categories lack support, require zero provider activity, abstain on every test item and report zero coverage.",
    }


def workspace(site, k):
    return patch.multiple(
        trial,
        ROOT=ROOT / f"{site}-{k}",
        PLAN=PLAN,
        ABSENT="None",
        JOBS=JOBS,
        SECONDS=LIMIT,
    )


def run_arm(arm, docs, support, queries, k):
    start = time.monotonic()
    folder = trial.ROOT / arm
    folder.mkdir(mode=0o700)
    voter = SupportVote(docs, support, required=k)
    fused = {}
    dense = {}
    if not voter.eligible:
        proposals = []
        for _ in queries:
            choice, n, reason = voter.cascade(iter(()))
            require(n == 0 and choice is None, "Preflight")
            proposals.append([choice, reason])
    else:
        lexical, pending, parts = trial.prepare(arm, docs, voter, queries)
        if pending:
            trial.build(arm, parts)
            dense, _ = trial.rankings(arm, parts)
        if arm in ("pair", "adaptive") and dense:
            fused = asyncio.run(trial.combine(lexical, dense, docs, queries))
        proposals = trial.decide(voter, arm, lexical, dense, fused, len(queries))
    save(folder / "proposals", {"fused": fused, "votes": proposals})
    elapsed = time.monotonic() - start
    require(0 < elapsed <= LIMIT, "Budget")
    save(
        folder / "receipt",
        {
            "plan": digest(PLAN),
            "proposals": digest(folder / "proposals"),
            "build": digest(folder / "seal") if dense else None,
            "seconds": elapsed,
        },
    )
    print(trial.ROOT.name, arm, round(elapsed, 3), flush=True)


def run():
    require(pin() == read(PLAN), "Pin")
    seals = {}
    for site in SETS:
        docs, support, queries, _ = population(site)
        for k in THRESHOLDS:
            with workspace(site, k):
                trial.ROOT.mkdir(mode=0o700)
                for arm in trial.ARMS:
                    events = trial.ROOT / arm / "events"
                    with patch.dict(
                        os.environ,
                        MODEL_POOL_TEST_EVENTS=str(events),
                        PYTHONPATH=str(HERE / "observation")
                        + os.pathsep
                        + os.environ["PYTHONPATH"],
                    ):
                        run_arm(arm, docs, support, queries, k)
                    seals[f"{site}-{k}/{arm}"] = [
                        digest(trial.ROOT / arm / "receipt"),
                        digest(events) if events.exists() else None,
                    ]
    require(pin() == read(PLAN), "Drift")
    save(ROOT / "sealed", seals)


def review(site, k, seals):
    docs, support, queries, labels = population(site)
    voter = SupportVote(docs, support, required=k)
    choices, costs = {}, {}
    for arm in trial.ARMS:
        receipt, event = seals[f"{site}-{k}/{arm}"]
        folder = trial.ROOT / arm
        events = folder / "events"
        require(
            receipt == digest(folder / "receipt")
            and event == (digest(events) if events.exists() else None),
            "Seals",
        )
        observed = (
            Counter(events.read_text().splitlines()) if events.exists() else Counter()
        )
        if voter.eligible:
            choices[arm], costs[arm] = score.audit(
                arm, docs, voter, queries, {arm: receipt}
            )
        else:
            meta = read(folder / "receipt")
            require(
                meta["plan"] == digest(PLAN)
                and meta["build"] is None
                and 0 < meta["seconds"] <= LIMIT
                and meta["proposals"] == digest(folder / "proposals")
                and read(folder / "proposals")
                == {
                    "fused": {},
                    "votes": [[None, "insufficient_support"]] * len(queries),
                },
                "Preflight",
            )
            choices[arm] = [None] * len(queries)
            costs[arm] = {
                "wall_seconds": meta["seconds"],
                "encoded_queries": 0,
                "fusion_queries": 0,
                "query_batches": 0,
                "reasons": {"insufficient_support": len(queries)},
            }
        c = costs[arm]
        expected = (
            sum(
                v["all_calls"]
                for v in c["embedding"]["by_model"][trial.ARMS[arm]].values()
            )
            if c["encoded_queries"]
            else 0
        )
        require(
            set(observed) <= {"started", "server", "worker", "cli"}
            and observed["worker"] == expected
            and (
                not observed
                if not expected
                else observed["server"] == JOBS + int(bool(c["fusion_queries"]))
            ),
            "Observed execution",
        )
        c["events"] = dict(observed)
    keys = set(voter.keys)
    disjoint = [
        i for i, q in enumerate(queries) if " ".join(q.casefold().split()) not in keys
    ]
    views = {
        "all": score.view(labels, choices),
        "disjoint": score.view(
            [labels[i] for i in disjoint],
            {a: [p[i] for i in disjoint] for a, p in choices.items()},
        ),
    }
    fewer = all(
        costs["adaptive"][f] < costs["pair"][f]
        for f in ("encoded_queries", "query_batches")
    )
    return {
        "support": dict(voter.support),
        "eligible": sorted(voter.eligible),
        "costs": costs,
        "views": views,
        "primary": all(v["primary"] for v in views.values()),
        "secondary": fewer and all(v["adaptive_quality"] for v in views.values()),
    }


def report():
    require(pin() == read(PLAN), "Pin")
    seals = read(ROOT / "sealed")
    require(len(seals) == len(SETS) * len(THRESHOLDS) * len(trial.ARMS), "Arms")
    results = {}
    for site in SETS:
        for k in THRESHOLDS:
            with workspace(site, k):
                results[f"{site}-{k}"] = review(site, k, seals)
    return {
        "plan": digest(PLAN),
        "seal": digest(ROOT / "sealed"),
        "results": results,
        "promotion": False,
        **{
            name: all(results[f"{site}-3"][name] for site in SETS)
            for name in ("primary", "secondary")
        },
    }


if __name__ == "__main__":
    action = sys.argv[1]
    if action == "pin":
        save(PLAN, pin())
    elif action == "run":
        run()
    elif action == "report":
        print(json.dumps(report(), indent=2, sort_keys=True, allow_nan=False))
    else:
        raise SystemExit(2)
