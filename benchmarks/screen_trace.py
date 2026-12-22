"""Audit only the cost and status of OCR against the previously sealed frames."""

import asyncio
import json
import time
from collections import Counter

from check import HERE, LOCK, call, digest, require, server, verify
from disconnected_trial import network
from olm_review import cli
from screen_trial import BINS, DATA, DEST, PLAN, POLICY

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke


def baseline():
    old = json.loads((HERE / "results/screen.json").read_text())
    pin = json.loads((DEST / "seal").read_text())
    require(
        old["seal"] == digest(DEST / "seal")
        and pin["plan"] == old["plan"] == digest(PLAN)
        and pin["screens"] == digest(DEST / "screens"),
        "Baseline",
    )
    inputs = json.loads((DEST / "screens").read_text())
    plan = json.loads(PLAN.read_text())
    require(
        len(inputs) == BINS
        and seal([r["source"] for r in inputs]) == plan["frames"]
        and plan["policy"] == POLICY,
        "Frames",
    )
    ocr = verify_artifacts("tesseract-fast")
    require(ocr["status"] == "ok" and ocr["revision"] == plan["ocr"], "OCR revision")
    return inputs


def compare(prior, out):
    ex = out["execution"]
    require(
        ex["steps_used"] == 1
        and ex["models_loaded"] == 1
        and not ex["generative_calls"]
        and 0 < ex["peak_tree_rss_kib"] <= POLICY["max_mib"] * 1024,
        "Worker accounting",
    )
    if prior["status"] == "ok":
        require(
            out["status"] == "ok"
            and out.get("result_evidence")
            and prior["text"].strip()
            and out["result"]["pages"][0]["text"] == prior["text"]
            and not ex.get("no_matches"),
            "OCR changed",
        )
        return "unchanged"
    require(
        prior["code"] == "empty_result"
        and not prior["text"]
        and out["status"] == "abstain"
        and out["error"]["code"] == "empty_result"
        and not (
            out.get("result") or out.get("evidence") or out.get("result_evidence")
        ),
        "Missing clean refusal",
    )
    (record,) = ex["no_matches"]
    require(
        record["capability"] == "ocr"
        and record["model"] == "tesseract-fast"
        and record["revision"] == json.loads(PLAN.read_text())["ocr"]
        and record["peak_tree_rss_kib"] == ex["peak_tree_rss_kib"]
        and record["elapsed_ms"] >= 0
        and out["failure_trace"]["worker_errors"]
        == [{"capability": "ocr", "code": "empty_result"}],
        "Refusal trace",
    )
    return "measured_abstention"


async def run():
    verify()
    network()
    inputs = baseline()
    start = time.monotonic()
    engine = fingerprint()
    rows = []
    parity = Counter()
    seen = set()
    async with server() as (session, version):
        for i, prior in enumerate(inputs):
            path = DATA / f"frames/{i:03}.png"
            require(digest(path) == prior["source"], "Image drift")
            token = grant(path)["file_ref"]
            req = {
                "file_ref": token,
                "capabilities": ["ocr"],
                "inputs": {},
                "language": "en",
                "policy": POLICY,
            }
            try:
                preview = await call(session, "preview", {"request": req})
                require(
                    preview["status"] == "preview"
                    and not preview["execution"]["steps"],
                    "Preview",
                )
                t = time.monotonic()
                out = await call(session, "analyze", {"request": req})
                seconds = time.monotonic() - t
                require(token not in json.dumps(out), "Disclosure")
                kind = compare(prior, out)
                if kind not in seen:
                    other = await asyncio.to_thread(cli, req)
                    require(compare(prior, other) == kind, "CLI")
                    parity["cli"] += 1
                    for lang, q in (
                        ("pt", "Extrai o texto da imagem com OCR"),
                        ("en", "Extract text from the image with OCR"),
                    ):
                        other = await call(
                            session,
                            "ask",
                            {
                                "instruction": q,
                                "file_ref": token,
                                "inputs": {"ocr_language": "en"},
                                "presentation": "diagnostic",
                                "policy": POLICY,
                            },
                        )
                        if (
                            other["status"] == out["status"]
                            and other.get("result") == out.get("result")
                            and (other.get("error") or {}).get("code")
                            == (out.get("error") or {}).get("code")
                            and other["execution"]["models_loaded"] == 1
                        ):
                            parity[lang] += 1
                        else:
                            parity[lang + "_mismatch"] += 1
                    seen.add(kind)
            finally:
                revoke(token)
            denial = await call(session, "preview", {"request": req})
            require(
                denial.get("error", {}).get("code") == "invalid_reference"
                and token not in json.dumps(denial),
                "Revocation",
            )
            rows.append((kind, seconds, out["execution"]["peak_tree_rss_kib"]))
    require(engine == fingerprint(), "Engine drift")
    return {
        "protocol": LOCK,
        "version": version,
        "engine": engine,
        "adapter": digest(HERE / "screen_trace.py"),
        "baseline": digest(HERE / "results/screen.json"),
        "frames": BINS,
        "changes": dict(Counter(r[0] for r in rows)),
        "revoked": len(rows),
        "seconds": sum(r[1] for r in rows),
        "peak_kib": max(r[2] for r in rows),
        "parity": dict(parity),
        "wall": time.monotonic() - start,
        "scope": "Transport, cost and refusal regression only. Same frames as the prior screen diagnostic.",
    }


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), indent=2))
