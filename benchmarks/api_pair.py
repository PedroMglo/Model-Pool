"""Replay a known English API search corpus through bilingual instructions."""

import asyncio
import json
import sys
from collections import Counter
from unittest.mock import patch

import api_search as api
from check import HERE, digest, require
from context_migration import check_install
from horizon_trial import save
from math_titles import observe

from model_pool_mcp.qualification import seal

PROMPTS = {
    "pt": {
        "literal": "Localiza as ocorrências literais no código.",
        "embed": "Vetoriza os textos fornecidos.",
        "embed_code": "Calcula os embeddings de código para os exemplos.",
        "semantic": "Faz uma pesquisa semântica nos trechos fornecidos.",
        "rerank": "Ordena as passagens por relevância para a consulta.",
        "classify": "Classifica este texto pelas categorias fornecidas.",
    },
    "en": {
        "literal": "Find the literal matches in this code.",
        "embed": "Compute embeddings for these texts.",
        "embed_code": "Calculate code embeddings for these examples.",
        "semantic": "Run a semantic search in the supplied snippets.",
        "rerank": "Sort the passages by relevance to the query.",
        "classify": "Classify this text using the supplied categories.",
    },
}
ROOT = HERE.parent / "artifacts/benchmarks/v1"
WORK = ROOT / "apipair"
WHEEL = ROOT / "rebuilt-vectorbatch/model_pool_mcp-0.5.1-py3-none-any.whl"
SHA = "be2b847c4cb119b6513cd6fb6cc9de1b773fa75052eb95e01855ce6432d9e7ec"
PLAN = HERE / "api-pair-plan.json"
REPORT = HERE / "results/api-pair.json"
BASELINE = HERE / "results/api-search.json"


def plan():
    base = api.plan(*api.groups())
    prior = json.loads(api.PLAN.read_text())
    require(
        all(
            base[k] == v
            for k, v in prior.items()
            if k not in ("hardware", "engine", "helpers")
        ),
        "Population, policy or weights changed",
    )
    return {
        "base": base,
        "prior": digest(BASELINE),
        "wheel": SHA,
        "files": check_install(WHEEL, SHA),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "api_pair.py",
                "api-search-plan.json",
                "context_migration.py",
                "math_titles.py",
                "observation/sitecustomize.py",
                "horizon_trial.py",
            )
        },
        "prompts": PROMPTS,
        "method": "Replay only. Two independent MCP sessions, PT then EN. Full prior partition with English docs, same labels, roles, explicit retrieval modes and budgets. No target capability in request. Exact locations alone count as decisions. Score retrieval and package hints separately against source identity. For encoders score valid batches, not individual decisions. Compare against previous structured outcomes and between languages. Require identical bilingual result digests for parity. No promotion or language generalization.",
    }


class Spoken:
    """Adapt only the wire requests. Keep the existing evaluator and time limits."""

    def __init__(self, client, language, results):
        self.client, self.process = client, client.process
        self.language, self.results = language, results

    async def tool(self, method, *, request):
        (cap,) = request["capabilities"]
        policy = request["policy"]
        preview = method == "preview"
        out = await self.client.tool(
            "ask",
            instruction=PROMPTS[self.language][cap],
            inputs=request["inputs"],
            policy=policy,
            presentation="diagnostic",
            preview=preview,
        )
        if policy == api.POLICY:
            require(
                out["plan"]["language"] == self.language
                and out["plan"]["steps"] == [cap],
                "Unexpected plan",
            )
            if preview:
                require(
                    out["execution"]["models_loaded"]
                    == out["execution"]["generative_calls"]
                    == 0,
                    "Preview work",
                )
            else:
                ids = out["result_evidence"][cap]
                require(ids and set(ids) == {e["id"] for e in out["evidence"]}, "Trace")
                self.results.append([cap, seal(request["inputs"]), seal(out["result"])])
        return out


async def run(pin):
    require(json.loads(PLAN.read_text()) == pin, "Changed plan")
    invoke = api.invoke
    _, blocks = api.groups()
    arms = {}
    for lang in PROMPTS:
        results = []

        async def speak(client, cap, inputs, stats, audit, lang=lang, results=results):
            return await invoke(
                Spoken(client, lang, results), cap, inputs, stats, audit
            )

        events = WORK / (lang + ".events")
        require(not events.exists(), "Existing events")
        with observe(events), patch.object(api, "invoke", speak):
            data = await api.run(pin["base"], blocks)
        del data["receipt"]
        counters = Counter(events.read_text().splitlines())
        require(
            set(counters) == {"server", "started", "worker"}
            and counters["server"] == 1
            and counters["started"] == counters["worker"] + 1,
            "Unexpected event",
        )
        require(
            len(results) == sum(t["calls"] for t in data["resources"].values()),
            "Missing results",
        )
        arms[lang] = {
            **data,
            "events": dict(counters),
            "ordered_results": seal(results),
        }
        save(WORK / (lang + ".json"), arms[lang])
    require(plan() == pin, "Drift")
    save(
        REPORT,
        {
            "plan": digest(PLAN),
            "arms": arms,
            "parity": arms["pt"]["ordered_results"] == arms["en"]["ordered_results"],
            "promotion": False,
        },
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(run(plan()))
