"""Blind paired invoice-number extraction with and without the requested field."""

import asyncio
import json
import re
import sys
from collections import Counter
from pathlib import Path
from zipfile import ZipFile

import invoice_trial as source
import page_pair as page
from check import HERE, digest, require
from horizon_trial import save
from isolation_probe import connect
from math_titles import observe

from model_pool_mcp.qualification import seal

POLICY = {"max_seconds": 20, "max_mib": 1024, "max_steps": 2, "max_threads": 1}
CASE = 60
FONT = Path("/usr/share/fonts/google-noto-vf/NotoSans[wght].ttf")
LABELS = {
    "pt": ["Número da fatura", "Fatura n.º"],
    "en": ["Invoice number", "Invoice No."],
}
PROMPTS = {"pt": "Qual é o número da fatura?", "en": "What is the invoice number?"}
BASE = page.BASE
ROOT = BASE / "headerpair"
PLAN = HERE / "header-pair-plan.json"
REPORT = HERE / "results/header-pair.json"
TRACKS = ("text", "image")
WHEEL = page.WHEEL
SHA = page.SHA


def headers():
    from defusedxml.ElementTree import fromstring

    result = []
    with ZipFile(source.ARCHIVE) as z:
        for path, kind, currency, amounts in source.cases():
            xml = fromstring(
                z.read(f"eInvoicing-EN16931-{source.REV}/" + path), forbid_dtd=True
            )
            field = "{*}ID" if kind == "ubl" else "{*}ExchangedDocument/{*}ID"
            identifier = source.single(xml.findall(field)).text
            require(
                re.fullmatch(r"[a-zA-Z0-9._/ -]{1,32}", identifier),
                "Invoice identifier",
            )
            result.append([kind, identifier, currency, amounts])
    require(len(result) == 31 and len({r[1] for r in result}) == 14, "Population")
    return result


def render(row, i, lang, present):
    _kind, identifier, currency, amounts = row
    label = LABELS[lang][i % 2]
    other = source.render(lang, currency, amounts)
    fields = ([f"{label}: {identifier}"] if present else []) + other.splitlines()
    return "\n".join(fields)


def draw(text, path):
    from PIL import Image, ImageDraw, ImageFont

    image = Image.new("RGB", (1500, 640), "white")
    canvas = ImageDraw.Draw(image)
    font = ImageFont.truetype(str(FONT), 42)
    for i, line in enumerate(text.splitlines()):
        canvas.text((75, 50 + 84 * i), line, fill="black", font=font)
    image.save(path)


def jobs(rows):
    for i, row in enumerate(rows):
        for lang in ("pt", "en") if i % 2 else ("en", "pt"):
            for present in (True, False):
                text = render(row, i, lang, present)
                for track in TRACKS:
                    yield [i, lang, present, track], text


def pin(rows):
    return {
        **page.environment(WHEEL, SHA),
        "dataset": source.SHA,
        "revision": source.REV,
        "license": "EUPL-1.2",
        "font": digest(FONT),
        "prompts": PROMPTS,
        "labels": LABELS,
        "requests": seal(list(jobs(rows))),
        "keys": seal(rows),
        "policy": POLICY,
        "case_seconds": CASE,
        "files": {k: digest(HERE / k) for k in ("header_pair.py", "invoice_trial.py")},
        "design": "All 31 EN 16931 invoice XML examples, 14 distinct identifiers. Synthetic text and PNG headers rendered with amount lines. Same prompts with the identifier line removed. Score exact single value for present targets and explicit abstention for missing targets. Any returned set counts as one decision and multiple fields count as wrong. Track proposals containing the target separately. Alternating label by sorted source index. Repeated inputs are not independent. Never promote.",
    }


async def run(rows, plan):
    require(plan == json.loads(PLAN.read_text()), "Plan")
    events = ROOT / "events"
    require(not events.exists(), "Existing predictions")
    results = []
    with observe(events):
        async with connect({}, [str(HERE.parent), "private_header_marker"]) as client:
            for key, text in jobs(rows):
                i, lang, present, track = key
                path = None
                data = {"text": text}
                if track == "image":
                    path = ROOT / f"{i}-{lang}-{int(present)}.png"
                    draw(text, path)
                    data = {"ocr_language": lang}
                async with asyncio.timeout(CASE):
                    response = await page.query(
                        client, PROMPTS[lang], path, data, POLICY, CASE
                    )
                results.append(
                    {
                        "key": key,
                        "input": digest(path) if path else seal(text),
                        **response,
                    }
                )
                if len(results) % 32 == 0:
                    print(len(results), flush=True)
    counts = Counter(events.read_text().splitlines())
    require(
        counts == {"started": 125, "server": 1, "worker": 124}
        and pin(headers()) == plan,
        "Calls or environment",
    )
    save(ROOT / "results.json", results)
    save(
        ROOT / "commit.json",
        {
            "events": dict(counts),
            "plan": digest(PLAN),
            "predictions": digest(ROOT / "results.json"),
        },
    )


def evaluate(row, identifier):
    i, lang, present, track = row["key"]
    image = track == "image"
    m = page.trace(row, lang, "fields", ["ocr", "fields"] if image else ["fields"])
    out = row["out"]
    ok = m["status"] == "ok"
    require(
        m["loads"] == int(image)
        and (
            ok
            or (
                m["status"] == "abstain"
                and not out.get("result")
                and out["error"]["code"] == "empty_result"
            )
        ),
        "Invalid status",
    )
    hits = out.get("result", {}).get("fields", [])
    require(
        bool(hits) == ok
        and all(
            f["line"] >= 1
            and f["page"] == (1 if image else None)
            and f["value"].strip()
            for f in hits
        ),
        "Location or empty result",
    )
    values = [f["value"] for f in hits]
    return {
        **m,
        "index": i,
        "present": present,
        "count": len(hits),
        "contains": present and identifier in values,
        "correct": present and values == [identifier],
        "outcome": seal(hits),
    }


def score(rows, plan):
    lock = json.loads((ROOT / "commit.json").read_text())
    require(
        lock["plan"] == digest(PLAN)
        and plan == json.loads(PLAN.read_text())
        and lock["predictions"] == digest(ROOT / "results.json"),
        "Seal",
    )
    data = json.loads((ROOT / "results.json").read_text())
    groups = {lang: {t: [] for t in TRACKS} for lang in PROMPTS}
    for r, (key, text) in zip(data, jobs(rows), strict=True):
        i, lang, present, track = key
        require(
            key == r["key"]
            and r["input"]
            == (
                digest(ROOT / f"{i}-{lang}-{int(present)}.png")
                if track == "image"
                else seal(text)
            ),
            "Identity",
        )
        groups[lang][track].append(evaluate(r, rows[i][1]))
    save(REPORT, {"lock": lock, "groups": groups, "promotion": False})
    print(digest(REPORT))


def main():
    rows = headers()
    plan = pin(rows)
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan)
    elif sys.argv[1:] == ["score"]:
        score(rows, plan)
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(run(rows, plan))


if __name__ == "__main__":
    main()
