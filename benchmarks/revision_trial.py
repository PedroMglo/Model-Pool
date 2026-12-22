"""Pre-register two complete release audits using the unchanged IANA MCP client."""

import asyncio
import json
import os
import sys
from pathlib import Path
from unittest.mock import patch

import zone_review as zone
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from zone_replay import apply

from examples.revision_audit import combine, sections
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal

BASE = HERE.parent / "artifacts/benchmarks/v1"
WORK = BASE / "revision"
PLAN = HERE / "revision-plan.json"
VERSION = "naturalview"
OLD = Path("/usr/share/texlive/texmf-dist/tex/generic/unicode-data")
NEW = Path("/usr/share/unicode/ucd")
MIME = Path("/usr/share/mime")
SOURCES = {
    "unicode-ucd": {
        "versions": [
            "texlive-unicode-data-svn76413-11.fc44",
            "unicode-ucd-18.0.0-2.fc44",
        ],
        "query": "0041",
        "input": "All shared TXT basenames from the two packages, including subdirectories in the latter. © Unicode, Inc. UCD license and TeX Live package notice copied to private work directory.",
    },
    "shared-mime-info": {
        "versions": ["shared-mime-info-2.4-3.fc44"],
        "query": "text/plain",
        "input": "Entire globs and globs2 as locally generated. These are simultaneous legacy and weighted representations, not chronological releases. GPL-2.0-or-later package notice retained locally.",
    },
}
CODE = [
    "revision_trial.py",
    "zone_review.py",
    "zone_replay.py",
    "check.py",
    "disconnected_trial.py",
    "wheel_inventory.py",
    "isolation_probe.py",
    "observation/sitecustomize.py",
    "../examples/revision_audit.py",
]
WHEEL = "af2c60c4d45c02012bc9a27592b5fa49df712066688eff406d395fbaf92bfa67"


def save(path, data):
    with path.open("x") as f:
        print(json.dumps(data, indent=2, sort_keys=True, allow_nan=False), file=f)


def sources(group):
    if group == "unicode-ucd":
        for path in sorted(OLD.glob("*.txt")):
            matches = list(NEW.rglob(path.name))
            if matches:
                (target,) = matches
                yield path.stem, path, target
    else:
        require(group == "shared-mime-info", "Unknown source")
        yield "globs", MIME / "globs", MIME / "globs2"


def corpus(group):
    files = {}
    jobs = []
    for name, before, after in sources(group):
        pair = [p.read_bytes().decode("utf8") for p in (before, after)]
        parts = sections(*pair)
        require(
            all(
                "".join(part[k] for part in parts) == text
                for k, text in enumerate(pair)
            ),
            "Partition",
        )
        keys = []
        for i, (left, right) in enumerate(parts):
            key = f"{name}-{i}"
            keys.append(key)
            jobs.append((key, left, right, SOURCES[group]["query"]))
        files[name] = {
            "digests": [digest(p) for p in (before, after)],
            "parts": keys,
            "bytes": [p.stat().st_size for p in (before, after)],
        }
    require(len(files) == (13 if group == "unicode-ucd" else 1), "Source inventory")
    return files, jobs


def pin():
    verify()
    require(digest(zone.wheel(VERSION)) == WHEEL, "Wheel")
    return {
        "protocol": LOCK,
        "helpers": {k: digest(HERE / k) for k in CODE},
        "licenses": {
            k: digest(WORK / k) for k in ("LPPL", "UNICODE-LICENSE", "MIME-COPYING")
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
        "wheels": {VERSION: WHEEL},
        "engine": fingerprint(),
        "network": network(),
        "policy": zone.POLICY,
        "limits": "PT and EN timings include preview. Diagnostic only: removal of final LF must preserve ordinary last lines, but removes one blank line when the input ends in two LF. Preserve the old scorer's unadjusted no-change verdict alongside the independent replay. Each successful answer must reproduce all fields in the original deterministic validator. A policy violation stops the run.",
        "case_seconds": 120,
        "prompts": zone.PROMPTS,
        "sources": {
            group: {**meta, "files": files, "cases": {r[0]: seal(r) for r in jobs}}
            for group, meta in SOURCES.items()
            for files, jobs in [corpus(group)]
        },
        "design": "Supplemental transfer of all three native text tasks with the existing IANA prompts, same policy and unmodified wheel. One source per study group, no tuning. Count and case-sensitive search the new file, compare old to new. One exact verdict per request and part. Include true zero counts verified from source. Treat LF removal as diagnostic only. Require >=95% selection, >=98% precision, full provenance, CLI parity on first part per source and no work on rejected requests. Also require exact recovery of both full line sequences and all totals and offsets after external composition. Overlapping language and route repetitions never increase independent support. No promotion or minimum edit distance claim.",
    }


class Checked:
    def __init__(self, client):
        self.client = client
        self.process = client.process
        self.checks = []

    async def tool(self, name, **args):
        if name != "ask":
            return await self.client.tool(name, **args)
        prompt = args["instruction"]
        cap, lang = next(
            (k, l)
            for k, v in zone.PROMPTS.items()
            for l, p in zip(("pt", "en"), v, strict=True)
            if prompt.startswith(p.split("{}")[0])
        )
        pre = await self.client.tool(name, preview=True, **args)
        out = await self.client.tool(name, **args)
        require(
            pre["status"] == "preview"
            and not any(
                pre["execution"][f]
                for f in ("steps", "models_loaded", "generative_calls")
            ),
            "Preview",
        )
        self.checks.append(
            [
                cap,
                lang,
                all(s["plan"]["steps"] == [cap] for s in (pre, out)),
                all(s["plan"]["language"] == lang for s in (pre, out)),
                seal(out["evidence"]),
            ]
        )
        return out


async def run(group):
    parent = WORK / group
    parent.mkdir()
    _files, jobs = corpus(group)
    original = zone.review

    async def review(main, peer, work, private, case, offset):
        observed = Checked(main)
        stats = await original(observed, peer, work, private, case, offset)
        stats["checks"] = observed.checks
        print(offset, case[0], flush=True)
        return stats

    with patch.multiple(
        zone,
        WORK=parent,
        PLAN=PLAN,
        pin=pin,
        cases=lambda: jobs,
        wheel=lambda key: (
            BASE / ("rebuilt-" + key) / "model_pool_mcp-0.5.1-py3-none-any.whl"
        ),
        review=review,
        VERSIONS=(VERSION,),
    ):
        report = await zone.run(VERSION)
    save(parent / "sealed.json", report)


def score(group):
    parent = WORK / group
    report = json.loads((parent / "sealed.json").read_text())
    require(
        json.loads(PLAN.read_bytes()) == pin() and report["plan"] == digest(PLAN),
        "Plan drift",
    )
    files, jobs = corpus(group)
    by_name = {}
    for i, ((key, a, b, q), row) in enumerate(zip(jobs, report["cases"], strict=True)):
        require(row["case"] == key, "Order")
        raw = parent / VERSION
        require(
            [a, b, b[:-1]]
            == [
                (raw / f"private-{i}-{j}.txt").read_bytes().decode("utf8")
                for j in range(3)
            ],
            "Input drift",
        )
        results = {}
        for job, r in row["jobs"].items():
            answer = json.loads((raw / f"{i}-{job}.json").read_bytes())
            require(
                seal(answer) == r["response"]
                and zone.correct(job, answer, a, b, q) == r["correct"],
                "Output drift",
            )
            results[job] = answer
        by_name[key] = ((a, b), results)
    full = {}
    for name, before, after in sources(group):
        q = SOURCES[group]["query"]
        pairs, answers = zip(*(by_name[k] for k in files[name]["parts"]), strict=True)
        output = combine(pairs, [dict(row, index=i) for i, row in enumerate(answers)])
        old, new = before.read_text(), after.read_text()
        text = [old.splitlines(), new.splitlines()]
        coords = [
            (j, k + 1)
            for j, line in enumerate(text[1], 1)
            for k in range(len(line))
            if line.startswith(q, k)
        ]
        delta = output["changes"]
        full[name] = {
            "count": output["count"]
            == {
                "lines": len(text[1]),
                "words": len(new.split()),
                "characters": len(new),
            },
            "literal": coords == [(r["line"], r["column"]) for r in output["matches"]]
            and len(coords) == new.count(q),
            "forward": apply(old, delta, "before", "after") == text[1],
            "reverse": apply(new, delta, "after", "before") == text[0],
            "lines": len(text[1]),
            "hits": len(coords),
            "edits": len(delta),
            "response": seal(output),
        }
    save(
        HERE / "results" / ("revision-" + group + ".json"),
        {
            "origin": group,
            "run": report,
            "seal": digest(parent / "sealed.json"),
            "combined": full,
            "promotion": False,
        },
    )
    print(
        group,
        len(jobs),
        len(full),
        sum(s["lines"] for s in full.values()),
        sum(s["hits"] for s in full.values()),
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, pin())
    elif sys.argv[1] == "run":
        asyncio.run(run(sys.argv[2]))
    else:
        require(sys.argv[1] == "score", "Action")
        score(sys.argv[2])
