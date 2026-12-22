"""Post-hoc control of the language-dependent NLI template, no promotion."""

import asyncio
import json
import sys
from collections import Counter
from unittest.mock import patch

import api_pair as pair
import api_search as api
from check import HERE, digest, require
from horizon_trial import save
from math_titles import observe

from model_pool_mcp.qualification import seal


async def run(stage):
    pin = pair.plan()
    expected = json.loads(pair.PLAN.read_text())
    if stage == "after":
        expected["base"]["engine"] = pin["base"]["engine"]
        expected["wheel"] = pin["wheel"]
    require(pin == expected, "Changed environment")
    events = pair.WORK / f"languages-{stage}.events"
    require(not events.exists(), "Existing log")
    _, blocks = api.groups()
    comparisons = []
    preview_errors = Counter()
    result_errors = Counter()
    templates = Counter()
    with observe(events):
        async with api.connect({}, [str(HERE.parent)]) as client:
            for block in blocks:
                for index, (package, _, text, _) in enumerate(
                    sorted(block, key=lambda row: seal(row[2]))
                ):
                    inputs = {"text": text, "labels": list(api.LABELS.values())}
                    answers = {}
                    for lang in ("en", "pt") if index % 2 else ("pt", "en"):
                        args = {"inputs": inputs, "policy": api.POLICY}
                        request = {
                            "capabilities": ["classify"],
                            "language": lang,
                            **args,
                        }
                        prompt = {
                            "instruction": pair.PROMPTS[lang]["classify"],
                            "presentation": "diagnostic",
                            **args,
                        }
                        pre = await client.tool("preview", request=request)
                        spoken = await client.tool("ask", preview=True, **prompt)
                        for preview in (pre, spoken):
                            require(
                                preview["status"] == "preview"
                                and not preview["execution"]["steps"]
                                and spoken["plan"]["language"] == lang,
                                "Preview",
                            )
                        if pre["planning"]["language"] != lang:
                            preview_errors[lang] += 1
                        modes = ("ask", "analyze") if index % 2 else ("analyze", "ask")
                        for mode in modes if stage == "after" else ("analyze",):
                            out = await client.tool(
                                mode,
                                **(prompt if mode == "ask" else {"request": request}),
                            )
                            ex = out["execution"]
                            require(
                                out["status"] == "ok"
                                and out["result_evidence"]["classify"]
                                and ex["models_loaded"] == 1
                                and ex["steps"] == ["classify"]
                                and not ex["generative_calls"]
                                and 0
                                < ex["peak_tree_rss_kib"]
                                <= 1024 * api.POLICY["max_mib"],
                                "Trace",
                            )
                            if (
                                mode == "analyze"
                                and out["planning"]["language"] != lang
                            ):
                                result_errors[lang] += 1
                            if stage == "after":
                                origins = [
                                    e
                                    for e in out["evidence"]
                                    if e["capability"] == "classify"
                                ]
                                require(
                                    len(origins) == 1
                                    and origins[0]["location"]
                                    == {"template_language": lang, "alternatives": 2},
                                    "Template provenance",
                                )
                                templates[lang] += 1
                            result = out["result"]
                            labels = result["labels"]
                            require(
                                sorted(x["label"] for x in labels)
                                == sorted(api.LABELS.values()),
                                "Labels",
                            )
                            winner = api.leader([x["score"] for x in labels])
                            answers[lang + "_" + mode] = [
                                seal(result),
                                winner is not None
                                and labels[winner]["label"] == api.LABELS[package],
                            ]
                    comparisons.append(answers)
                print("Block complete", flush=True)
    counts = Counter(events.read_text().splitlines())
    workers = 128 if stage == "after" else 64
    require(
        len(comparisons) == 32
        and counts == {"started": workers + 1, "server": 1, "worker": workers}
        and pin == pair.plan(),
        "Scope or events",
    )
    save(
        HERE / f"results/api-language-{stage}.json",
        {
            "method": "Post-hoc. All 32 English docstrings. Alternate order within blocks, use explicit language in analyze, infer it from instruction in ask. Compare identical result digests within language and changes in package accuracy across languages. No independent observations or promotion.",
            "adapter": digest(HERE / "api_language.py"),
            "plan": digest(pair.PLAN),
            "events": dict(counts),
            "wheel": pin["wheel"],
            "engine": pin["base"]["engine"],
            "preview_language_errors": dict(preview_errors),
            "result_language_errors": dict(result_errors),
            "verified_templates": dict(templates),
            "cases": comparisons,
            "identical_by_language": {
                lang: sum(r[lang + "_ask"] == r[lang + "_analyze"] for r in comparisons)
                for lang in pair.PROMPTS
            }
            if stage == "after"
            else None,
            "changed_scores": sum(
                r["pt_analyze"][0] != r["en_analyze"][0] for r in comparisons
            ),
            "changed_hits": sum(
                r["pt_analyze"][1] != r["en_analyze"][1] for r in comparisons
            ),
            "correct": {k: sum(r[k][1] for r in comparisons) for k in comparisons[0]},
            "promotion": False,
        },
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["before"]:
        asyncio.run(run("before"))
    else:
        require(sys.argv[1:] == ["after"], "Action")
        wheel = pair.ROOT / "rebuilt-planlang" / pair.WHEEL.name
        sha = json.loads((HERE / "results/offline-planlang.json").read_text())[
            "installation"
        ]["candidate"]["wheel"]
        with patch.multiple(pair, WHEEL=wheel, SHA=sha):
            asyncio.run(run("after"))
