"""Prespecified bilingual open-set intent comparison. Supplemental, not a v1 task."""

import asyncio
import json
import os
import sys
import tarfile
import time
from collections import Counter
from pathlib import Path

from bitext import ENCODERS, PINS, ROOT, store
from check import HERE, LOCK, call, digest, require, server, verify
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

BASE = ROOT / "benchmarks/v1/massive"
PLAN = HERE / "massive-plan.json"
SHA = "7df623fd2d300a4d235d6ee5bd396c9a28258d3a0ccb29abdb054506eba153f8"
NLI = "nli-minilm"
PINS = {
    NLI: "0a71e92a985b6e1ad1828cf67ce9c459639c1dca",
    **{k: PINS[k] for k in ENCODERS},
}
POLICY = {"max_seconds": 60, "max_threads": 1, "max_mib": 3072, "max_steps": 4}
CAPS = ["classify_intent", "classify"]
LOCALES = {"pt": "pt-PT", "en": "en-US"}
PROMPTS = {
    "pt": ["Classificação de intenção", "Classifica o texto"],
    "en": ["Intent classification", "Classify this text"],
}
# Fixed before any predictions. All nine options are always present, irrespective of scenario.
OPTIONS = {
    "alarm_set": ["definir um alarme", "set an alarm"],
    "alarm_query": ["consultar os alarmes", "check existing alarms"],
    "alarm_remove": ["cancelar um alarme", "cancel an alarm"],
    "calendar_set": ["agendar um evento", "schedule a calendar event"],
    "calendar_query": ["consultar a agenda", "check the calendar"],
    "calendar_remove": ["cancelar um evento da agenda", "cancel a calendar event"],
    "lists_createoradd": [
        "criar uma lista ou adicionar um item",
        "create a list or add an item",
    ],
    "lists_query": ["consultar uma lista", "check a list"],
    "lists_remove": [
        "apagar uma lista ou remover um item",
        "delete a list or remove an item",
    ],
}


def inventory():
    path = BASE / "original.tar.gz"
    require(digest(path) == SHA, "Archive")
    data = {}
    with tarfile.open(path) as archive:
        for lang, locale in LOCALES.items():
            raw = archive.extractfile(f"1.0/data/{locale}.jsonl")
            rows = [r for r in map(json.loads, raw) if r["partition"] == "test"]
            keep = [
                r
                for r in rows
                if r["scenario"] in {"audio", "alarm", "lists", "calendar"}
            ]
            require(
                len(keep) == len({r["id"] for r in keep}) == 702
                and all(
                    r["locale"] == locale
                    and r["utt"].strip()
                    and ((r["intent"] in OPTIONS) == (r["scenario"] != "audio"))
                    for r in keep
                ),
                "Inventory",
            )
            data[lang] = sorted(keep, key=lambda r: seal(["massive", r["id"]]))
    require(
        [(r["id"], r["intent"]) for r in data["pt"]]
        == [(r["id"], r["intent"]) for r in data["en"]],
        "Pairing",
    )
    return data


def model_store(model):
    # The NLI weights, like E5, belong to the standard project profile.
    return store([model]) if model != NLI else nli_store()


def nli_store():
    import tempfile
    from contextlib import contextmanager
    from unittest.mock import patch

    @contextmanager
    def isolated():
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            models = Path(home) / "models"
            models.mkdir()
            (models / NLI).symlink_to(
                (ROOT / "store/models" / NLI).resolve(strict=True)
            )
            yield

    return isolated()


def freeze(data):
    verify()
    engines = {}
    for name, pin in PINS.items():
        with model_store(name):
            info = verify_artifacts(name)
            require(info["status"] == "ok" and info["revision"] == pin, "Model")
            engines[name] = fingerprint()
    return {
        "lock": LOCK,
        "dataset": "https://amazon-massive-nlu-dataset.s3.amazonaws.com/amazon-massive-dataset-1.0.tar.gz",
        "sha256": SHA,
        "license": "CC BY 4.0",
        "partition": seal([r["id"] for r in data["pt"]]),
        "test": dict(Counter(r["intent"] for r in data["pt"])),
        "locale": LOCALES,
        "options": [[k, v] for k, v in OPTIONS.items()],
        "prompts": PROMPTS,
        "models": PINS,
        "engines": engines,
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
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "massive.py",
                "massive_score.py",
                "check.py",
                "olm_review.py",
                "bitext.py",
                "retrieval_diagnostic.py",
                "paired.py",
            )
        },
        "policy": POLICY,
        "case_seconds": 1200,
        "batch": 16,
        "jobs": 2,
        "audit": "ask in source locale and CLI for both NLI tasks on first row in each block. One stdio server per locale and model. Preview every main call.",
        "evaluation": "All alarm, calendar, lists and audio test items, same IDs. Audio is out of scope. Never execute commands. Primary precision, coverage and false accepts on audio. NLI uses native decision. Rank 1 of classify, cosine or mean, and all agreements are joint diagnostics. No adaptation. Worker ID bootstrap per language only.",
    }


async def request(s, cap, lang, inputs, audit=False):
    base = {"inputs": inputs, "policy": POLICY}
    req = dict(**base, capabilities=[cap], language=lang)
    plan = await call(s, "preview", {"request": req})
    require(plan["status"] == "preview" and not plan["execution"]["steps"], "Plan")
    tick = time.monotonic()
    out = await call(s, "analyze", {"request": req})
    elapsed = time.monotonic() - tick
    ex = out["execution"]
    require(
        not ex["generative_calls"] and ex["models_loaded"] <= 1, "Unexpected operation"
    )
    ok = out["status"] == "ok"
    result = out.get("result") if ok else None
    if ok:
        require(
            out["result_evidence"] and ex["steps"] == [cap] and result,
            "Invalid success",
        )
    meta = {
        "seconds": elapsed,
        "peak": ex["peak_tree_rss_kib"],
        "status": out["status"],
        "traced": bool(out.get("result_evidence")),
        "selected": ex["steps"] == [cap],
        "loads": ex["models_loaded"],
    }
    if audit:
        daily = await call(
            s, "ask", dict(**base, instruction=PROMPTS[lang][CAPS.index(cap)])
        )
        command = await asyncio.to_thread(cli, req)
        meta["audit"] = [
            bool(
                ok
                and other["status"] == "ok"
                and other.get("result_evidence")
                and other["result"] == result
            )
            for other in (daily, command)
        ]
    return result, meta


async def block(s, name, lang, texts):
    start = time.monotonic()
    labels = [pair[int(lang == "en")] for pair in OPTIONS.values()]
    rows = []
    if name == NLI:
        for i, text in enumerate(texts):
            row = {}
            for cap in CAPS:
                result, meta = await request(
                    s, cap, lang, {"text": text, "labels": labels}, i == 0
                )
                value = None
                if result:
                    require(
                        sorted(v["label"] for v in result["labels"]) == sorted(labels),
                        "Ranking",
                    )
                    chosen = (
                        result["selection"]
                        if cap == CAPS[0]
                        else result["labels"][0]["label"]
                    )
                    value = labels.index(chosen) if chosen else None
                row[cap] = [value, meta]
            rows.append(row)
    else:
        calls = []
        for role, strings in (("passage", labels), ("query", texts)):
            calls.append(
                await request(
                    s, "embed", lang, {"texts": strings, "embedding_role": role}
                )
            )
        (docs, _), (queries, _) = calls
        if docs and queries:
            require(
                len(queries["vectors"]) == len(texts)
                and len(docs["vectors"]) == len(labels),
                "Vectors",
            )
            rows = [
                [sum(x * y for x, y in zip(a, b, strict=True)) for b in docs["vectors"]]
                for a in queries["vectors"]
            ]
        else:
            rows = [None] * len(texts)
    duration = time.monotonic() - start
    require(duration < (900 if name == NLI else 150), "Time limit")
    return {
        "rows": rows,
        "elapsed": duration,
        "calls": [] if name == NLI else [m for _, m in calls],
    }


async def predict(lang, data, pin):
    directory = BASE / lang
    directory.mkdir()
    for name in PINS:
        with model_store(name):
            require(fingerprint() == pin["engines"][name], "Engine")
            async with server() as (s, _):
                contracts = (await call(s, "capabilities", {}))["contracts"]
                require({*CAPS, "embed"} <= contracts.keys(), "Discovery")
                for i in range(0, len(data), 16):
                    rows = data[i : i + 16]
                    result = await block(s, name, lang, [r["utt"] for r in rows])
                    path = directory / f"{name}-{i}.json"
                    with path.open("x") as f:
                        json.dump(result, f, allow_nan=False)
        require(fingerprint_for(name) == pin["engines"][name], "Drift")
    with (directory / "seal").open("x") as f:
        json.dump(
            {
                "plan": digest(PLAN),
                "hashes": {p.name: digest(p) for p in directory.glob("*.json")},
            },
            f,
        )


def fingerprint_for(name):
    with model_store(name):
        return fingerprint()


if __name__ == "__main__":
    data = inventory()
    pin = freeze(data)
    if sys.argv[1] == "plan":
        print(json.dumps(pin, indent=2, ensure_ascii=False))
    else:
        require(pin == json.loads(PLAN.read_text()), "Changed plan")
        lang = sys.argv[1]
        asyncio.run(predict(lang, data[lang], pin))
