"""Paired open-set topic triage on a fixed MASSIVE development sample."""

import asyncio
import fcntl
import json
import sys
import tarfile
import time

import massive as m
from check import HERE, LOCK, call, digest, require, server, verify
from context_migration import check_install, cli
from disconnected_trial import network

from examples.paired_claims import candidate
from examples.topic_review import TEMPLATES, proof, review
from model_pool_mcp.qualification import seal

ROOT = m.BASE.parent
WORK = ROOT / "topic-review"
PLAN = HERE / "topic-review-plan.json"
WHEEL = ROOT / "traceaudit/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
MODEL = {"classify": m.NLI, "embed": "e5-small", "verify_claim": m.NLI}
POLICY = m.POLICY | {"max_steps": 48, "include_intermediate": True}
GROUPS = {
    "daily": [
        ["weather", "meteorologia", "weather"],
        ["transport", "transportes", "transport"],
        ["cooking", "cozinha", "cooking"],
        ["news", "notícias", "news"],
        ["takeaway"],
        ["recommendation"],
    ],
    "devices": [
        ["calendar", "agenda e eventos", "calendar and events"],
        ["alarm", "alarmes", "alarms"],
        ["music", "música", "music"],
        ["iot", "casa inteligente", "smart home"],
        ["datetime"],
        ["audio"],
    ],
}
N = 8
BLOCK = 12


def inventory():
    source = m.BASE / "original.tar.gz"
    require(digest(source) == m.SHA, "Archive")
    with tarfile.open(source) as handle:
        raw = {
            lang: {
                r["id"]: r
                for r in map(json.loads, handle.extractfile(f"1.0/data/{locale}.jsonl"))
                if r["partition"] == "dev"
            }
            for lang, locale in m.LOCALES.items()
        }
    require(len(raw["en"]) == 2033 and raw["en"].keys() == raw["pt"].keys(), "Dev rows")
    groups = {}
    for group, options in GROUPS.items():
        ids = []
        for name, *_ in options:
            pool = [i for i, r in raw["en"].items() if r["scenario"] == name]
            chosen = sorted(pool, key=lambda i: seal(["topic", i]))[:N]
            require(
                len(chosen) == N
                and all(raw["pt"][i]["scenario"] == name for i in chosen),
                "Pair mismatch",
            )
            ids.extend(chosen)
        groups[group] = sorted(ids, key=lambda i: seal(["order", i]))
    return raw, groups


def freeze(groups):
    verify()
    wheels = json.loads((HERE / "results/delivery-traceaudit.json").read_bytes())
    for name in set(MODEL.values()):
        info = m.verify_artifacts(name)
        require(info["status"] == "ok" and info["revision"] == m.PINS[name], "Provider")
    return {
        "protocol": LOCK,
        "network": network(),
        "wheel": digest(WHEEL),
        "files_installed": check_install(WHEEL, wheels["archive"]),
        "engine": m.fingerprint(),
        "models": {k: m.PINS[k] for k in sorted(set(MODEL.values()))},
        "source": m.SHA,
        "license": "Amazon MASSIVE 1.0 CC BY 4.0",
        "partition": "dev",
        "groups": {k: seal(v) for k, v in groups.items()},
        "options": GROUPS,
        "n_per_scenario": N,
        "block": BLOCK,
        "policy": POLICY,
        "prompts": {k: v[1] for k, v in m.PROMPTS.items()},
        "files": {
            f: digest(HERE / f)
            for f in (
                "topic_trial.py",
                "../examples/topic_review.py",
                "../examples/paired_claims.py",
                "massive.py",
                "check.py",
                "context_migration.py",
                "disconnected_trial.py",
            )
        },
        "evaluation": "Development only. Two panels, same IDs across PT and EN. Four available categories and two missing. No fitting. Compare forced classify and E5, classify at score >= .8 with margin >= .01, E5 with gap >= .01, maximum full-pair entailment >= .8 with margin >= .01, and E5 top only checked by NLI with gap >= .01 and entailment >= .8. Exact ties withheld for selective policies. Compare forced and selective precision, supported recall, false accepts on missing topics and accepted volume. At the team's volume rank individual choices by their top score and separately by their gap, break ties by frozen order. Uncalibrated. No promotion.",
        "cost": "One thread, 3072 MiB per sequential call. Shared ceiling per block of 12 per method of 48 charged steps and 240 seconds. Include both E5 calls. Exclude CLI parity probes. Report actual model calls, steps, seconds and max worker RSS.",
    }


async def block(session, lang, labels, texts):
    costs = []

    async def invoke(req, prompt=None):
        cap = req["capabilities"][0]
        start = time.monotonic()
        if prompt:
            out = await call(
                session,
                "ask",
                {
                    "instruction": prompt,
                    "inputs": req["inputs"],
                    "policy": POLICY,
                    "presentation": "diagnostic",
                },
            )
        else:
            out = await call(session, "analyze", {"request": req})
        elapsed = time.monotonic() - start
        ex = out["execution"]
        require(
            out["status"] == "ok"
            and ex["models_loaded"] == 1
            and ex["generative_calls"] == 0
            and ex["steps"] == [cap]
            and ex["steps_used"] == len(req["inputs"].get("claim_pairs", [0])),
            "Execution",
        )
        item = out["evidence"][-1]
        prov = item["provenance"]
        require(
            item["value"] == out["result"]
            and item["capability"] == cap
            and prov["model"] == MODEL[cap]
            and prov["revision"] == m.PINS[MODEL[cap]],
            "Provider trace",
        )
        costs.append([cap, ex["steps_used"], elapsed, ex["peak_tree_rss_kib"]])
        return out

    direct = []
    for i, text in enumerate(texts):
        req = {
            "inputs": {"text": text, "labels": labels},
            "capabilities": ["classify"],
            "language": lang,
            "policy": POLICY,
        }
        out = await invoke(req, m.PROMPTS[lang][1])
        a, b = out["evidence"]
        require(
            a["value"] == {"text": text}
            and b["depends_on"] == [a["id"]]
            and out["result_evidence"] == {"classify": [a["id"], b["id"]]}
            and b["location"] == {"template_language": lang, "alternatives": 4},
            "Classification trace",
        )
        if i == 0:
            local = await asyncio.to_thread(cli, "analyze", req)
            require(
                local["status"] == "ok"
                and local["result"] == out["result"]
                and local["result_evidence"] == out["result_evidence"],
                "CLI parity",
            )
        scores = {r["label"]: r["score"] for r in out["result"]["labels"]}
        require(set(scores) == set(labels), "Labels")
        direct.append([scores[k] for k in labels])
    team = await review(invoke, texts, labels, lang, POLICY)
    pairs = [
        {"evidence": text, "claim": TEMPLATES[lang].format(label)}
        for text in texts
        for label in labels
    ]
    out = await invoke(
        {
            "inputs": {"claim_pairs": pairs},
            "capabilities": ["verify_claim"],
            "language": lang,
            "policy": POLICY,
        }
    )
    entry = proof(out, "verify_claim", "verify")
    require(entry["location"]["pair_indices"] == list(range(len(pairs))), "Coverage")
    relations = out["result"]["relations"]
    require(len(relations) == len(pairs), "Incomplete pair scan")
    for j, r in enumerate(relations):
        candidate(r, j)
    return {
        "direct": direct,
        "team": team,
        "pairs": [r["scores"] for r in relations],
        "costs": costs,
    }


async def run(raw, groups, frozen):
    require(frozen == json.loads(PLAN.read_bytes()), "Frozen configuration")
    async with server() as (session, version):
        require(version == "2025-11-25", "Protocol")
        for group, ids in groups.items():
            for n in range(0, len(ids), BLOCK):
                for lang in ("pt", "en") if n // BLOCK % 2 == 0 else ("en", "pt"):
                    dest = WORK / f"{group}-{lang}-{n}.json"
                    if dest.exists():
                        require(
                            json.loads(dest.read_bytes())["plan"] == digest(PLAN),
                            "Different plan",
                        )
                        continue
                    texts = [raw[lang][i]["utt"] for i in ids[n : n + BLOCK]]
                    labels = [row[1 + (lang == "en")] for row in GROUPS[group][:4]]
                    row = await block(session, lang, labels, texts)
                    with dest.open("x") as f:
                        print(
                            json.dumps(
                                row
                                | {
                                    "version": version,
                                    "plan": digest(PLAN),
                                    "block": seal([group, lang, ids[n : n + BLOCK]]),
                                }
                            ),
                            file=f,
                        )
                    print(dest.name, flush=True)


if __name__ == "__main__":
    with (WORK / "lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        raw, groups = inventory()
        frozen = freeze(groups)
        if sys.argv[1] == "pin":
            with PLAN.open("x") as f:
                print(json.dumps(frozen, indent=2, ensure_ascii=False), file=f)
        elif sys.argv[1] == "run":
            asyncio.run(run(raw, groups, frozen))
