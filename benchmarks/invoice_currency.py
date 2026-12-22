"""Paired replay, using only the original document currency as a request constraint."""

import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path

import invoice_trial as base
from check import HERE, digest, require
from isolation_probe import connect
from olm_review import cli
from wheel_inventory import peak

from model_pool_mcp.qualification import seal

PLAN = HERE / "invoice-currency-plan.json"
SOURCE = HERE / "results/invoice.json"


def receipt(rows):
    first = json.loads(SOURCE.read_text())
    pin = base.plan(rows)
    require(
        first["receipt"] == json.loads(base.PLAN.read_text())
        and all(first["receipt"][k] == v for k, v in pin.items() if k != "engine"),
        "Population drift",
    )
    return {
        **pin,
        "adapter": digest(Path(__file__)),
        "original": digest(SOURCE),
        "replay": "Known inputs. Pair the ordinary parser with an explicit document code. Rotate order by document. Repeat changes and critical control for each. Check the wrong expected code. CLI per currency and language on first occurrence. Require no lost correct answers, no accepted mutations and stable behavior without the option. Repeated numeric headers do not give independent support.",
    }


async def measure(client, inputs, lang):
    req = {"capabilities": ["invoice"], "inputs": inputs, "policy": base.POLICY}
    before = time.monotonic()
    out = await client.tool("analyze", request=req)
    elapsed = time.monotonic() - before
    require(elapsed < base.POLICY["max_seconds"], "Deadline")
    natural = await client.tool(
        "ask",
        inputs=inputs,
        instruction=base.PROMPTS[lang],
        policy=base.POLICY,
        presentation="diagnostic",
    )
    return out, natural, elapsed


async def run(rows, pin):
    start = time.monotonic()
    baseline = json.loads(SOURCE.read_text())["summary"]
    visits = set()
    stats = {
        k: {lang: Counter() for lang in base.LABELS} for k in ("original", "explicit")
    }
    events = {lang: Counter() for lang in base.LABELS}
    distinct = {lang: set() for lang in base.LABELS}
    controls = Counter()
    receipts = []
    longest = 0
    private = [str(HERE.parent), "private_header_31bd"]
    async with connect({}, private) as client:
        caps = await client.tool("capabilities")
        require("invoice_currency" in caps["contracts"]["invoice"], "Discovery")
        overhead = time.monotonic() - start
        for i, (path, _, currency, amounts) in enumerate(rows):
            t = time.monotonic()
            for lang in base.LABELS:
                text = base.render(lang, currency, amounts)
                correct = {}
                for arm in list(stats)[:: 1 if i % 2 == 0 else -1]:
                    counter = stats[arm][lang]
                    extra = {"invoice_currency": currency} if arm == "explicit" else {}
                    inputs = {"text": text, **extra}
                    req = {
                        "inputs": inputs,
                        "capabilities": ["invoice"],
                        "policy": base.POLICY,
                    }
                    pre = await client.tool("preview", request=req)
                    require(
                        pre["status"] == "preview"
                        and not pre["execution"]["steps"]
                        and pre["planning"].get("invoice_currency")
                        == extra.get("invoice_currency"),
                        "Preview",
                    )
                    main, other, seconds = await measure(client, inputs, lang)
                    tag = base.assess(main, currency, amounts, lang)
                    require(
                        tag == base.assess(other, currency, amounts, lang), "Parity"
                    )
                    require(not tag["accepted"] or tag["correct"], "Wrong acceptance")
                    if main.get("result"):
                        require(
                            main["result"].get("matched_currency")
                            == extra.get("invoice_currency"),
                            "Currency evidence",
                        )
                    counter["n"] += 1
                    counter["accepted"] += tag["accepted"]
                    counter["correct"] += tag["accepted"] and tag["correct"]
                    counter["partial_correct"] += (
                        tag["outcome"] == "partial" and tag["correct"]
                    )
                    counter["selected"] += tag["selected"]
                    counter["seconds"] += seconds
                    counter["parity"] += 1
                    correct[arm] = tag["accepted"] and tag["correct"]
                    receipts.append([seal(path), arm, lang, tag, seconds])
                    if arm == "explicit" and (lang, currency) not in visits:
                        visits.add((lang, currency))
                        response = await asyncio.to_thread(cli, req)
                        require(
                            all(k not in json.dumps(response) for k in private)
                            and base.assess(response, currency, amounts, lang) == tag,
                            "CLI",
                        )
                        controls["cli"] += 1
                    for changed in base.changes(lang, currency, amounts):
                        r = await client.tool(
                            "analyze",
                            request={**req, "inputs": {**extra, "text": changed}},
                        )
                        require(
                            not r.get("result")
                            and r["status"] != "ok"
                            and not r["execution"]["generative_calls"]
                            and not r["execution"]["models_loaded"],
                            "Mutation",
                        )
                        controls["mutations"] += 1
                    denied = await client.tool(
                        "analyze",
                        request={**req, "policy": {**base.POLICY, "risk": "critical"}},
                    )
                    require(
                        denied["status"] == "abstain"
                        and not denied.get("result")
                        and not denied["execution"]["steps"],
                        "Critical",
                    )
                    controls["critical"] += 1
                wrong = await client.tool(
                    "analyze",
                    request={
                        **req,
                        "inputs": {
                            "text": text,
                            "invoice_currency": "USD" if currency != "USD" else "EUR",
                        },
                    },
                )
                require(
                    not wrong.get("result")
                    and wrong["error"]["code"] == "currency_mismatch",
                    "Wrong code",
                )
                controls["wrong_code"] += 1
                events[lang]["recovered"] += (
                    correct["explicit"] and not correct["original"]
                )
                events[lang]["lost"] += correct["original"] and not correct["explicit"]
                if correct["explicit"]:
                    distinct[lang].add(seal([currency, amounts]))
            longest = max(longest, time.monotonic() - t)
        memory = peak(client)
    for lang in base.LABELS:
        for channel in ("ask", "analyze"):
            original = baseline[lang][channel]
            require(
                all(
                    original[k] == stats["original"][lang][k]
                    for k in ("selected", "accepted", "correct", "partial_correct", "n")
                ),
                "Unrequested change",
            )
        require(not events[lang]["lost"], "Lost accepted answer")
        events[lang]["unique_explicit_correct"] = len(distinct[lang])
    require(
        receipt(rows) == pin
        and longest + overhead < base.LIMIT
        and memory <= 1024 * base.POLICY["max_mib"],
        "Budget or drift",
    )
    return {
        "receipt": pin,
        "summary": stats,
        "changes": events,
        "controls": controls,
        "evidence": seal(receipts),
        "peak": memory,
        "max_case": longest + overhead,
    }


if __name__ == "__main__":
    action = sys.argv[1]
    require(action in ("plan", "run"), "Unknown action")
    rows = base.cases()
    pin = receipt(rows)
    if action == "run":
        require(pin == json.loads(PLAN.read_text()), "Plan")
    print(
        json.dumps(
            pin if action == "plan" else asyncio.run(run(rows, pin)),
            indent=2,
            allow_nan=False,
        )
    )
