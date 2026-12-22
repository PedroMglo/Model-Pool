"""Supplementary page visibility test. Keep annotations outside inference."""

import asyncio
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from ocw import BASE, MANIFEST, VIDEO, WORK
from olm_review import cli

from examples.screen_review import suggest
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

DATA = BASE / "slides"
PDF = DATA / "lecture.pdf"
PLAN = HERE / "screen-review-plan.json"
DEST = DATA / "review"
POLICY = {"max_seconds": 60, "max_mib": 2048, "max_threads": 1, "max_steps": 2}
N, BINS = 35, 87


def clocks(log, duration):
    pts = re.findall(r"n:\s*(\d+)\s+pts:\s*\d+\s+pts_time:([\d.]+)", log)
    require(
        len(pts) >= BINS and 30 * (BINS - 1) < duration <= 30 * BINS, "Missing frame"
    )
    result = []
    for i, (n, t) in enumerate(pts[:BINS]):
        target = (30 * i + min(duration, 30 * (i + 1))) / 2
        require(int(n) == i and -0.0001 <= float(t) - target <= 0.034, "Frame clock")
        result.append(float(t))
    return result


def speech():
    old = json.loads((HERE / "results/ocw.json").read_text())
    require(old["seal"] == digest(WORK / "seal"), "Speech receipt")
    pin = json.loads((WORK / "seal").read_text())
    require(
        pin["plan"] == digest(HERE / "ocw-plan.json")
        and old["receipt"]["manifest"] == digest(MANIFEST),
        "Speech plan",
    )
    bins = [""] * BINS
    clips = json.loads(MANIFEST.read_text())["clips"]
    require(len(clips) == 22, "Clips")
    for i, clip in enumerate(clips):
        path = WORK / f"{i}-adaptive.json"
        require(pin["hashes"][path.name] == digest(path), "Speech drift")
        row = json.loads(path.read_text())
        require(row["status"] == "ok" and row["result"], "Missing speech")
        for segment in row["result"]["transcribed"]:
            idx = int((clip["a"]["offset"] + segment["start"]) // 30)
            require(0 <= idx < BINS, "Audio clock")
            bins[idx] += " " + segment["text"]
    return bins


def plan():
    verify()
    network()
    require(os.environ["MODEL_POOL_CONSUMER"] == "lecture-review", "Consumer")
    require(digest(BASE / "lecture.mp4") == VIDEO, "Video")
    meta = json.loads(MANIFEST.read_text())
    frames = [digest(DATA / f"frames/{i:03}.png") for i in range(BINS)]
    times = clocks((DATA / "show.log").read_text(), meta["duration"])
    ocr = verify_artifacts("tesseract-fast")
    require(ocr["status"] == "ok", "Missing OCR")
    return {
        "protocol": LOCK,
        "interrupted": {
            "plan": digest(HERE / "screen-plan.json"),
            "log": "8c51f020fa908033d49d1b35e6ee765d94598a0998d13cd9ff3c39ddfce5beb3",
            "status": "Unscored. Missing peak memory in a non-success response. New diagnostic records unknown memory separately. No prior predictions carried over.",
        },
        "pdf": digest(PDF),
        "video": VIDEO,
        "frames": seal(frames),
        "times": seal(times),
        "annotations": digest(DATA / "labels.json"),
        "speech": seal(speech()),
        "previous": digest(HERE / "results/ocw.json"),
        "engine": fingerprint(),
        "ocr": ocr["revision"],
        "tools": {k: digest(Path(shutil.which(k))) for k in ("ffmpeg", "tesseract")},
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "screen_trial.py",
                "screen_score.py",
                "../examples/screen_review.py",
                "check.py",
                "olm_review.py",
                "ocw.py",
                "ocw_packets.py",
                "disconnected_trial.py",
            )
        },
        "policy": POLICY,
        "population": "One lecture. 35 pages, 87 successive 30 s bins including tail. First frame at or after midpoint. Single visual annotation before page matching, 0 for no visible slide. Topic, prior speech experiment and page order known to annotator. No independent qualification.",
        "inputs": "Read pages without OCR, OCR every frame in English. Adaptive speech from previously sealed clips, by segment start. No captions. No numbers, coordinates or order features. Revoke each grant. Audit CLI at boundaries plus PT/EN ask for page reading.",
        "methods": "BM25 screen, speech, positive RRF k=60, lexical margin, margin plus speech agreement for weak unique visual matches with two terms including one rare. Reject tied leaders. Shift speech forward one bin without wrap as negative control.",
        "metrics": "Correct visible page, wrong visible page, false claim without slide, abstention. Precision on suggestions, coverage and recall on visible frames. Compare paired changes against screen and margin. Diagnostic only, no retries or deployment.",
    }


async def extract(session, path, page, audit):
    cap = "read_page" if page else "ocr"
    token = grant(path)["file_ref"]
    settings = {**POLICY, "exclude": ["ocr"]} if page else POLICY
    req = {
        "file_ref": token,
        "language": "en",
        "capabilities": [cap],
        "inputs": {"page": page} if page else {},
        "policy": settings,
    }
    parity = {}
    try:
        preview = await call(session, "preview", {"request": req})
        require(
            preview["status"] == "preview" and not preview["execution"]["steps"],
            "Preview",
        )
        start = time.monotonic()
        out = await call(session, "analyze", {"request": req})
        duration = time.monotonic() - start
        ex = out["execution"]
        require(
            not ex["generative_calls"] and token not in json.dumps(out),
            "Generation or disclosure",
        )
        if page:
            require(ex["models_loaded"] == 0, "Model in native reading")
        text = ""
        if out["status"] == "ok":
            result = out["result"]
            require(
                ex["steps"] == [cap]
                and out.get("result_evidence")
                and ex["peak_tree_rss_kib"] <= 2048 * 1024,
                "Trace or budget",
            )
            if page:
                require(
                    result["page"] == page
                    and result["pages"] == N
                    and result["method"] == "pdfium_text",
                    "Page",
                )
                text = result["text"]
            else:
                (item,) = result["pages"]
                text = item["text"]
            require(text.strip() and not result.get("truncated"), "Empty or truncated")
        if audit:
            other = await asyncio.to_thread(cli, req)
            parity["cli"] = other["status"] == out["status"] and other.get(
                "result"
            ) == out.get("result")
            if page:
                for lang, q in (
                    ("pt", f"Lê a página {page}"),
                    ("en", f"Read page {page}"),
                ):
                    other = await call(
                        session,
                        "ask",
                        {"file_ref": token, "instruction": q, "policy": settings},
                    )
                    pages = (other.get("result") or {}).get("pages") or []
                    parity[lang] = bool(
                        text
                        and isinstance(pages, list)
                        and pages
                        and pages[0].get("page") == page
                        and pages[0].get("text") == text
                    )
    finally:
        revoke(token)
    denial = await call(session, "preview", {"request": req})
    require(
        denial.get("error", {}).get("code") == "invalid_reference"
        and token not in json.dumps(denial),
        "Revocation",
    )
    return {
        "text": text,
        "seconds": duration,
        "status": out["status"],
        "parity": parity,
        "code": (out.get("error") or {}).get("code"),
        "revoked": True,
        "peak_kib": ex.get("peak_tree_rss_kib"),
        "models": ex["models_loaded"],
        "traced": bool(out.get("result_evidence")),
        "source": digest(path),
        "page": page,
    }


def predictions(pages, screens, words):
    require(
        (len(pages), len(screens), len(words)) == (N, BINS, BINS), "Incomplete inputs"
    )
    rows = []
    for i, (screen, audio) in enumerate(zip(screens, words, strict=True)):
        row = suggest(pages, screen, audio)
        shifted = suggest(pages, screen, words[i - 1] if i else "")
        rows.append(
            {**row, **{k + "_shifted": shifted[k] for k in ("selective", "fusion")}}
        )
    return rows


def save(name, value):
    with (DEST / name).open("x") as f:
        json.dump(value, f, sort_keys=True, allow_nan=False)
    return digest(DEST / name)


async def run():
    require(plan() == json.loads(PLAN.read_text()), "Plan drift")
    DEST.mkdir()
    start = time.monotonic()
    pages, screens = [], []
    async with server() as (session, version):
        for i in range(1, N + 1):
            pages.append(await extract(session, PDF, i, i in (1, N)))
            save(f"page-{i}", pages[-1])
        for i in range(BINS):
            screens.append(
                await extract(
                    session, DATA / f"frames/{i:03}.png", None, i in (0, BINS - 1)
                )
            )
            save(f"frame-{i}", screens[-1])
    rows = predictions(
        [p["text"] for p in pages], [s["text"] for s in screens], speech()
    )
    require(plan() == json.loads(PLAN.read_text()), "End drift")
    print(
        save(
            "seal",
            {
                "plan": digest(PLAN),
                "version": version,
                "pages": save("pages", pages),
                "screens": save("screens", screens),
                "predictions": save("predictions", rows),
                "wall": time.monotonic() - start,
            },
        )
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        print(json.dumps(plan(), indent=2))
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    else:
        raise SystemExit("plan | run")
