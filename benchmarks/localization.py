"""Paired alignment of existing public UI catalogues, scored after prediction sealing."""

import asyncio
import gettext
import json
import math
import os
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import median
from unittest.mock import patch

import bitext as prior
import eac_alignment as eac
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/localization"
PLAN = HERE / "localization-plan.json"
DATA = ROOT / "inputs"
WORK = ROOT / "predictions"
NAMES = ["gnome-calendar", "dolphin", "coreutils"]
ARMS = eac.ARMS
MARK = "localization_workspace_09d3"


def extract(name):
    with (DATA / f"{name}.mo").open("rb") as stream:
        translations = gettext.GNUTranslations(stream)
    require(translations.info()["language"] == "pt", "Locale")
    rows = {}
    counts = Counter()
    for key, text in translations._catalog.items():
        if not key:
            continue
        if not isinstance(key, str):
            counts["plural_forms"] += 1
            continue
        en = key.split("\x04")[-1]
        pair = tuple(" ".join(s.split()) for s in (en, text))
        if not all(s and len(s) <= 900 and s.isprintable() for s in pair):
            counts["format"] += 1
        elif pair[0].casefold() == pair[1].casefold():
            counts["identical"] += 1
        else:
            rows[seal([name, key])] = pair
    return rows, counts


def inventory():
    raw = {name: extract(name) for name in NAMES}
    freq = Counter(
        (i, s.casefold())
        for rows, _ in raw.values()
        for pair in rows.values()
        for i, s in enumerate(pair)
    )
    audit, items = {}, {}
    for name, (rows, counts) in raw.items():
        keep = {}
        for k, pair in rows.items():
            if any(freq[i, s.casefold()] > 1 for i, s in enumerate(pair)):
                counts["ambiguous"] += 1
            else:
                keep[k] = pair
        counts["eligible"] = len(keep)
        audit[name] = {
            "package": (DATA / f"{name}.rpm.txt").read_text().strip(),
            "dataset": digest(DATA / f"{name}.mo"),
            "universe": sum(counts.values()),
            "counts": dict(counts),
            "partition": seal(list(groups(keep))),
        }
        items[name] = keep
    return audit, items


def groups(rows):
    n = len(rows)
    blocks = math.ceil(n / 128)
    keys = sorted(rows)
    for i in range(blocks):
        left = keys[n * i // blocks : n * (i + 1) // blocks]
        right = sorted(left, key=lambda k: seal(["target", k]))
        require(2 <= len(left) <= 128 and left != right, "Invalid permutation")
        yield i, left, right


def names(arm):
    return [arm] if arm in prior.ENCODERS else prior.ENCODERS


def freeze():
    require(os.getenv("MODEL_POOL_CONSUMER") == "localization", "Consumer")
    verify()
    audit, _ = inventory()
    engines = {}
    for arm in prior.ARMS:
        with prior.store(names(arm)):
            for name in names(arm):
                info = verify_artifacts(name)
                require(
                    info["status"] == "ok" and info["revision"] == prior.PINS[name],
                    "Weights",
                )
            engines[arm] = fingerprint()
    return {
        "protocol": LOCK,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "localization.py",
                "eac_alignment.py",
                "bitext.py",
                "bitext_score.py",
                "check.py",
                "retrieval_diagnostic.py",
                "olm_review.py",
                "isolation_probe.py",
                "disconnected_trial.py",
            )
        },
        "sources": audit,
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
        "engines": engines,
        "models": {k: prior.PINS[k] for k in prior.ENCODERS},
        "policy": prior.POLICY,
        "case_seconds": 1200,
        "prompts": prior.PROMPTS,
        "scope": "Local supplementary alignment. All singular UI translations in three package catalogues. Exclude missing, overlong, nonprintable, identical and duplicate messages across all three. No training. One connected group per package. No redistribution of text.",
        "method": "English to Portuguese. Strip context, collapse whitespace. Independent permutations of each batch. Preview and analyze all batches. PT/EN ask and CLI first batch per source and configuration. Exact pairs micro F1, precision and coverage. Jaccard reference. Individual E5 (default) and MiniLM, dual cosine and consensus. Pool overlong inputs. No confidence tuning.",
        "audit": "External network disabled. Validate actual plan, execution steps, model identifiers, steps and memory, anchors, one-to-one offsets, failure status, no generative calls. Check RPC marker and private paths, inspect stderr. Audit one forbidden embedding per batch. Count selection by request, quality by link. All calls, preparation and checks charged to the case.",
    }


async def measure(client, home, arm, left, right, audit, private):
    async def dispatch(session, tool, args):
        result = await session.tool(tool, **args)
        payload = json.dumps(result, ensure_ascii=False)
        require(not any(k in payload for k in private), "Disclosure")
        if tool == "preview":
            req = args["request"]
            denied = {**req, "policy": {**req["policy"], "exclude": ["embed"]}}
            blocked = await client.tool("analyze", request=denied)
            ex = blocked["execution"]
            require(
                blocked["status"] not in ("ok", "partial")
                and not ex["steps"]
                and not ex["models_loaded"]
                and not ex["generative_calls"]
                and not blocked.get("result")
                and not any(k in json.dumps(blocked) for k in private),
                "Forbidden work",
            )
        return result

    with patch.object(eac, "call", dispatch):
        return await eac.measure(client, home, arm, left, right, audit)


async def generate():
    network()
    pin = freeze()
    require(pin == json.loads(PLAN.read_text()), "Drift")
    WORK.mkdir()
    start = time.monotonic()
    _, items = inventory()
    overhead = time.monotonic() - start
    hashes = {}
    for arm in ARMS:
        with prior.store(names(arm)) as home, (WORK / f"{arm}.log").open("xb") as log:
            if arm != "lexical":
                require(fingerprint() == pin["engines"][arm], "Engine")
            (home / MARK).write_text(MARK)
            private = [MARK, str(home), str(ROOT)]
            launch = asyncio.create_subprocess_exec

            async def logged(*args, stream=log, spawn=launch, **kwargs):
                return await spawn(*args, stderr=stream, **kwargs)

            before = time.monotonic()
            with patch.object(asyncio, "create_subprocess_exec", logged):
                async with connect({}, private) as client:
                    info = await client.tool("capabilities")
                    require(
                        "alignment_overflow" in info["contracts"]["align"], "Discovery"
                    )
                    overhead += time.monotonic() - before
                    for name, rows in items.items():
                        for idx, a, b in groups(rows):
                            begin = time.monotonic()
                            left = [rows[k][0] for k in a]
                            right = [rows[k][1] for k in b]
                            row = await measure(
                                client, home, arm, left, right, idx == 0, private
                            )
                            row["elapsed"] = time.monotonic() - begin
                            file = WORK / f"{name}-{idx}-{arm}.json"
                            with file.open("x") as stream:
                                json.dump(row, stream, allow_nan=False)
                            hashes[file.name] = digest(file)
                            print(file.name, file=sys.stderr, flush=True)
            log.flush()
            require(
                not any(k in Path(log.name).read_text() for k in private),
                "Log disclosure",
            )
    require(pin == freeze(), "Engine drift")
    network()
    (WORK / "seal").write_text(
        json.dumps(
            {
                "plan": digest(PLAN),
                "files": hashes,
                "overhead": overhead,
            },
            sort_keys=True,
        )
    )


def score():
    start = time.monotonic()
    receipt = json.loads((WORK / "seal").read_text())
    pin = json.loads(PLAN.read_text())
    require(receipt["plan"] == digest(PLAN) and pin == freeze(), "Plan")
    files = receipt["files"]
    require(all(digest(WORK / k) == v for k, v in files.items()), "Seal")
    _, items = inventory()
    used, results = set(), {}
    for name, rows in items.items():
        durations = Counter()
        methods, hits, errors, delta = {}, {}, {}, {}
        hashes = {}
        for arm in ARMS:
            records = []
            for idx, a, b in groups(rows):
                file = f"{name}-{idx}-{arm}.json"
                used.add(file)
                hashes[file] = files[file]
                row = json.loads((WORK / file).read_text())
                records.append((a, b, row))
                durations[idx] += row["elapsed"]
            stats, hits[arm], errors[arm] = eac.summary(records, arm != "lexical")
            warm = [r["seconds"] for _, _, r in records[1:]]
            stats.update(
                batches=len(records),
                first=records[0][2]["seconds"],
                later_p50=median(warm) if warm else None,
            )
            methods[arm] = stats
        for arm in ("dual_cosine", "consensus"):
            delta[arm] = {}
            for ref in ["lexical", *prior.ENCODERS]:
                delta[arm][ref] = {
                    "gained": len(hits[arm] - hits[ref]),
                    "lost": len(hits[ref] - hits[arm]),
                    "new_errors": len(errors[arm] - errors[ref]),
                    "shared_errors": len(errors[arm] & errors[ref]),
                    "avoided_errors": len(errors[ref] - errors[arm]),
                }
        results[name] = {
            "evidence": seal(hashes),
            "methods": methods,
            "delta": delta,
            "longest_batch": max(durations.values()),
        }
    require(used == set(files), "Incomplete scope")
    longest = max(r["longest_batch"] for r in results.values())
    charged = longest + receipt["overhead"] + time.monotonic() - start
    require(charged < pin["case_seconds"], "Deadline")
    return {
        "receipt": pin,
        "seal": digest(WORK / "seal"),
        "max_case": charged,
        "results": results,
    }


if __name__ == "__main__":
    if sys.argv[1] == "plan":
        print(json.dumps(freeze(), indent=2))
    elif sys.argv[1] == "run":
        asyncio.run(generate())
    elif sys.argv[1] == "score":
        print(json.dumps(score(), indent=2, allow_nan=False))
