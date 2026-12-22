"""EN 16931 example headers as paired PT/EN input. No attachments or identities."""

import asyncio
import json
import math
import os
import re
import sys
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path
from statistics import median
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from olm_review import cli
from wheel_inventory import peak

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/invoice"
ARCHIVE = ROOT / "examples.zip"
REV = "d0dea7300c2ad60d50af4a4f31e122fdbf7c0ed3"
SHA = "8959abf8e6b09aa026c41e1a800569babb3c46b02b533e7beb48d0efe84721d3"
PLAN = HERE / "invoice-plan.json"
LABELS = {
    "pt": ["Subtotal", "IVA", "Total da fatura", "Valor pago", "Total a pagar"],
    "en": ["Subtotal", "VAT", "Invoice total", "Amount paid", "Amount due"],
}
PROMPTS = {
    "pt": "Qual é o total da fatura e o valor a pagar?",
    "en": "What are the invoice total and amount due?",
}
POLICY = {"max_seconds": 20, "max_mib": 1024, "max_threads": 1, "max_steps": 1}
FIELDS = ("subtotal", "tax", "total", "paid", "due")
LIMIT = 240


def cents(text):
    require(
        re.fullmatch(r"[0-9]{1,12}(?:\.[0-9]{1,2})?", text) is not None, "Source amount"
    )
    return int(100 * Decimal(text))


def single(nodes):
    (row,) = nodes
    return row


def decode(root, syntax):
    if syntax == "ubl":
        require(
            root.tag
            == "{urn:oasis:names:specification:ubl:schema:xsd:Invoice-2}Invoice",
            "Invoice root",
        )
        currency = single(root.findall("{*}DocumentCurrencyCode")).text
        group = single(root.findall("{*}LegalMonetaryTotal"))
        taxes = root.findall("{*}TaxTotal/{*}TaxAmount")
        keys = (
            "TaxExclusiveAmount",
            "TaxInclusiveAmount",
            "PrepaidAmount",
            "PayableAmount",
        )
    else:
        require(
            root.tag
            == "{urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100}CrossIndustryInvoice",
            "Invoice root",
        )
        header = single(root.findall(".//{*}ApplicableHeaderTradeSettlement"))
        currency = single(header.findall("{*}InvoiceCurrencyCode")).text
        group = single(
            header.findall("{*}SpecifiedTradeSettlementHeaderMonetarySummation")
        )
        taxes = group.findall("{*}TaxTotalAmount")
        keys = (
            "TaxBasisTotalAmount",
            "GrandTotalAmount",
            "TotalPrepaidAmount",
            "DuePayableAmount",
        )
    require(re.fullmatch("[A-Z]{3}", currency), "Currency")
    amounts = []
    for key in keys:
        values = group.findall("{*}" + key)
        if key == keys[2] and not values:
            amounts.append(None)
            continue
        node = single(values)
        require(node.get("currencyID", currency) == currency, "Report currency")
        amounts.append(cents(node.text))
    same = [t for t in taxes if t.get("currencyID") == currency]
    amounts.insert(1, cents(single(same).text) if same else None)
    return currency, amounts


def cases():
    from defusedxml.ElementTree import fromstring

    require(digest(ARCHIVE) == SHA, "Release archive")
    prefix = f"eInvoicing-EN16931-{REV}/"
    result = []
    credit = 0
    with ZipFile(ARCHIVE) as z:
        for i in sorted(z.infolist(), key=lambda i: i.filename):
            if not i.filename.startswith(prefix):
                continue
            path = i.filename[len(prefix) :]
            if not re.fullmatch(r"(?:ubl|cii)/examples/[^/]+\.xml", path):
                continue
            require(i.file_size <= 3500000, "Example limit")
            raw = z.read(i)
            root = fromstring(raw, forbid_dtd=True)
            if (
                root.tag
                == "{urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2}CreditNote"
            ):
                credit += 1
                continue
            syntax = path.split("/")[0]
            currency, amounts = decode(root, syntax)
            result.append((path, syntax, currency, amounts))
    require(
        credit == 1 and Counter(r[1] for r in result) == {"ubl": 16, "cii": 15},
        "Population",
    )
    return result


def display(value):
    return f"{value // 100}.{value % 100:02d}"


def render(language, currency, amounts):
    lines = []
    for label, value in zip(LABELS[language], amounts, strict=True):
        if value is not None:
            number = display(value)
            if language == "pt":
                number = number.replace(".", ",")
            lines.append(f"{label}: {number} {currency}")
    return "\n".join(lines)


def consistent(amounts):
    base, tax, total, paid, due = amounts
    return (tax is None or base + tax == total) and total - (paid or 0) == due


def plan(rows):
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "invoice-trial", "Consumer")
    return {
        "protocol": LOCK,
        "dataset": SHA,
        "revision": REV,
        "source": f"https://github.com/ConnectingEurope/eInvoicing-EN16931/tree/{REV}",
        "license": "EUPL-1.2",
        "engine": fingerprint(),
        "isolation": network(),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "invoice_trial.py",
                "wheel_inventory.py",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "olm_review.py",
            )
        },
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
        "population": len(rows),
        "partition": seal(rows),
        "distinct_headers": len({seal(r[2:]) for r in rows}),
        "policy": POLICY,
        "case_seconds": LIMIT,
        "prompts": PROMPTS,
        "labels": LABELS,
        "scope": "Development. ConnectingEurope validation-1.3.17 UBL and CII examples. All 31 invoice documents, omit one credit note. Report duplicates. Same numeric headers in both languages and both channels. Known structures, no OCR, XML support or standards compliance claim.",
        "method": "The consumer maps tax exclusive amount after adjustments, tax in document currency, total including tax, advance and balance. Preserve missing fields. No customer data. Compare output to integer cents and field locations. Full acceptance requires both reconciliations, tax explicitly printed. Missing tax can only be partial or declined. Reject unaccounted differences rather than inferring extra payments. One-cent changes to total and balance, mixed currencies, duplicate totals and a critical request as controls. Never infer payment or tax advice.",
    }


def assess(out, currency, amounts, language):
    execution = out["execution"]
    require(
        not execution["models_loaded"] and not execution["generative_calls"],
        "Unexpected model",
    )
    result = out.get("result")
    if out["status"] not in ("ok", "partial"):
        require(not result and out.get("failure_trace"), "Missing failure trace")
        trace = out["failure_trace"]
        return {
            "outcome": trace["code"],
            "accepted": False,
            "correct": False,
            "selected": trace["charged_steps"] == ["invoice"],
        }
    require(out["result_evidence"]["invoice"] and result, "Empty invoice")
    expected = [
        (k, label, v)
        for k, label, v in zip(FIELDS, LABELS[language], amounts, strict=True)
        if v is not None
    ]
    evidence = result["evidence"]
    match = set(evidence) == {k for k, _, _ in expected} and all(
        evidence[k] == {"page": None, "line": i, "label": label, "amount": display(v)}
        for i, (k, label, v) in enumerate(expected, 1)
    )
    complete = amounts[1] is not None
    valid = (
        consistent(amounts)
        and match
        and result["currency"] == currency
        and result["total"] == display(amounts[2])
        and result["amount_due"] == display(amounts[4])
        and result["arithmetic_checked"] is complete
        and (out["status"] == "ok") == complete
        and set(result["checks"])
        == (
            {"subtotal_to_total", "total_to_balance"}
            if complete
            else {"total_to_balance"}
        )
    )
    return {
        "outcome": out["status"],
        "accepted": out["status"] == "ok",
        "correct": valid,
        "selected": execution["steps"] == ["invoice"],
    }


def changes(language, currency, amounts):
    for index in (2, 4):
        other = amounts.copy()
        other[index] += 1
        yield render(language, currency, other)
    text = render(language, currency, amounts)
    yield text.replace(currency, "USD" if currency != "USD" else "EUR", 1)
    yield (
        text
        + "\n"
        + LABELS[language][2]
        + ": "
        + display(amounts[2] + 1)
        + " "
        + currency
    )


async def run(rows, pin):
    start = time.monotonic()
    stats = {lang: {"ask": [], "analyze": []} for lang in LABELS}
    controls = Counter()
    longest = 0
    private = [str(HERE.parent), "private_invoice_test_837"]
    async with connect({}, private) as client:
        overhead = time.monotonic() - start
        for i, (path, _, currency, amounts) in enumerate(rows):
            t = time.monotonic()
            for lang in LABELS:
                args = {
                    "inputs": {"text": render(lang, currency, amounts)},
                    "policy": POLICY,
                }
                req = {**args, "capabilities": ["invoice"]}
                pre = await client.tool("preview", request=req)
                require(
                    pre["status"] == "preview" and not pre["execution"]["steps"],
                    "Preview",
                )
                for channel in ("ask", "analyze") if i % 2 else ("analyze", "ask"):
                    before = time.monotonic()
                    out = (
                        await client.tool(
                            channel,
                            **args,
                            instruction=PROMPTS[lang],
                            presentation="diagnostic",
                        )
                        if channel == "ask"
                        else await client.tool(channel, request=req)
                    )
                    seconds = time.monotonic() - before
                    require(seconds < POLICY["max_seconds"], "Timeout")
                    result = assess(out, currency, amounts, lang)
                    stats[lang][channel].append(
                        {
                            **result,
                            "seconds": seconds,
                            "currency": currency,
                            "id": seal(path),
                        }
                    )
                controls["parity"] += all(
                    stats[lang]["ask"][-1][k] == stats[lang]["analyze"][-1][k]
                    for k in ("accepted", "correct", "outcome", "selected")
                )
                if i % 10 == 0:
                    other = await asyncio.to_thread(cli, req)
                    require(
                        all(s not in json.dumps(other) for s in private),
                        "CLI disclosure",
                    )
                    controls["cli"] += assess(other, currency, amounts, lang) == result
                for variant, text in enumerate(changes(lang, currency, amounts)):
                    denied = await client.tool(
                        "analyze", request={**req, "inputs": {"text": text}}
                    )
                    controls["mutations"] += 1
                    require(
                        not denied["execution"]["models_loaded"]
                        and not denied["execution"]["generative_calls"],
                        "Unexpected model on perturbation",
                    )
                    controls[
                        f"variant_{variant}_"
                        + (denied.get("error") or {}).get("code", denied["status"])
                    ] += 1
                    controls["unsafe"] += int(
                        bool(denied.get("result")) or denied["status"] == "ok"
                    )
                no = await client.tool(
                    "analyze", request={**req, "policy": {**POLICY, "risk": "critical"}}
                )
                controls["critical"] += int(
                    no["status"] == "abstain"
                    and not no.get("result")
                    and not no["execution"]["steps"]
                )
            longest = max(longest, time.monotonic() - t)
        memory = peak(client)
    require(
        0 < memory <= POLICY["max_mib"] * 1024
        and longest + overhead < LIMIT
        and plan(rows) == pin,
        "Drift",
    )
    summary = {}
    for lang, channels in stats.items():
        summary[lang] = {}
        for channel, results in channels.items():
            times = sorted(r["seconds"] for r in results)
            summary[lang][channel] = {
                "n": len(results),
                "traced": len(results),
                "evidence": seal(results),
                "selected": sum(r["selected"] for r in results),
                "accepted": sum(r["accepted"] for r in results),
                "correct": sum(r["accepted"] and r["correct"] for r in results),
                "partial_correct": sum(
                    r["outcome"] == "partial" and r["correct"] for r in results
                ),
                "outcomes": Counter(r["outcome"] for r in results),
                "by_currency": {
                    c: dict(
                        Counter(r["outcome"] for r in results if r["currency"] == c)
                    )
                    for c in sorted({r["currency"] for r in results})
                },
                "p50": median(times),
                "p95": times[math.ceil(0.95 * len(times)) - 1],
                "max": max(times),
                "seconds": sum(times),
            }
    return {
        "receipt": pin,
        "controls": controls,
        "peak": memory,
        "max_case": longest + overhead,
        "summary": summary,
    }


if __name__ == "__main__":
    action = sys.argv[1]
    require(action in ("plan", "run"), "Action")
    rows = cases()
    pin = plan(rows)
    if action == "run":
        require(pin == json.loads(PLAN.read_text()), "Plan")
    print(
        json.dumps(
            pin if action == "plan" else asyncio.run(run(rows, pin)),
            indent=2,
            allow_nan=False,
        )
    )
