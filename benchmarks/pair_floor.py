"""Capture the two cosines from public MCP replies without repeating either encoder."""

import asyncio
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import belebele as b
from belebele_score import score
from check import HERE, call, digest, require

ROOT = b.BASE / "floor"
VIEWS = ("partial", "disjoint")
MODE = "consensus"
NAMES = b.bitext.ENCODERS


async def query(client, home, left, right, arm=MODE):
    refs = []
    try:
        for i, col in enumerate((left, right)):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(b.grant(path, ttl=b.LIMIT)["file_ref"])
        req = {
            "request": {"capabilities": ["align"], "file_refs": refs, **b.config(arm)}
        }
        pre = await call(client, "preview", req)
        names = [arm] if arm in NAMES else NAMES
        require(
            pre["status"] == "preview"
            and not pre["execution"]["steps"]
            and [
                n["provider"]["id"]
                for n in pre["planning"]["graph"]
                if n["capability"] == "embed"
            ]
            == [name for name in names for _ in range(2)],
            "Preview",
        )
        start = time.monotonic()
        out = await call(client, "analyze", req)
        seconds = time.monotonic() - start
        require(str(home) not in json.dumps([out, pre]), "Private path")
        row = b.validate(out, left, right, arm, names)
        require(not row.get("error"), "Technical failure")
        evidence = sorted(
            [
                r["source"]["line"] - 1,
                r["target"]["line"] - 1,
                *(
                    [r["cosines"][name] for name in names]
                    if len(names) > 1
                    else [r["cosine"]]
                ),
            ]
            for r in out.get("result", {}).get("alignments", [])
        )
        require(
            [v[:2] for v in evidence] == row["links"]
            and all(-1 <= s <= 1 for v in evidence for s in v[2:]),
            "Evidence",
        )
        return {
            "evidence": evidence,
            "seconds": seconds,
            **{k: row[k] for k in ("peak", "steps", "loads")},
        }
    finally:
        for ref in refs:
            b.revoke(ref)


async def capture(part, engine):
    groups, rows = b.inventory()
    with b.bitext.store(NAMES) as home:
        require(b.fingerprint() == engine, "Engine")
        async with b.server() as (client, protocol):
            for i in range(part, b.BLOCKS, b.JOBS):
                original = b.read(b.WORK / f"{i}.json")
                require(protocol == original["protocol"], "Transport")
                cases = {}
                for view in VIEWS:
                    a, c = groups[i][view]
                    record = await query(
                        client,
                        home,
                        [rows["eng"][x] for x in a],
                        [rows["por"][x] for x in c],
                    )
                    prior = original["cases"][view][MODE]
                    require(
                        [e[:2] for e in record["evidence"]] == prior["links"]
                        and all(record[k] == prior[k] for k in ("loads", "steps")),
                        "Control drift",
                    )
                    cases[view] = record
                    print(
                        i,
                        view,
                        round(record["seconds"], 2),
                        file=sys.stderr,
                        flush=True,
                    )
                with (ROOT / f"{i}.json").open("x") as f:
                    json.dump(cases, f, allow_nan=False)
        require(b.fingerprint() == engine, "Engine")


def job(part, engine):
    asyncio.run(capture(part, engine))


def receipt():
    return {str(i): digest(ROOT / f"{i}.json") for i in range(b.BLOCKS)}


def run():
    pin = b.freeze()
    require(score() == b.read(HERE / "results/belebele.json"), "Control")
    ROOT.mkdir()
    with ProcessPoolExecutor(b.JOBS) as pool:
        list(pool.map(job, range(b.JOBS), [pin["engine"]] * b.JOBS))
    require(b.freeze() == pin, "Drift")
    with (ROOT / "seal").open("x") as f:
        json.dump(
            {
                "capture": digest(Path(__file__)),
                "engine": pin["engine"],
                "files": receipt(),
                "isolation": pin["isolation"],
                "pins": pin["pins"],
                "control": digest(HERE / "results/belebele.json"),
            },
            f,
        )


if __name__ == "__main__":
    run()
