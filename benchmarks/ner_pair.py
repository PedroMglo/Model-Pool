"""Cross the instruction language with the text and label languages over MCP."""

import asyncio
import os
import sys
from collections import Counter

import crossner as en
import crossner_review as previous
import multinerd_pt as pt
import symbol_inventory
from av_refs import read
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from math_titles import observe
from page_pair import query

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

BASE = HERE.parent / "artifacts/benchmarks/v1"
WORK = BASE / "natural"
PLAN = HERE / "ner-pair-plan.json"
WHEEL = BASE / "rebuilt-jsonkeys/model_pool_mcp-0.5.1-py3-none-any.whl"
SHA = "9a74a0455cdc0fb32cc2f20418675f8857683b407691e18c77ec7181d7f1bf23"
POLICY = previous.POLICY
LIMIT = 240
PROMPTS = {
    "pt": [
        "Extrai entidades.",
        "Entidades no texto.",
        "Identificar entidades.",
        "Extração de entidades.",
    ],
    "en": [
        "Extract entities.",
        "Entities in the text.",
        "Identify entities.",
        "List the entities.",
    ],
}
PORTUGUESE = [
    "pessoa",
    "organização",
    "localização",
    "animal",
    "entidade biológica",
    "corpo celeste",
    "doença",
    "evento",
    "alimento",
    "instrumento",
    "meio de comunicação",
    "entidade mitológica",
    "planta",
    "tempo",
    "veículo",
]
NEGATIVES = ["Hoje choveu bastante.", "It was raining yesterday."]


def environment(wheel, sha):
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "language-review", "Consumer")
    return {
        "protocol": LOCK,
        "wheel": sha,
        "installed": check_install(wheel, sha),
        "network": network(),
        "hardware": symbol_inventory.receipt()["hardware"],
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "ner_pair.py",
                "symbol_inventory.py",
                "av_refs.py",
                "page_pair.py",
                "context_migration.py",
                "check.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "math_titles.py",
                "horizon_trial.py",
                "disconnected_trial.py",
                "wheel_inventory.py",
            )
        },
    }


def select(domain, count):
    if domain == "multi":
        train = pt.examples("train")
        rows = pt.examples("val")
    else:
        train = en.examples(domain, "train")
        rows = en.examples(domain, "dev")
    exclude = {text for text, _ in train}
    texts = {text for text, _ in rows if text not in exclude}
    result = sorted(texts, key=lambda t: seal([domain, t]))[:count]
    require(len(result) == count, "Sample")
    return result


def population():
    dev = read(HERE / "entity-validation-plan.json")
    english = read(en.INVENTORY)
    portuguese = read(pt.SPEC)
    manifests = {}
    inputs = {}
    for d in [*en.DOMAINS, "multi"]:
        if d == "multi":
            for split in ("train", "val"):
                require(
                    digest(pt.source(split)) == portuguese["splits"][split]["sha256"],
                    "Portuguese data",
                )
            labels = dict(zip(pt.LABELS, pt.LABELS, strict=True))
            data = pt.SPEC
        else:
            require(
                digest(en.DATA / f"{d}-dev.txt") == dev["data"][d]["sha256"]
                and digest(en.DATA / f"{d}-train.txt")
                == english["data"][d]["hashes"]["train"],
                "English data",
            )
            labels, _ = en.training(d)
            data = HERE / "entity-validation-plan.json"
        texts = select(d, 64 if d == "multi" else 32)
        manifests[d] = {
            "n": len(texts),
            "order": seal(texts),
            "labels": labels,
            "origin": digest(data),
        }
        inputs[d] = texts
    return manifests, inputs


def pin():
    for name, rev in previous.PINS.items():
        state = verify_artifacts(name)
        require(state["status"] == "ok" and state["revision"] == rev, "Model")
    sample, _ = population()
    return {
        **environment(WHEEL, SHA),
        "engine": fingerprint(),
        "models": previous.PINS,
        "sample": sample,
        "prompts": PROMPTS,
        "translated": dict(zip(PORTUGUESE, pt.LABELS, strict=True)),
        "negative": NEGATIVES,
        "policy": POLICY,
        "case_seconds": LIMIT,
        "files": {
            k: digest(HERE / k)
            for k in (
                "crossner.py",
                "crossner_review.py",
                "multinerd_pt.py",
                "crossner-files.json",
                "multinerd-pt-files.json",
                "entity-validation-plan.json",
            )
        },
        "design": "Diagnostic on known development data. First 32 distinct texts by salted hash per CrossNER domain and 64 Portuguese MultiNERD validation texts, excluding exact repeats from each training split. Keep training label inventory, split at 16 labels. Compare PT names on the same MultiNERD texts. Alternate ask instruction order. Two artificial negative texts for person only. Seal before joining interval references. Primary exact character span and class micro F1, also measure full text matches, no-hit coverage, output language, trace and time. No promotion or publication of individual predictions.",
    }


def jobs(spec, inputs):
    order = [
        (d, part, "en")
        for d in [*en.DOMAINS, "multi"]
        for part in range(0, len(spec["sample"][d]["labels"]), 16)
    ]
    order.extend([("multi", 0, "pt"), ("empty", 0, "en")])
    for i, (domain, part, language) in enumerate(order):
        if domain == "empty":
            labels = ["person"]
            texts = NEGATIVES
        else:
            labels = (
                PORTUGUESE
                if language == "pt"
                else list(spec["sample"][domain]["labels"])[part : part + 16]
            )
            texts = inputs[domain]
        args = {
            "labels": labels,
            "entity_batches": [texts[j : j + 16] for j in range(0, len(texts), 16)],
        }
        for lang in ("pt", "en") if i % 2 else ("en", "pt"):
            yield [domain, part, language, lang], PROMPTS[lang][i % 4], args


def label(key):
    return "-".join(map(str, key)) + ".json"


async def run():
    spec = pin()
    events = WORK / "ner.events"
    require(
        spec == read(PLAN) and not events.exists(), "Plan drift or prior predictions"
    )
    files = {}
    _, inputs = population()
    with observe(events):
        async with connect({}, [str(HERE.parent), "private_ner_marker"]) as client:
            for key, prompt, args in jobs(spec, inputs):
                async with asyncio.timeout(LIMIT):
                    row = await query(client, prompt, None, args, POLICY, LIMIT)
                path = WORK / label(key)
                save(path, {"key": key, "input": seal([args, prompt]), **row})
                files[path.name] = digest(path)
                print(path.name, flush=True)
    require(spec == pin(), "Drift")
    save(
        WORK / "ner.commit.json",
        {
            "plan": digest(PLAN),
            "events": Counter(events.read_text().splitlines()),
            "files": files,
        },
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, pin())
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(run())
