"""Re-read both language editions with both OCR languages. Diagnostic only."""

import asyncio
import json
import sys
import time
from collections import Counter
from pathlib import Path

import header_pair as t
import header_replay as prior
from check import HERE, digest, require
from horizon_trial import save
from isolation_probe import connect
from math_titles import observe

from examples.field_review import review, single_value
from model_pool_mcp.qualification import seal

ROOT = t.BASE / "headerconfirm"
PLAN = HERE / "header-confirm-plan.json"
REPORT = HERE / "results/header-confirm.json"
PIN = "f1d4219b74dc6730a9bb80fb184097a72b8cbfb9fb4841026a3cd448daa8a4c8"
RESULT = "4b7c8a7c2ba94757e520c1026b4685b0a285cda499b44246924f8a9346456ce1"


def images():
    require(digest(prior.PLAN) == PIN and digest(prior.REPORT) == RESULT, "Baseline")
    lock = json.loads(prior.REPORT.read_text())["lock"]
    rows = prior.ROOT / "results.json"
    require(digest(rows) == lock["predictions"], "Predictions")
    result = []
    for row in json.loads(rows.read_text()):
        i, lang, present, track = row["key"]
        if track == "image":
            path = prior.ROOT / f"{i}-{lang}-{int(present)}.png"
            require(digest(path) == row["input"], "Image")
            result.append([row["key"], path, row["input"]])
    require(len(result) == 124, "Scope")
    return result


def plan(items):
    parent = json.loads(prior.PLAN.read_text())
    spec = t.page.environment(prior.WHEEL, parent["worker_wheel"])
    require(
        all(parent[k] == v for k, v in spec.items())
        and all(digest(HERE / k) == v for k, v in parent["files"].items()),
        "Environment",
    )
    return {
        **spec,
        "prior": RESULT,
        "population": seal([[key, h] for key, _, h in items]),
        "consumer": digest(HERE.parent / "examples/field_review.py"),
        "adapter": digest(Path(__file__)),
        "case_seconds": 60,
        "policy": t.POLICY,
        "method": "Diagnostic only. Shared pair of observations per image, two calls of up to two steps within 60 seconds. Compare each single reading with exact agreement on one value with evidence. Alternate OCR order by source index. Prompts stay in document language. Count wrong and withheld separately. No automatic use, independent verification or inference of human review time.",
    }


async def run(items, pin):
    events = ROOT / "events"
    require(
        not events.exists() and json.loads(PLAN.read_text()) == pin,
        "Existing run or drift",
    )
    rows = []
    with observe(events):
        async with connect({}, [str(HERE.parent), "private_header_marker"]) as client:
            for key, path, h in items:
                async with asyncio.timeout(pin["case_seconds"]):
                    start = time.monotonic()
                    i, lang, _, _ = key
                    readings = {}

                    async def read(
                        ocr, key=key, lang=lang, path=path, readings=readings
                    ):
                        row = await t.page.query(
                            client,
                            t.PROMPTS[lang],
                            path,
                            {"ocr_language": ocr},
                            t.POLICY,
                            t.CASE,
                        )
                        row["key"] = key
                        readings[ocr] = row
                        return row["out"]

                    order = ("pt", "en") if i % 2 else ("en", "pt")
                    decision = await review(read, *order)
                    require(digest(path) == h, "Changed input")
                    rows.append(
                        {
                            "key": key,
                            "readings": readings,
                            "verdict": decision,
                            "wall": time.monotonic() - start,
                        }
                    )
                if len(rows) % 16 == 0:
                    print(len(rows), flush=True)
    counts = Counter(events.read_text().splitlines())
    require(
        counts == {"started": 249, "worker": 248, "server": 1}
        and plan(images()) == pin,
        "Observer",
    )
    save(ROOT / "predictions.json", rows)
    save(
        ROOT / "commit.json",
        {
            "events": counts,
            "plan": digest(PLAN),
            "predictions": digest(ROOT / "predictions.json"),
        },
    )


def score(items, pin):
    lock = json.loads((ROOT / "commit.json").read_text())
    require(
        lock["plan"] == digest(PLAN)
        and pin == json.loads(PLAN.read_text())
        and lock["predictions"] == digest(ROOT / "predictions.json"),
        "Seal",
    )
    keys = t.headers()
    rows = json.loads((ROOT / "predictions.json").read_text())
    previous = json.loads(prior.REPORT.read_text())["groups"]
    data = []
    for row, (key, _, _) in zip(rows, items, strict=True):
        require(row["key"] == key, "Order")
        i, lang, present, _ = key
        gold = keys[i][1]
        arms = {l: t.evaluate(r, gold) for l, r in row["readings"].items()}
        require(
            arms[lang]["outcome"]
            == previous[lang]["image"][2 * i + int(not present)]["outcome"],
            "Repeatability",
        )
        proposal = row["verdict"]["candidate"]
        a, b = [single_value(row["readings"][l]["out"]) for l in ("pt", "en")]
        require(proposal == (a if a == b else None), "Agreement")
        data.append(
            {
                "key": key,
                "arms": arms,
                "reason": row["verdict"]["reason"],
                "proposed": proposal is not None,
                "correct": present and proposal == gold,
                "wall": row["wall"],
            }
        )
    save(REPORT, {"lock": lock, "cases": data, "promotion": False})
    print(digest(REPORT))


if __name__ == "__main__":
    items = images()
    pin = plan(items)
    if sys.argv[1:] == ["pin"]:
        save(PLAN, pin)
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run(items, pin))
    else:
        require(sys.argv[1:] == ["score"], "Action")
        score(items, pin)
