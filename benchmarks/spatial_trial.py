"""Transfer PDF reading order on held-out releases, without passing references to MCP."""

import asyncio
import json
import os
import sys
import tempfile
import time
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import page_capture
import yearbook as study
import yearbook_groups as groups
import yearbook_score as score
import yearbook_transfer as previous
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

DATA = study.DATA.parent / "rows"
PLAN = HERE / "spatial-plan.json"
SOURCES = {
    "sep": {
        "article": "https://www.bea.gov/news/2022/personal-income-and-outlays-september-2022",
        "prefix": "https://www.bea.gov/sites/default/files/2022-10/pi0922",
        "pages": 12,
        "tables": previous.TABLES,
    },
    "aug": {
        "article": "https://www.bea.gov/news/2024/personal-income-and-outlays-august-2024",
        "prefix": "https://www.bea.gov/sites/default/files/2024-09/pi0824",
        "pages": 13,
        "tables": {**study.SOURCES["income"]["tables"], "8": [18, 67]},
    },
}
ORDERS = ("native", "rows")
MODES = ("wrapped", "native_sections", "rows", "conditional")
POLICY = previous.POLICY
LIMIT = study.bulletin.LIMIT


def pin():
    import openpyxl
    import pypdfium2 as pdf

    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "rows", "Consumer")
    old = json.loads(previous.PLAN.read_text())
    return {
        "protocol": LOCK,
        "publisher": old["publisher"],
        "terms": old["terms"],
        "sources": SOURCES,
        "files": {
            f"{k}.{ext}": digest(DATA / f"{k}.{ext}")
            for k in SOURCES
            for ext in ("html", "pdf", "xlsx")
        },
        "helpers": {k: digest(HERE / k) for k in [*old["helpers"], "spatial_trial.py"]},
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
        "xlsx": openpyxl.__version__,
        "pdfium": str(pdf.PDFIUM_INFO),
        "policy": POLICY,
        "case_seconds": LIMIT,
        "modes": list(MODES),
        "primary": "rows",
        "scope": "Two previous releases from the same publisher, prepared on sheet identifiers, numbers of rows, data types and widths only. Include every numbered row, including the 67-column table. No title-to-page map, OCR or reference values for inference. Not C01.",
        "method": "Compare previous single-title plus complete wrapped runs, same section parser on native and spatial order, and conditional escalation. Split on observed titles when multiple, use only unique rows with the expected width. Conditional requests rows only on multi-title pages that yielded no complete native groups. Decline conflicting row candidates. Compare hits by exact equality to XLSX numeric values after sealing all decisions. Also report accepted precision, coverage, recovered and lost vs previous, and vs identical parser on native.",
        "budget": "One document per case. One preview and analysis per order per page. Alternate order within document. CLI and PT/EN ask and negative control on first and last pages for rows. Include shared reads once within the case limit. Compute logical arm time from charged analyze calls only. No retries. Consumer-side selection is a simulation on the same calls, not an engine routing policy.",
    }


def sections(page, shapes, order):
    item = page[order]
    if item["status"] != "ok":
        return []
    lines = item["text"].splitlines()
    titles = [
        (i, m[1]) for i, line in enumerate(lines) if (m := previous.HEADER.match(line))
    ]
    out = []
    for j, (start, table) in enumerate(titles):
        if table not in shapes:
            continue
        stop = titles[j + 1][0] if j + 1 < len(titles) else len(lines)
        offset = start + 1
        for row, first, last, values in study.parse(lines[offset:stop], shapes[table]):
            out.append(
                (table, row, (page["page"], [first + offset, last + offset], values))
            )
    return out


def resolve(rows):
    by_row = defaultdict(list)
    for t, i, ref in rows:
        by_row[t, i].append(ref)
    return {
        (t, i, j): [(p, span, v)]
        for (t, i), refs in by_row.items()
        if len(refs) == 1
        for p, span, values in refs
        for j, v in enumerate(values, 1)
        if v is not None
    }


def predictions(pages, shapes):
    with patch.object(study, "HEADER", previous.HEADER):
        _, single = study.locate(pages, "native", shapes)
        extra = groups.augment(pages, shapes, single, wrap=2)
        old = {**single, **extra}
        split = {
            k: resolve([row for p in pages for row in sections(p, shapes, k)])
            for k in ORDERS
        }
        handled = {v[0][0] for v in extra.values()}
        escalate = [
            p["page"]
            for p in pages
            if p["page"] not in handled
            and sum(
                bool(previous.HEADER.match(s)) for s in p["native"]["text"].splitlines()
            )
            > 1
        ]
        proposed = resolve(
            [
                row
                for p in pages
                if p["page"] in escalate
                for row in sections(p, shapes, "rows")
            ]
        )
        ambiguous = {k[:2] for k in old.keys() & proposed.keys()}
        conditional = {
            k: v for k, v in {**old, **proposed}.items() if k[:2] not in ambiguous
        }
    return {
        "wrapped": old,
        "native_sections": split["native"],
        "rows": split["rows"],
        "conditional": conditional,
    }, escalate


async def call(client, folder, token, order, number, n):
    args = {
        "file_ref": token,
        "inputs": {"page": number, "page_order": order},
        "policy": POLICY,
    }
    req = {**args, "capabilities": ["read_page"], "language": "en"}
    dest = folder / f"{order}-{number}.json"
    page_capture.save(dest.with_suffix(".attempt"), {"page": number, "order": order})
    plan = await client.tool("preview", request=req)
    require(
        plan["status"] == "preview"
        and not plan["execution"]["steps"]
        and [node["capability"] for node in plan["planning"]["graph"]] == ["read_page"],
        "Plan",
    )
    begin = time.monotonic()
    out = await client.tool("analyze", request=req)
    elapsed = time.monotonic() - begin
    ex = out["execution"]
    require(
        token not in json.dumps(out)
        and ex["models_loaded"] == ex["generative_calls"] == 0,
        "Isolation",
    )
    r = out.get("result") or {}
    if out["status"] == "ok":
        require(
            ex["steps"] == ["read_page"]
            and r["page"] == number
            and r["pages"] == n
            and r["text"].strip()
            and not r["truncated"]
            and out.get("result_evidence")
            and 0 < ex["peak_tree_rss_kib"] <= 1024 * POLICY["max_mib"],
            "Read",
        )
        if order == "rows":
            require(
                r["method"] == "pdfium_rows"
                and out["evidence"][0]["provenance"]["page_order"] == "rows"
                and [r["text"][line["start"] : line["end"]] for line in r["rows"]]
                == r["text"].splitlines(),
                "Geometry",
            )
        else:
            require(r["method"] == "pdfium_text", "Native")
    else:
        require(not r, "Failed with partial value")
    page_capture.save(
        dest,
        {
            "page": number,
            "order": order,
            "status": out["status"],
            "error": (out.get("error") or {}).get("code"),
            "text": r.get("text", ""),
            "seconds": elapsed,
            "peak_kib": ex.get("peak_tree_rss_kib"),
            "geometry": seal(r["rows"]) if r.get("rows") else None,
            "traced": bool(out.get("result_evidence")),
        },
    )
    if order == "rows" and number in (1, n):
        other = await asyncio.to_thread(cli, req)
        ok = other["status"] == out["status"] and other.get("result") == out.get(
            "result"
        )
        checks = {"cli": ok}
        for lang, instruction in (
            ("pt", f"Lê a página {number}"),
            ("en", f"Read page {number}"),
        ):
            other = await client.tool("ask", instruction=instruction, **args)
            checks[lang] = other["status"] == out["status"] and (
                not r or (other.get("result") or {}).get("pages") == [r]
            )
        denied = await client.tool(
            "analyze", request={**req, "policy": {**POLICY, "exclude": ["read_page"]}}
        )
        checks["blocked"] = (
            denied["status"] != "ok"
            and not denied.get("result")
            and not denied["execution"]["steps"]
        )
        page_capture.save(folder / f"parity-{number}.json", checks)


def read(key):
    spec = SOURCES[key]
    folder = DATA / key
    files = {}

    def load(name):
        p = folder / name
        files[name] = digest(p)
        return json.loads(p.read_text())

    pages = []
    for n in range(1, spec["pages"] + 1):
        p = {"page": n}
        for order in ORDERS:
            item = load(f"{order}-{n}.json")
            require(
                load(f"{order}-{n}.attempt") == {"page": n, "order": order}
                and item["page"] == n
                and item["order"] == order,
                "Attempt",
            )
            p[order] = item
        pages.append(p)
    parity = [load(f"parity-{i}.json") for i in (1, spec["pages"])]
    outputs, requested = predictions(pages, spec["tables"])
    proof = {
        "plan": digest(PLAN),
        "files": files,
        "escalation": requested,
        "outputs": {k: seal(sorted(v.items())) for k, v in outputs.items()},
    }
    return proof, pages, outputs, parity


async def run(key):
    require(pin() == json.loads(PLAN.read_text()), "Drift")
    start = time.monotonic()
    n = SOURCES[key]["pages"]
    folder = DATA / key
    folder.mkdir()
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home),
    ):
        token = grant(DATA / f"{key}.pdf")["file_ref"]
        try:
            async with connect({}, [str(DATA), home]) as client:
                for i in range(1, n + 1):
                    for mode in ORDERS if i % 2 else reversed(ORDERS):
                        await call(client, folder, token, mode, i, n)
                        require(time.monotonic() - start < LIMIT, "Budget")
        finally:
            revoke(token)
    proof, _, _, _ = read(key)
    require(pin() == json.loads(PLAN.read_text()), "Drift")
    page_capture.save(
        folder / "seal", {"proof": proof, "seconds": time.monotonic() - start}
    )


def evaluate(keys, gold, outputs):
    hits = {
        m: {k for k in keys.intersection(row) if Decimal(row[k][0][2]) == gold[k]}
        for m, row in outputs.items()
    }
    result = {}
    for m, correct in hits.items():
        n = len(keys.intersection(outputs[m]))
        result[m] = {
            "accepted": n,
            "correct": len(correct),
            "wrong": n - len(correct),
            "precision": len(correct) / n if n else None,
            "coverage": n / len(keys),
            "recall": len(correct) / len(keys),
        }
        for base in ("wrapped", "native_sections"):
            result[m]["vs_" + base] = {
                "recovered": len(correct - hits[base]),
                "lost": len(hits[base] - correct),
                "shared_misses": len(keys - correct - hits[base]),
            }
    return result


def summarize(key, observed):
    proof, pages, outputs, parity = observed
    started = time.monotonic()
    with patch.multiple(study, DATA=DATA, SOURCES=SOURCES):
        gold = score.labels(key)
    require(
        all(v is not None for v in gold.values())
        and all(o.keys() <= gold.keys() for o in outputs.values()),
        "Scope",
    )
    tables = {
        t: evaluate({k for k in gold if k[0] == t}, gold, outputs)
        for t in SOURCES[key]["tables"]
    }
    result = evaluate(set(gold), gold, outputs)
    costs = {}
    for mode in MODES:
        calls = [p["rows" if mode == "rows" else "native"] for p in pages]
        if mode == "conditional":
            calls += [p["rows"] for p in pages if p["page"] in proof["escalation"]]
        costs[mode] = {
            "calls": len(calls),
            "seconds": sum(r["seconds"] for r in calls),
            "peak_kib": max((r["peak_kib"] or 0 for r in calls), default=None)
            if all(r["peak_kib"] for r in calls)
            else None,
            "traced": sum(r["traced"] for r in calls),
            "status": dict(Counter(r["status"] for r in calls)),
            "failures": [
                [p["page"], p["order"], p["error"]]
                for p in calls
                if p["status"] != "ok"
            ],
        }
    elapsed = (
        json.loads((DATA / key / "seal").read_text())["seconds"]
        + time.monotonic()
        - started
    )
    require(elapsed < LIMIT, "Budget")
    return {
        "seal": digest(DATA / key / "seal"),
        "predictions": proof["outputs"],
        "eligible": len(gold),
        "escalation": proof["escalation"],
        "parity": parity,
        "seconds": elapsed,
        "costs": costs,
        "tables": tables,
        "evaluation": result,
    }


def report():
    receipt = json.loads(PLAN.read_text())
    require(
        receipt["protocol"] == LOCK
        and receipt["sources"] == SOURCES
        and all(digest(HERE / k) == v for k, v in receipt["helpers"].items())
        and all(digest(DATA / k) == v for k, v in receipt["files"].items()),
        "Receipt",
    )
    observed = {k: read(k) for k in SOURCES}
    require(
        all(
            x[0] == json.loads((DATA / k / "seal").read_text())["proof"]
            for k, x in observed.items()
        ),
        "Seal",
    )
    return {
        "receipt": receipt,
        "results": {k: summarize(k, v) for k, v in observed.items()},
    }


if __name__ == "__main__":
    arg = sys.argv[1]
    if arg in SOURCES:
        asyncio.run(run(arg))
    elif arg == "plan":
        print(json.dumps(pin(), indent=2, allow_nan=False))
    elif arg == "score":
        print(json.dumps(report(), indent=2, allow_nan=False))
    else:
        raise SystemExit("plan | sep | aug | score")
