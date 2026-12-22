"""Ask for keys of actual JSON schemas before and after equivalent escaping."""

import asyncio
import json
import os
import re
import sys
from collections import Counter

import symbol_inventory
from av_refs import read
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from math_titles import observe
from page_pair import query, trace

from model_pool_mcp.qualification import seal

BASE = HERE.parent / "artifacts/benchmarks/v1"
WORK = BASE / "schemakeys"
PLAN = HERE / "schema-pair-plan.json"
REPORT = HERE / "results/schema-pair.json"
WHEEL = BASE / "rebuilt-avtext/model_pool_mcp-0.5.1-py3-none-any.whl"
SHA = "b2046e839f52782f7c3ad695ec5207e14d9260f65e277cbaa16f037316c46db0"
ROOT = symbol_inventory.SITE / "jsonschema_specifications/schemas"
DIST = symbol_inventory.SITE / "jsonschema_specifications-2025.9.1.dist-info"
PROMPTS = {"pt": "Mostra as chaves do JSON.", "en": "List the JSON keys."}
POLICY = {"max_seconds": 20, "max_mib": 1024, "max_steps": 1, "max_threads": 1}
LIMIT = 45
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"')


def sources():
    return {
        f.relative_to(ROOT).as_posix(): digest(f)
        for f in sorted(ROOT.rglob("*"))
        if f.is_file()
    }


def pin():
    verify()
    files = sources()
    require(
        len(files) == len(set(files.values())) == 20
        and os.environ["MODEL_POOL_CONSUMER"] == "schema-review",
        "Inventory",
    )
    return {
        "protocol": LOCK,
        "dataset": files,
        "license": digest(DIST / "licenses/COPYING"),
        "metadata": digest(DIST / "METADATA"),
        "policy": POLICY,
        "case_seconds": LIMIT,
        "prompts": PROMPTS,
        "wheel": SHA,
        "installed": check_install(WHEEL, SHA),
        "engine": symbol_inventory.fingerprint(),
        "hardware": symbol_inventory.receipt()["hardware"],
        "network": network(),
        "files": {
            f: digest(HERE / f)
            for f in (
                "schema_pair.py",
                "symbol_inventory.py",
                "av_refs.py",
                "page_pair.py",
                "context_migration.py",
                "check.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "math_titles.py",
                "horizon_trial.py",
                "disconnected_trial.py",
                "wheel_inventory.py",
            )
        },
        "design": "Diagnostic on all 20 schema and vocabulary files in jsonschema-specifications 2025.9.1. Compare original and first character of each key escaped as Unicode, holding values, lines and object semantics fixed. Alternate Portuguese and English ask, no weights. Check every ordered decoded key and source line, including repeated keys, against independent JSON parser and lexical scanner. Count exact complete documents, also report partial responses. Seal predictions before scoring. No promotion.",
    }


def is_key(text, m):
    return text[m.end() :].lstrip().startswith(":")


def escape(text):
    def replace(m):
        if not is_key(text, m):
            return m[0]
        key = json.loads(m[0])
        if not key:
            return m[0]
        require(ord(key[0]) < 0xD800, "Unexpected key alphabet")
        return f'"\\u{ord(key[0]):04x}' + json.dumps(key[1:])[1:]

    value = TOKEN.sub(replace, text)
    require(json.loads(value) == json.loads(text) and text != value, "Altered data")
    return value


def reference(text):
    names = []

    def pairs(items):
        names.extend(k for k, _ in items)
        return dict(items)

    json.loads(text, object_pairs_hook=pairs)
    expected = [
        [json.loads(m[0]), 1 + text.count("\n", 0, m.start())]
        for m in TOKEN.finditer(text)
        if is_key(text, m)
    ]
    require(
        names and Counter(names) == Counter(k for k, _ in expected),
        "Reference disagreement",
    )
    return expected


def jobs(spec):
    for i, (name, h) in enumerate(sorted(spec["dataset"].items())):
        path = ROOT / name
        require(digest(path) == h, "Changed schema")
        text = path.read_text()
        for arm in ("original", "escaped") if i % 2 else ("escaped", "original"):
            for lang in ("pt", "en") if i % 2 else ("en", "pt"):
                yield [i, arm, lang], text if arm == "original" else escape(text)


def label(key):
    return "-".join(map(str, key)) + ".json"


async def run():
    spec = pin()
    events = WORK / "schema.events"
    require(spec == read(PLAN) and not events.exists(), "Plan drift or existing run")
    files = {}
    with observe(events):
        async with connect({}, [str(HERE.parent), "private_schema_marker"]) as client:
            for key, code in jobs(spec):
                async with asyncio.timeout(LIMIT):
                    row = await query(
                        client,
                        PROMPTS[key[-1]],
                        None,
                        {"code": code, "code_language": "json"},
                        POLICY,
                        LIMIT,
                    )
                path = WORK / label(key)
                save(path, {"key": key, "input": seal(code), **row})
                files[path.name] = digest(path)
    counts = Counter(events.read_text().splitlines())
    require(
        counts == {"started": 81, "worker": 80, "server": 1} and spec == pin(),
        "Observer or drift",
    )
    save(
        WORK / "schema.commit.json",
        {"plan": digest(PLAN), "events": counts, "files": files},
    )


def score():
    spec = pin()
    lock = read(WORK / "schema.commit.json")
    require(
        spec == read(PLAN)
        and digest(PLAN) == lock["plan"]
        and len(lock["files"]) == 80
        and all(digest(WORK / name) == h for name, h in lock["files"].items()),
        "Incomplete predictions",
    )
    groups = {k: {lang: [] for lang in PROMPTS} for k in ("original", "escaped")}
    for key, code in jobs(spec):
        i, arm, lang = key
        row = read(WORK / label(key))
        require(
            row["key"] == key
            and row["input"] == seal(code)
            and label(key) in lock["files"],
            "Key",
        )
        stats = trace(row, lang, "code", ["inspect_code"])
        out = row["out"]
        r = out.get("result") or {}
        gold = reference(code)
        proposed = [[s["name"], s["line"]] for s in r.get("symbols", [])]
        require(
            not stats["loads"] and (out["status"] != "ok" or proposed), "Empty or model"
        )
        exact = (
            out["status"] == "ok"
            and not r.get("has_error")
            and not r.get("truncated")
            and proposed == gold
        )
        groups[arm][lang].append(
            {
                **stats,
                "index": i,
                "exact": exact,
                "n": len(gold),
                "emitted": len(proposed),
                "correct_positions": sum(
                    t == s for t, s in zip(gold, proposed, strict=False)
                ),
                "ordered": seal(proposed),
                "reference": seal(gold),
                "truncated": r.get("truncated"),
            }
        )
    save(REPORT, {"lock": lock, "groups": groups, "promotion": False})
    print(digest(REPORT))
    for arm, g in groups.items():
        for lang, rows in g.items():
            print(
                arm,
                lang,
                Counter(r["status"] for r in rows),
                *[
                    sum(r[k] for r in rows)
                    for k in (
                        "language",
                        "selected",
                        "exact",
                        "n",
                        "emitted",
                        "correct_positions",
                    )
                ],
            )


def main():
    if sys.argv[1:] == ["pin"]:
        save(PLAN, pin())
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    else:
        require(sys.argv[1:] == ["score"], "Action")
        score()


if __name__ == "__main__":
    main()
