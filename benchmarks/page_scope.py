"""Offline PDF addressing against Poppler, including wrong-page accepted answers."""

import asyncio
import json
import os
import re
import subprocess
import sys
import time
from collections import Counter
from contextlib import AsyncExitStack
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from wheel_inventory import command, refusal

import model_pool_mcp
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

WORK = HERE.parent / "artifacts/benchmarks/v1/pagelimits"
PLAN = HERE / "page-scope-plan.json"
SOURCES = {
    "bzip2": "bzip2-devel/manual.pdf",
    "hwloc": "hwloc/hwloc-a4.pdf",
    "padauk": "sil-padauk-fonts/documentation/Padauk-features.pdf",
}
SCAN = WORK.parent / "runtimecheck/fixtures/scanned.pdf"
VERSIONS = ("equationcheck", "pagelimits")
POLICY = {
    "max_steps": 4,
    "max_mib": 2048,
    "max_seconds": 60,
    "max_threads": 1,
    "exclude": ["ocr"],
}
PROMPTS = {
    "read_page": {"pt": "Lê a página {}", "en": "Read page {}"},
    "count_pages": {
        "pt": "Quantas páginas tem o documento?",
        "en": "How many pages are in the document?",
    },
}
ARMS = ("ask.pt", "analyze.en", "ask.en", "analyze.pt")


def wheel(key):
    return WORK.parent / ("rebuilt-" + key) / "model_pool_mcp-0.5.1-py3-none-any.whl"


def anchors(pages):
    """First unique ASCII word in each third of the non-cover pages."""
    for k in range(3):
        start = 1 + k * (len(pages) - 1) // 3
        stop = 1 + (k + 1) * (len(pages) - 1) // 3
        hit = next(
            (
                (i + 1, word)
                for i in range(start, stop)
                for word in re.findall(r"\b[A-Za-z]{6,}\b", pages[i])
                if sum(word in p for p in pages) == 1
            ),
            None,
        )
        require(hit is not None, "Missing anchor")
        yield hit


def reference(name):
    path = Path("/usr/share/doc") / SOURCES[name]

    def output(*args):
        return subprocess.check_output(
            [*args, path], env={**os.environ, "LC_ALL": "C"}, timeout=30
        ).decode()

    count = int(
        re.search(r"^Pages:\s+(\d+)", output("/usr/bin/pdfinfo"), re.MULTILINE)[1]
    )
    pages = (
        subprocess.check_output(
            ["/usr/bin/pdftotext", "-layout", "-enc", "UTF-8", path, "-"], timeout=30
        )
        .decode()
        .split("\f")
    )
    require(pages.pop() == "" and len(pages) == count, "Poppler coverage")
    return path, count, list(anchors(pages))


def pin():
    verify()
    files = {}
    for name, filename in SOURCES.items():
        path, count, words = reference(name)
        files[name] = {
            "file": filename,
            "sha256": digest(path),
            "pages": count,
            "anchors": {str(p): seal(w) for p, w in words},
        }
    ocr = verify_artifacts("tesseract-fast")
    require(ocr["status"] == "ok", "OCR")
    return {
        "protocol": LOCK,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "page_scope.py",
                "isolation_probe.py",
                "check.py",
                "disconnected_trial.py",
                "wheel_inventory.py",
                "observation/sitecustomize.py",
            )
        },
        "tools": {k: digest(Path("/usr/bin") / k) for k in ("pdfinfo", "pdftotext")},
        "wheels": {k: digest(wheel(k)) for k in VERSIONS},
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
        "files": files,
        "scan": digest(SCAN),
        "ocr": ocr,
        "policy": POLICY,
        "prompts": PROMPTS,
        "arms": list(ARMS),
        "scope": "Three public PDF manuals. Count pages and identify three non-cover pages per document by number, trace and a Poppler token exclusive to that page. Text fidelity beyond that token is not tested. No independent replicates across languages or interfaces.",
        "controls": "Baseline diagnostic after observing the addressing defect. Evaluate candidate on the same documents. No page field, no OCR in primary jobs. Cross-consumer denial, exclusion, revocation, CLI and empty bounded search. Also probe two whole-document overruns and a synthetic scan with OCR off/on. No promotion.",
    }


def assess(out, cap, total, page, word):
    ex = out["execution"]
    require(
        out["status"] == "ok"
        and ex["steps"] == [cap]
        and ex["steps_used"] == 1
        and ex["models_loaded"] == ex["generative_calls"] == 0,
        "Execution",
    )
    (ev,) = out["evidence"]
    require(
        ev["source"] == 0
        and ev["capability"] == cap
        and list(out["result_evidence"].values()) == [[ev["id"]]],
        "Trace",
    )
    result = out["result"]
    if cap == "count_pages":
        return result == {"pages": total}, None
    if isinstance(result["pages"], list):
        (row,) = result["pages"]
    else:
        require(
            result["pages"] == total and result["truncated"] is False,
            "Document coverage",
        )
        row = result
    actual = row["page"]
    require(ev["location"]["page"] == actual and row["text"].strip(), "Page evidence")
    return actual == page and word in row["text"], actual


async def review(main, peer, private, name, offset):
    path, total, words = reference(name)
    ref = grant(path, ttl=240)["file_ref"]
    private.extend([ref, str(path)])
    rows = []
    try:
        for i, (page, word) in enumerate([(None, None), *words]):
            cap = "read_page" if page else "count_pages"
            common = {"file_ref": ref, "inputs": {}, "policy": POLICY}
            req = dict(
                common, capabilities=[cap], prompt=PROMPTS[cap]["en"].format(page)
            )
            pre = await main.tool("preview", request=req)
            require(
                pre["status"] == "preview"
                and pre["planning"]["page"] == page
                and not pre["execution"]["steps"]
                and pre["planning"]["graph"][-1]["capability"] == cap,
                "Preview",
            )
            refusal(await peer.tool("analyze", request=req), "invalid_reference")
            refusal(
                await main.tool(
                    "analyze",
                    request=dict(req, policy=dict(POLICY, exclude=["ocr", cap])),
                ),
                "excluded",
            )
            for j in range(len(ARMS)):
                arm = ARMS[(i + j + offset) % len(ARMS)]
                channel, lang = arm.split(".")
                prompt = PROMPTS[cap][lang].format(page)
                tick = time.monotonic()
                if channel == "analyze":
                    out = await main.tool("analyze", request=dict(req, prompt=prompt))
                else:
                    out = await main.tool(
                        "ask", instruction=prompt, **common, presentation="diagnostic"
                    )
                elapsed = time.monotonic() - tick
                correct, actual = assess(out, cap, total, page, word)
                if arm == "analyze.en" and i < 2:
                    cli = command(req, private)
                    require(
                        assess(cli, cap, total, page, word) == (correct, actual)
                        and cli["result"] == out["result"],
                        "CLI",
                    )
                rows.append(
                    {
                        "doc": name,
                        "cap": cap,
                        "page": page,
                        "arm": arm,
                        "actual": actual,
                        "correct": correct,
                        "seconds": elapsed,
                        "rss": out["execution"]["peak_tree_rss_kib"],
                        "response": seal(out["result"]),
                    }
                )
        zero = await main.tool(
            "ask",
            instruction=f'Find "xyzzyzzzzzzz" on page {page}',
            **common,
            presentation="diagnostic",
        )
        require(
            zero["status"] == "ok"
            and zero["result"]
            == {"matches": [], "count": 0, "truncated": False, "case_sensitive": True}
            and zero["evidence"][0]["location"]["page"] == page
            and zero["execution"]["steps"] == ["read_page", "literal"]
            and zero["execution"]["models_loaded"]
            == zero["execution"]["generative_calls"]
            == 0,
            "Zero",
        )
        guard = None
        if total > 30:
            out = await main.tool(
                "ask",
                instruction='Find "xyzzyzzzzzzz"',
                **common,
                presentation="diagnostic",
            )
            ex = out["execution"]
            require(
                not out.get("result")
                and out["status"] in ("abstain", "clarify")
                and ex["models_loaded"] == ex["generative_calls"] == 0
                and set(ex["steps"]) == {"read_page"},
                "Whole search",
            )
            guard = [out["status"], len(ex["steps"])]
    finally:
        revoke(ref)
    refusal(await main.tool("analyze", request=req), "invalid_reference")
    return rows, guard


async def scan(main, private):
    ref = grant(SCAN, ttl=120)["file_ref"]
    private.append(ref)
    try:
        for allowed in (False, True):
            out = await main.tool(
                "ask",
                instruction="Lê a página 1",
                file_ref=ref,
                inputs={},
                policy=dict(POLICY, exclude=[] if allowed else ["ocr"]),
                presentation="diagnostic",
            )
            ex = out["execution"]
            require(
                ex["steps"] == ["read_page"]
                and ex["models_loaded"] == int(allowed)
                and not ex["generative_calls"],
                "OCR policy",
            )
            if allowed:
                require(
                    out["status"] == "ok"
                    and "MODEL POOL TEST" in out["result"]["pages"][0]["text"]
                    and out["evidence"][0]["provenance"]["components"]["ocr"]["id"]
                    == "tesseract-fast",
                    "OCR result",
                )
            else:
                require(
                    not out.get("result")
                    and out["error"]["code"] == "model_unavailable",
                    "OCR refusal",
                )
    finally:
        revoke(ref)


async def run(key):
    plan = pin()
    require(
        key in VERSIONS
        and json.loads(PLAN.read_bytes()) == plan
        and os.getenv("MODEL_POOL_CONSUMER") == "page-review",
        "Pin",
    )
    base = Path(model_pool_mcp.__file__).parent
    with ZipFile(wheel(key)) as package:
        members = [
            k
            for k in package.namelist()
            if k.startswith("model_pool_mcp/") and k.endswith((".py", ".json"))
        ]
        require(
            len(members) == 56
            and all(package.read(k) == (base.parent / k).read_bytes() for k in members),
            "Wheel",
        )
    initial = network()
    engine = fingerprint()
    work = WORK / key
    work.mkdir()
    events = work / "events"
    settings = {
        "PYTHONPATH": os.pathsep.join([str(HERE / "observation"), str(base.parent)]),
        "MODEL_POOL_TEST_EVENTS": str(events),
    }
    private = [str(HERE.parent), str(work)]
    rows = []
    guards = {}
    with (work / "logs").open("xb") as logs:
        async with AsyncExitStack() as stack:
            launch = asyncio.create_subprocess_exec

            async def logged(*args, **kwargs):
                return await launch(*args, stderr=logs, **kwargs)

            with patch.object(asyncio, "create_subprocess_exec", logged):
                main = await stack.enter_async_context(connect(settings, private))
                peer = await stack.enter_async_context(
                    connect(dict(settings, MODEL_POOL_CONSUMER="page-peer"), private)
                )
            for i, name in enumerate(SOURCES):
                batch, guard = await review(main, peer, private, name, i)
                rows.extend(batch)
                if guard:
                    guards[name] = guard
            await scan(main, private)
    log = (work / "logs").read_bytes()
    observed = Counter(events.read_text().splitlines())
    workers = len(rows) + len(SOURCES) + sum(v[1] for v in guards.values()) + 2
    require(
        log
        and not any(k.encode() in log for k in private)
        and observed == {"server": 2, "worker": workers, "started": workers + 2},
        "Observation",
    )
    require(pin() == plan and fingerprint() == engine and network() == initial, "Drift")
    return {
        "engine": engine,
        "wheel": plan["wheels"][key],
        "plan": digest(PLAN),
        "events": observed,
        "isolation": initial,
        "stderr_bytes": len(log),
        "preview": 12,
        "cli": 6,
        "denials": 27,
        "bounded_zero": 3,
        "scan_controls": 2,
        "guards": guards,
        "cases": rows,
    }


if __name__ == "__main__":
    action = sys.argv[1]
    print(json.dumps(pin() if action == "plan" else asyncio.run(run(action)), indent=2))
