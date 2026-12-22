"""Audit top-level wheel descriptors after an offline installation. No imports."""

import asyncio
import json
import math
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from statistics import median
from unittest.mock import patch
from zipfile import ZipFile

from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from wheel_inventory import PINS, peak, wheels

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

PLAN = HERE / "manifest-audit-plan.json"
POLICY = {"max_steps": 2, "max_mib": 1024, "max_seconds": 20, "max_threads": 1}
LIMIT = 90
PROMPTS = {
    "pt": "Extrai os campos e conta as linhas",
    "en": "Extract the fields and count the lines",
}
FILTERS = [
    ("pure", "=", "false", "bytes"),
    ("pure", "=", "true", "tags"),
    ("tags", ">", "1", "bytes"),
    ("bytes", ">=", "100", "tags"),
]
MARK = "private_manifest_517d"


def descriptors(bundle, installed):
    for sha, path in wheels(bundle):
        with ZipFile(path) as wheel:
            keys = [k for k in wheel.namelist() if k.endswith(".dist-info/WHEEL")]
            main = [k for k in keys if k.count("/") == 1]
            require(
                len(main) == 1
                and re.fullmatch(r"[a-zA-Z0-9._+\-]+\.dist-info/WHEEL", main[0]),
                "Descriptor location",
            )
            key = main[0]
            require(0 < wheel.getinfo(key).file_size <= 12000, "Descriptor limit")
            raw = wheel.read(key)
        disk = installed / key
        require(
            disk.is_file()
            and disk.resolve().is_relative_to(installed.resolve())
            and not disk.is_symlink()
            and 0 < disk.stat().st_size <= 12000,
            "Installation",
        )
        yield sha, raw.decode("utf8"), disk.read_bytes().decode("utf8"), len(keys) - 1


def receipt(records):
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == "manifest-audit", "Consumer")
    return {
        "protocol": LOCK,
        "dataset": digest(PINS),
        "engine": fingerprint(),
        "isolation": network(),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "manifest_audit.py",
                "wheel_inventory.py",
                "check.py",
                "disconnected_trial.py",
                "isolation_probe.py",
            )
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
        "population": len(records),
        "partition": seal(records),
        "nested": sum(t[3] for t in records),
        "policy": POLICY,
        "case_seconds": LIMIT,
        "prompts": PROMPTS,
        "filters": FILTERS,
        "scope": "Known offline dependencies. All 130 pinned archives and their installed top-level WHEEL descriptors. Ignore vendored metadata. Audit headers with duplicates, counts, line equality and a diagnostic substitution of the first Tag on a copy. No installation changes or package imports. Equality requires explicit zero count. No binary integrity claim.",
        "method": "Single operations through analyze. Also combine fields with count via ask in Portuguese and English and require one shared text source. Compare extracted headers to a direct line split. Build the table only from verified outputs. Check four filters in both languages through ask against independent source records. Include an empty filter and revoked access. One isolated server, no model files. Timings for distinct primary calls, high water mark for server.",
    }


def reference(text):
    fields = []
    for line, value in enumerate(text.splitlines(), 1):
        if not value:
            continue
        name, sep, body = value.partition(": ")
        require(sep and body and name, "Header")
        fields.append({"line": line, "page": None, "field": name, "value": body})
    require(any(f["field"] == "Tag" for f in fields), "Missing Tag")
    return {
        "fields": {"fields": fields, "truncated": False},
        "count": {
            "lines": text.count("\n") + int(not text.endswith("\n")),
            "characters": len(text),
            "words": len(re.findall(r"\S+", text)),
        },
    }


def mutate(text):
    lines = text.splitlines()
    index = next(i for i, v in enumerate(lines) if v.startswith("Tag: "))
    old = lines[index]
    new = "Tag: diagnostic-change"
    require(old != new, "Mutation")
    lines[index] = new
    return "\n".join(lines) + "\n", [
        {
            "kind": "replace",
            "before": {"line": index + 1, "lines": [old]},
            "after": {"line": index + 1, "lines": [new]},
        }
    ]


def table_row(index, result, text):
    fields = result["fields"]["fields"]
    (pure,) = [f["value"].lower() for f in fields if f["field"] == "Root-Is-Purelib"]
    require(pure in ("true", "false") and text.isascii(), "Manifest schema")
    return {
        "rowid": str(index),
        "pure": pure,
        "tags": str(sum(f["field"] == "Tag" for f in fields)),
        "bytes": str(result["count"]["characters"]),
    }


def expected_rows(table, task):
    key, op, value, order = task

    def matches(r):
        if op == "=":
            return r[key] == value
        if op == ">":
            return int(r[key]) > int(value)
        return int(r[key]) >= int(value)

    rows = sorted((r for r in table if matches(r)), key=lambda r: -int(r[order]))
    require(0 < len(rows) <= 100, "Query population")
    return {
        "rows": rows,
        "records": [int(r["rowid"]) for r in rows],
        "count": len(rows),
        "returned": len(rows),
        "truncated": False,
    }


def check(out, caps):
    run = out["execution"]
    require(
        not run["models_loaded"] and not run["generative_calls"], "Unexpected model"
    )
    require(
        out["status"] == "ok"
        and run["steps"] == caps
        and run["steps_used"] == len(caps),
        "Selection",
    )
    evidence = {e["id"]: e for e in out["evidence"]}
    for cap in caps:
        ids = out["result_evidence"][cap]
        require(ids and evidence[ids[-1]]["capability"] == cap, "Trace")
    if len(caps) > 1:
        sources = [e["id"] for e in evidence.values() if e["capability"] == "text"]
        require(
            len(sources) == 1
            and all(sources[0] in out["result_evidence"][k] for k in caps),
            "Shared source",
        )
    return out["result"]


async def run(records, pin, home):
    start = time.monotonic()
    (home / MARK).touch()
    stats = {}
    longest = 0
    table = []
    actual = []
    private = [str(HERE.parent), str(home), MARK]
    async with connect({}, private) as client:
        overhead = time.monotonic() - start

        async def primary(label, cap, inputs, *, instruction=None, token=None):
            args = {"policy": POLICY, "inputs": inputs}
            if token:
                args["file_ref"] = token
            req = {**args, "capabilities": [cap]}
            plan = await client.tool("preview", request=req)
            require(
                plan["status"] == "preview" and not plan["execution"]["steps"],
                "Preview",
            )
            before = time.monotonic()
            if instruction:
                out = await client.tool(
                    "ask", instruction=instruction, presentation="diagnostic", **args
                )
            else:
                out = await client.tool("analyze", request=req)
            seconds = time.monotonic() - before
            result = check(out, [cap])
            require(seconds < POLICY["max_seconds"], "Deadline")
            stats.setdefault(label, []).append([seconds, seal(result)])
            return result

        for index, (_, source, installed, _) in enumerate(records, 1):
            t = time.monotonic()
            expected = reference(source)
            found = {}
            for cap in ("fields", "count"):
                found[cap] = await primary(cap, cap, {"text": source})
            require(expected == found, "Fields or counts")
            for prompt in PROMPTS.values():
                out = await client.tool(
                    "ask",
                    instruction=prompt,
                    inputs={"text": source},
                    policy=POLICY,
                    presentation="diagnostic",
                )
                require(check(out, ["fields", "count"]) == expected, "Combined call")
            table.append(table_row(index, found, source))
            actual.append(
                {
                    "rowid": str(index),
                    "pure": re.search(r"(?im)^Root-Is-Purelib: (\w+)", source)[
                        1
                    ].lower(),
                    "tags": str(source.count("Tag: ")),
                    "bytes": str(len(source.encode("utf8"))),
                }
            )
            altered, changes = mutate(source)
            require(source == installed, "Unexpected installation drift")
            for label, other, edits in (
                ("compare", installed, []),
                ("mutation", altered, changes),
            ):
                comparison = await primary(label, "compare", {"texts": [source, other]})
                require(
                    comparison["changes"] == edits
                    and comparison["count"] == len(edits)
                    and not comparison["truncated"],
                    "Difference",
                )
            longest = max(longest, time.monotonic() - t)
        require(table == actual, "Table source")
        before = time.monotonic()
        path = home / "entries.csv"
        path.write_text(
            "rowid,pure,tags,bytes\n"
            + "".join(",".join(r.values()) + "\n" for r in table)
        )
        token = grant(path)["file_ref"]
        checks = []
        try:
            for task in FILTERS:
                a, op, b, k = task
                expr = a + op + b
                expected = expected_rows(actual, task)
                checks.append(expected["count"])
                for lang, q in (
                    ("pt", f"Filtra {expr} e ordena por {k} decrescente"),
                    ("en", f"Filter {expr} and sort by {k} descending"),
                ):
                    returned = await primary(
                        "rows-" + lang, "rows", {}, instruction=q, token=token
                    )
                    require(returned == expected, "Ordered rows")
            denied = await client.tool(
                "ask",
                instruction="Filter tags>9999",
                presentation="diagnostic",
                file_ref=token,
                inputs={},
                policy=POLICY,
            )
            require(
                not denied.get("result")
                and denied["status"] != "ok"
                and not denied["execution"]["models_loaded"],
                "Empty success",
            )
        finally:
            revoke(token)
        denied = await client.tool(
            "analyze",
            request={
                "capabilities": ["rows"],
                "file_ref": token,
                "inputs": {},
                "policy": POLICY,
            },
        )
        require(
            not denied.get("result")
            and denied["error"]["code"] == "invalid_reference"
            and not denied["execution"]["steps"],
            "Revocation",
        )
        longest = max(longest, time.monotonic() - before)
        memory = peak(client)
    require(
        0 < memory <= 1024 * POLICY["max_mib"]
        and overhead + longest < LIMIT
        and pin == receipt(records),
        "Limits or drift",
    )
    summary = {}
    for key, rows in stats.items():
        times = sorted(t for t, _ in rows)
        summary[key] = {
            "cases": len(rows),
            "traced": len(rows),
            "correct": len(rows),
            "evidence": seal(rows),
            "max": max(times),
            "p50": median(times),
            "p95": times[math.ceil(0.95 * len(rows)) - 1],
            "seconds": sum(times),
        }
    return {
        "receipt": pin,
        "summary": summary,
        "filters": checks,
        "combined": 2 * len(records),
        "headers": sum(len(reference(s)["fields"]["fields"]) for _, s, _, _ in records),
        "tags": sum(int(r["tags"]) for r in table),
        "empty_refused": True,
        "revoked": True,
        "peak": memory,
        "max_case": longest + overhead,
    }


if __name__ == "__main__":
    action, folder, installed = sys.argv[1:]
    records = list(descriptors(Path(folder), Path(installed)))
    pin = receipt(records)
    if action == "plan":
        print(json.dumps(pin, indent=2))
    else:
        require(
            action == "run"
            and json.loads(json.dumps(pin)) == json.loads(PLAN.read_text()),
            "Drift",
        )
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, XDG_RUNTIME_DIR=home),
        ):
            print(
                json.dumps(
                    asyncio.run(run(records, pin, Path(home))),
                    indent=2,
                    allow_nan=False,
                )
            )
