"""Evaluate the frozen grouping rule on another vintage with a different layout."""

import asyncio
import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import bulletin
import page_capture as capture
import yearbook as study
import yearbook_groups as groups
import yearbook_score as score
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

POLICY = {**bulletin.POLICY, "exclude": ["ocr"]}
TABLES = {
    str(i): [h, 8] for i, h in enumerate([49, 49, 45, 45, 20, 20, 15, 15, 20, 6, 10], 1)
}
HEADER = re.compile(r"^\s*Table\s+([1-9]\d?)\s*[.:]", re.IGNORECASE)
PLAN = HERE / "yearbook-transfer-plan.json"
DATA = study.DATA
DEST = DATA / "prior"
PDF = DATA / "prior.pdf"
N = 12
MODES = ("native", "single", "wrapped")


def pin():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "yearbook", "Consumer")
    old = json.loads(study.PLAN.read_text())
    require(old["engine"] == fingerprint(), "Engine changed")
    return {
        "protocol": LOCK,
        "publisher": old["publisher"],
        "terms": old["terms"],
        "article": "https://www.bea.gov/news/2023/personal-income-and-outlays-june-2023",
        "pdf": "https://www.bea.gov/sites/default/files/2023-07/pi0623.pdf",
        "xlsx": "https://www.bea.gov/sites/default/files/2023-07/pi0623_0.xlsx",
        "files": {
            f"prior.{ext}": digest(DATA / f"prior.{ext}")
            for ext in ("html", "pdf", "xlsx")
        },
        "helpers": {
            k: digest(HERE / k)
            for k in (
                *study.HELPERS,
                "yearbook_groups.py",
                "yearbook_audit.py",
                "yearbook_transfer.py",
                "page_capture.py",
            )
        },
        "previous": digest(study.PLAN),
        "engine": fingerprint(),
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
        "isolation": network(),
        "policy": POLICY,
        "case_seconds": bulletin.LIMIT,
        "pages": N,
        "tables": TABLES,
        "modes": list(MODES),
        "primary": "wrapped",
        "scope": "One earlier release. Same publisher, 11 tables instead of 7. All numbered rows. Only layout and types checked. Unseen values. No OCR. Not C01.",
        "method": "Keep the original reader, extend identifiers to two digits in all arms. Reuse sealed native page text. Compare single-title baseline, additional complete uniquely sized groups with one line per row, then with up to two continuation lines. Score by exact numeric equality to XLSX after sealing. Count failures, coverage, precision and marginal recall. No promotion.",
        "budget": "One document including scoring. Preview and analyze page count once and each native page once without retries. Both grouping arms pay the same shared reads. No imputed costs.",
    }


def predictions(pages):
    with patch.object(study, "HEADER", HEADER):
        _, native = study.locate(pages, "native", TABLES)
        return {
            "native": native,
            **{
                name: {**native, **groups.augment(pages, TABLES, native, wrap=wrap)}
                for name, wrap in (("single", 0), ("wrapped", 2))
            },
        }


def read():
    pages = []
    hashes = {}
    for cap, number in [
        ("count_pages", 1),
        *(("read_page", i) for i in range(1, N + 1)),
    ]:
        file = DEST / f"{cap}-{number}.json"
        marker = file.with_suffix(".attempt")
        require(
            json.loads(marker.read_text())
            == {"file": digest(PDF), "pages": N, "policy": POLICY},
            "Attempt",
        )
        hashes[file.name] = digest(file)
        hashes[marker.name] = digest(marker)
        r = json.loads(file.read_text())
        require(r["page"] == number and r["capability"] == cap, "Capture drift")
        if cap == "count_pages":
            count = r
        else:
            pages.append({"page": number, "native": r})
    outputs = predictions(pages)
    proof = {
        "plan": digest(PLAN),
        "files": hashes,
        "predictions": {k: seal(sorted(v.items())) for k, v in outputs.items()},
    }
    return proof, [count] + [p["native"] for p in pages], outputs


async def run():
    require(pin() == json.loads(PLAN.read_text()), "Drift")
    start = time.monotonic()
    DEST.mkdir()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home),
    ):
        async with connect({}, [str(DATA), home]) as client:
            await capture.record(client, DEST, PDF, "count_pages", 1, N, POLICY)
            for page in range(1, N + 1):
                await capture.record(client, DEST, PDF, "read_page", page, N, POLICY)
                require(time.monotonic() - start < bulletin.LIMIT, "Budget")
    proof, _, _ = read()
    elapsed = time.monotonic() - start
    require(
        elapsed < bulletin.LIMIT and pin() == json.loads(PLAN.read_text()),
        "Drift or budget",
    )
    capture.save(DEST / "decisions", {"seconds": elapsed, "proof": proof})


def report():
    receipt = json.loads(PLAN.read_text())
    require(
        receipt["protocol"] == LOCK
        and all(digest(HERE / k) == v for k, v in receipt["helpers"].items())
        and all(digest(DATA / k) == v for k, v in receipt["files"].items()),
        "Receipt",
    )
    saved = json.loads((DEST / "decisions").read_text())
    proof, requests, outputs = read()
    require(proof == saved["proof"], "Seal")
    started = time.monotonic()
    with patch.dict(study.SOURCES, prior={"tables": TABLES}):
        labels = score.labels("prior")
    require(
        all(v is not None for v in labels.values())
        and all(o.keys() <= labels.keys() for o in outputs.values()),
        "Scope",
    )

    def evaluate(keys):
        raw = score.evaluate(
            keys, labels, {**study.methods(outputs["native"], {}), **outputs}
        )
        return {
            k: {f: v for f, v in raw["methods"][k].items() if f != "vs_complement"}
            for k in MODES
        }

    tables = {t: evaluate({p for p in labels if p[0] == t}) for t in TABLES}
    full = evaluate(set(labels))
    elapsed = saved["seconds"] + time.monotonic() - started
    require(elapsed <= receipt["case_seconds"], "Budget")
    return {
        "receipt": receipt,
        "decisions": digest(DEST / "decisions"),
        "proof": seal(proof),
        "predictions": proof["predictions"],
        "capture_seconds": saved["seconds"],
        "seconds": elapsed,
        "calls": [{k: v for k, v in row.items() if k != "text"} for row in requests],
        "eligible": len(labels),
        "tables": tables,
        "evaluation": full,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        print(json.dumps(pin(), indent=2, allow_nan=False))
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    elif sys.argv[1:] == ["score"]:
        print(json.dumps(report(), indent=2, allow_nan=False))
    else:
        raise SystemExit("plan | run | score")
