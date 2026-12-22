"""M05. Does the unchanged SQuAD exit criterion locate relevant meeting turns?"""

import asyncio
import json
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import qmsum_rank as q
import qmsum_score as metrics
import squad_context as s
from check import HERE, LOCK, call, digest, require, verify
from paired import interval

from model_pool_mcp.retrieval import stop_policy

PLAN = HERE / "meeting-stop-plan.json"
ROOT = q.DATA / "stop"
POLICY = {**s.POLICY, "max_steps": 1}


def document(turns):
    lines, ranges = [], []
    for i, text in enumerate(turns):
        if i % q.BLOCK == 0:
            lines.append("")
        else:
            lines[-1] += " "
        start = len(lines[-1])
        part = " ".join(text.split())
        require(part, "Empty turn")
        lines[-1] += part
        ranges.append((len(lines), start, len(lines[-1])))
    return lines, ranges


def touched(hits, ranges):
    return {
        i
        for i, (line, a, b) in enumerate(ranges)
        if any(line == j and max(a, lo) < min(b, hi) for _, j, lo, hi in hits)
    }


def freeze(rows):
    verify()
    require(
        stop_policy() == s.read(HERE / "reading-stop-plan.json")["policy_stop"],
        "Policy drift",
    )
    return {
        "protocol": LOCK,
        "engine": s.fingerprint(),
        "network": s.network(),
        "policy": POLICY,
        "rule": stop_policy(),
        "source": digest(q.INDEX),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "meeting_stop.py",
                "qmsum_rank.py",
                "qmsum_score.py",
                "media_inventory.py",
                "squad_context.py",
                "paired.py",
                "check.py",
                "reading-stop-plan.json",
            )
        },
        "inputs": s.seal(rows),
        "meetings": len(rows),
        "queries": sum(len(r["questions"]) for r in rows),
        "scope": "M05 QMSum Product. Reuses all three splits of supplied transcripts. New transfer of the fixed SQuAD exit rule. No ASR, generated answers or specialist comparison.",
        "protocol_details": "Eight consecutive turns per line, whitespace collapsed. Native passage splitting. One preview and one analyze per question through offline MCP with empty model store and one step. Record only explicit lexical_margin exits as stops. Seal before joining labels.",
        "metrics": "Among stops count any overlap of three adjacent passages with a labelled turn as a generous necessary condition (target 98%). Also first passage, whole intervals by touched turns, coverage, errors and cluster intervals by connected participants. Partial turns count only if characters overlap. No promotion.",
    }


async def query(client, token, lines, text):
    req = {
        "language": "en",
        "capabilities": ["rerank"],
        "file_ref": token,
        "inputs": {
            "retrieval_mode": "cooperative",
            "retrieval_stop": "lexical_margin",
            "context_size": 3,
            "query": text,
        },
        "policy": POLICY,
    }
    pre = await call(client, "preview", {"request": req})
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps"]
        and pre["planning"]["retrieval_stop"] == stop_policy(),
        "Preview",
    )
    out = await call(client, "analyze", {"request": req})
    require(token not in json.dumps([pre, out]), "Reference disclosure")
    row = s.extract(out, lines)
    review = (out.get("result") or {}).get("lexical_review")
    stopped = bool(review and review["stop"])
    require(row["steps"] <= 1 and row["loads"] == 0, "Budget")
    if stopped:
        require(
            row["steps"] == 1
            and row["rank"][0][0] == review["winner"]
            and set(row["skipped"].values()) == {"lexical_margin"},
            "Stop",
        )
    return {**row, "stopped": stopped}


def receipt(rows):
    return {
        "plan": digest(PLAN),
        "files": {m["key"]: digest(ROOT / m["key"]) for m in rows},
    }


def save(path, data):
    with path.open("x") as f:
        json.dump(data, f, sort_keys=True, indent=2, allow_nan=False)
        f.write("\n")


async def run(rows, path):
    pin = s.read(PLAN)
    require(freeze(rows) == pin, "Plan")
    ROOT.mkdir()
    async with s.server() as (client, protocol):
        for i, m in enumerate(rows):
            lines, _ = document(m["turns"])
            path.write_text("\n".join(lines))
            token = s.grant(path, ttl=600)["file_ref"]
            try:
                results = [
                    await query(client, token, lines, text) for text in m["questions"]
                ]
            finally:
                s.revoke(token)
            save(ROOT / m["key"], {"queries": results, "protocol": protocol})
            if i % 20 == 0:
                print(i, file=sys.stderr, flush=True)
    require(freeze(rows) == pin, "Drift")
    save(ROOT / "seal", receipt(rows))


def summarize(rows):
    stops = [r for r in rows if r["stopped"]]
    return {
        "n": len(rows),
        "stops": len(stops),
        "coverage": len(stops) / len(rows),
        "errors": dict(Counter(r["error"] for r in rows if "error" in r)),
        "steps": sum(r["steps"] for r in rows),
        "loads": sum(r["loads"] for r in rows),
        "units": len({r["unit"] for r in stops}),
        "first": sum(r["first"] for r in stops),
        "context": sum(r["context"] for r in stops),
        "any_interval": sum(r["contained"] for r in stops),
        "precision": sum(r["context"] for r in stops) / len(stops) if stops else None,
        "interval": interval((r["unit"], r["context"], 1) for r in stops),
        "coverage_interval": interval((r["unit"], int(r["stopped"]), 1) for r in rows),
    }


def score(rows):
    plan = s.read(PLAN)
    require(
        freeze(rows) == plan and receipt(rows) == s.read(ROOT / "seal"), "Integrity"
    )
    cases = []
    units = {}
    for m, truth in zip(rows, q.exported(True), strict=True):
        require(m["key"] == truth["key"] and m["unit"] == truth["unit"], "Alignment")
        _, ranges = document(m["turns"])
        unit = units.setdefault(m["unit"], len(units))
        records = s.read(ROOT / m["key"])["queries"]
        for r, label, _ in zip(records, truth["labels"], m["questions"], strict=True):
            case = {
                "split": m["split"],
                "unit": unit,
                **{k: r[k] for k in ("stopped", "loads", "steps", "error") if k in r},
            }
            if r["stopped"]:
                windows = metrics.spans(label, len(ranges))
                first = metrics.compare(touched(r["rank"][:1], ranges), windows)
                ctx = metrics.compare(touched(r["context"], ranges), windows)
                case.update(
                    first=int(first["tp"] > 0),
                    context=int(ctx["tp"] > 0),
                    contained=int(ctx["contained"] > 0),
                )
            cases.append(case)
    require(len(cases) == plan["queries"], "Missing")
    totals = summarize(cases)
    return {
        "plan": digest(PLAN),
        "seal": digest(ROOT / "seal"),
        "all": totals,
        "threshold_met": (totals["precision"] or 0) >= 0.98,
        "splits": {
            k: summarize([r for r in cases if r["split"] == k])
            for k in ("train", "val", "test")
        },
        "cases": cases,
    }


if __name__ == "__main__":
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, MODEL_POOL_HOME=tmp, MODEL_POOL_CONSUMER="meeting-read"),
    ):
        rows = q.inputs()
        if sys.argv[1:] == ["plan"]:
            save(PLAN, freeze(rows))
        elif sys.argv[1:] == ["run"]:
            asyncio.run(run(rows, Path(tmp) / "source.txt"))
        elif sys.argv[1:] == ["score"]:
            print(json.dumps(score(rows), indent=2, allow_nan=False))
        else:
            raise ValueError("Action")
