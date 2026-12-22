"""Pre-registered PT to EN alignment supplement, isolated from the v1 tests."""

import asyncio
import gzip
import json
import math
import os
import re
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, call, digest, require, server, verify
from olm_review import cli
from retrieval_diagnostic import PINS, ROOT

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

BASE = ROOT / "benchmarks/bitext"
WORK = BASE / "lines"
SOURCES = {
    "tatoeba": {
        "repo": "https://huggingface.co/datasets/mteb/tatoeba-bitext-mining",
        "revision": "4f65d2990c55534b6aa84eeb7da78b1f13c97426",
        "path": "test/por-eng.jsonl.gz",
        "sha256": "7c4ac9e395b249e06fe85a80022079bc2f5a0b94fe50c0d7ec60f47c8efcfd12",
        "license": "CC-BY-2.0",
        "rows": 1000,
    },
    "flores": {
        "repo": "https://huggingface.co/datasets/mteb/FloresBitextMining",
        "revision": "863ac039b06990daec7190e6af00ea12ec854cfa",
        "path": "data/devtest-00000-of-00001.parquet",
        "sha256": "9afae9ab5d7c7de09565d69c7b685bb4f25c8299b75e46b9f9488bcf885edba5",
        "license": "CC-BY-SA-4.0",
        "rows": 1012,
    },
}
ENCODERS = ["e5-small", "paraphrase-minilm"]
ARMS = [*ENCODERS, "dual_cosine", "consensus"]
TRACKS = ["complete", "missing"]
POLICY = {"max_seconds": 120, "max_mib": 3500, "max_threads": 2, "max_steps": 36}
PROMPTS = ["Alinha as passagens", "Align the passages"]
CASE_SECONDS = 720


def read(name):
    meta = SOURCES[name]
    path = BASE / Path(meta["path"]).name
    require(digest(path) == meta["sha256"], "Source")
    if name == "tatoeba":
        with gzip.open(path) as f:
            data = list(map(json.loads, f))
        require(all(r["lang"] == "por-eng" for r in data), "Languages")
        cols = [
            [r[k].removesuffix("\n") for r in data] for k in ("sentence1", "sentence2")
        ]
    else:
        import pyarrow.parquet as pq

        keys = ["por_Latn", "eng_Latn"]
        data = pq.read_table(path, columns=keys).to_pydict()
        cols = [data[k] for k in keys]
    for col in cols:
        require(
            len(col) == len(set(col)) == meta["rows"]
            and all(t.strip() and len(t) <= 900 and t.splitlines() == [t] for t in col),
            "Inventory",
        )
    return cols


def groups(name, track):
    n = SOURCES[name]["rows"]
    for i in range(8):
        src = list(range(n * i // 8, n * (i + 1) // 8))
        take = sorted(src, key=lambda j: seal(["drop", name, j]))
        if track == "missing":
            take = take[len(src) // 5 :]
        dst = sorted(take, key=lambda j: seal(["order", name, j]))
        yield f"{name}-{track}-{i}", src, dst


@contextmanager
def store(names):
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, MODEL_POOL_MINILM_RESEARCH="1"),
    ):
        models = Path(home) / "models"
        models.mkdir()
        for name in names:
            folder = "store" if name == ENCODERS[0] else "benchmarks/research-store"
            (models / name).symlink_to(
                (ROOT / folder / "models" / name).resolve(strict=True)
            )
        yield Path(home)


def pin():
    import pyarrow

    verify()
    with store(ENCODERS):
        for name in ENCODERS:
            info = verify_artifacts(name)
            require(
                info["status"] == "ok" and info["revision"] == PINS[name], "Weights"
            )
    samples = {name: read(name) for name in SOURCES}
    return {
        "lock": LOCK,
        "engine": fingerprint(),
        "adapter": digest(Path(__file__)),
        "helpers": {
            k: digest(HERE / k)
            for k in [
                "check.py",
                "olm_review.py",
                "retrieval_diagnostic.py",
                "bitext_score.py",
            ]
        },
        "sources": SOURCES,
        "pyarrow": pyarrow.__version__,
        "policy": POLICY,
        "case_seconds": CASE_SECONDS,
        "prompts": PROMPTS,
        "models": {k: PINS[k] for k in ENCODERS},
        "shared_rows": [
            len(set(samples["flores"][i]) & set(samples["tatoeba"][i])) for i in (0, 1)
        ],
        "partitions": {
            k: seal([src, dst])
            for name in SOURCES
            for track in TRACKS
            for k, src, dst in groups(name, track)
        },
        "scope": "Supplement. Portuguese to English, eight consecutive blocks per corpus. Shuffle targets by SHA256. Also withhold floor(n/5) English rows per block. Errors retain all sources. No threshold fitting. Single origin per corpus, no independence assumed between lines or tracks.",
        "methods": "Reciprocal word Jaccard, E5 alone, research MiniLM alone, mean cosine, both reciprocal with cosine >=0.5 and gap >=0.02 in both directions. Each arm gets identical inputs. Preview and analyze all, ask PT/EN and CLI first complete and first missing per arm and corpus.",
        "format": "Strip one final LF per Tatoeba field before joining sentences. Preflight on the first 125 E5 Tatoeba complete rows failed offset validation before any scoring. This block is a replay.",
        "preflight": {
            k: digest(HERE / "archive" / k)
            for k in ("bitext_raw_lines.py.txt", "bitext_raw_receipt.json")
        },
        "metric": "Micro F1 of exact links. Report incorrect links to missing targets separately. Wall time excludes preview and parity. No official score or promotion.",
    }


def lexical(left, right):
    a, b = (
        [set(re.findall(r"[^\W_]+", s.casefold())) for s in col]
        for col in (left, right)
    )

    def jaccard(x, y):
        return len(x & y) / max(1, len(x | y))

    def best(values):
        x = max(values)
        return values.index(x) if x and values.count(x) == 1 else None

    matrix = [[jaccard(x, y) for y in b] for x in a]
    backward = [best(row) for row in zip(*matrix, strict=True)]
    return [
        [i, j]
        for i, row in enumerate(matrix)
        if (j := best(row)) is not None and backward[j] == i
    ]


def check(out, left, right, names, mode):
    run = out["execution"]
    if out["status"] != "ok":
        return {"error": out.get("error", {}).get("code", out["status"]), "links": []}
    result = out["result"]
    groups_used = sum(math.ceil(len(x) / 16) for x in (left, right)) * len(names)
    require(
        result["passages"] == [len(left), len(right)]
        and run["generative_calls"] == 0
        and run["steps_used"] == groups_used + 1
        and run["models_loaded"] == 2 * len(names)
        and run["steps"] == ["embed"] * (len(names) * 2) + ["align"]
        and run["peak_tree_rss_kib"] <= POLICY["max_mib"] * 1024,
        "Accounting",
    )
    spaces = (
        result["representations"]
        if len(names) > 1
        else {names[0]: result["representation_id"]}
    )
    require(
        set(spaces) == set(names)
        and all(PINS[k] in v for k, v in spaces.items())
        and result.get("method", "reciprocal") == mode,
        "Identity",
    )
    trace = out["evidence"][-1]
    require(
        trace["id"] in out["result_evidence"]["align"]
        and trace["location"]["sources"] == [0, 1]
        and len(trace["depends_on"]) == len(names) * 2,
        "Trace",
    )
    links = []
    for h in result["alignments"]:
        i, j = h["source"]["line"] - 1, h["target"]["line"] - 1
        require(
            0 <= i < len(left)
            and 0 <= j < len(right)
            and h["source"]["text"] == left[i]
            and h["target"]["text"] == right[j]
            and -1 <= h["cosine"] <= 1,
            "Offsets",
        )
        if len(names) > 1:
            require(
                set(h["cosines"]) == set(names)
                and h["cosine"] == sum(h["cosines"].values()) / 2,
                "Fusion",
            )
        links.append([i, j])
    require(
        links
        and len({i for i, _ in links}) == len({j for _, j in links}) == len(links),
        "One-to-one",
    )
    return {
        "links": sorted(links),
        "peak": run["peak_tree_rss_kib"],
        "loads": run["models_loaded"],
        "steps": run["steps_used"],
    }


async def measure(client, home, arm, left, right, audit):
    names = [arm] if arm in ENCODERS else ENCODERS
    mode = "reciprocal" if len(names) == 1 else arm
    refs = []
    try:
        for i, col in enumerate((left, right)):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(grant(path, ttl=CASE_SECONDS)["file_ref"])
        args = {"inputs": {"alignment_mode": mode}, "file_refs": refs, "policy": POLICY}
        req = {"capabilities": ["align"], **args}
        plan = await call(client, "preview", {"request": req})
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and [
                n["provider"]["id"]
                for n in plan["planning"]["graph"]
                if n["capability"] == "embed"
            ]
            == [n for n in names for _ in range(2)],
            "Preview",
        )
        start = time.monotonic()
        out = await call(client, "analyze", {"request": req})
        duration = time.monotonic() - start
        row = check(out, left, right, names, mode)
        row["seconds"] = duration
        if audit:
            checks = [
                await call(
                    client, "ask", dict(args, instruction=q, presentation="diagnostic")
                )
                for q in PROMPTS
            ]
            checks.append(await asyncio.to_thread(cli, req))
            row["parity"] = [
                check(o, left, right, names, mode)["links"] == row["links"]
                and o["status"] == out["status"]
                for o in checks
            ]
        return row
    finally:
        for ref in refs:
            revoke(ref)


async def run():
    receipt = pin()
    WORK.mkdir()
    (WORK / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))
    hashes = {}
    for arm in [*ARMS, "lexical"]:
        with store([arm] if arm in ENCODERS else ENCODERS) as home:
            async with server() as (client, _):
                caps = await call(client, "capabilities", {})
                require(
                    "consensus" in caps["contracts"]["align"]["alignment_mode"],
                    "Discovery",
                )
                for name in SOURCES:
                    a, b = read(name)
                    for track in TRACKS:
                        for k, src, dst in groups(name, track):
                            left, right = [a[i] for i in src], [b[j] for j in dst]
                            path = WORK / f"{arm}-{k}.json"
                            before = time.monotonic()
                            if arm == "lexical":
                                row = {
                                    "links": lexical(left, right),
                                    "seconds": time.monotonic() - before,
                                }
                            else:
                                row = await measure(
                                    client, home, arm, left, right, k.endswith("-0")
                                )
                            row["elapsed"] = time.monotonic() - before
                            require(row["elapsed"] <= CASE_SECONDS, "Case budget")
                            with path.open("x") as f:
                                json.dump(row, f, allow_nan=False)
                            hashes[path.name] = digest(path)
                            print(path.name, file=sys.stderr, flush=True)
    require(receipt == pin(), "Drift")
    (WORK / "seal.json").write_text(json.dumps(hashes, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(run())
