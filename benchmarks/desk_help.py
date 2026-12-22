"""Online cost of corroborating an offline help search. Never send titles as labels."""

import asyncio
import json
import os
import subprocess
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

import bitext
import cqa_trial
import route_matrix as routes
from check import HERE, LOCK, digest, require, verify
from delivery import tree
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from squad_context import read

import model_pool_mcp
from examples.help_search import HelpSearch
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal

ROOT = HERE.parent
WORK = ROOT / "artifacts/benchmarks/v1/deskhelp"
PLAN = HERE / "desk-help-plan.json"
DELIVERY = HERE / "results/delivery-reviewgate.json"
N = 48
JOBS = 4
POLICY = {**routes.LIMITS, "max_steps": 2}
LANG = ("pt", "en")
TRACKS = ("present", "removed")
ARMS = ("native", "fusion", "separate")


def source():
    return json.loads(
        subprocess.check_output(
            [ROOT / ".venv/bin/python", "-I", HERE / "help_pages.py"], timeout=30
        )
    )


def viewer(pages, ids):
    return HelpSearch({seal(k): pages[k][1] for k in ids})


def sample(data):
    ids = set(data["pt"]) & set(data["en"])
    ids = {
        k
        for k in ids
        if data["pt"][k][0].casefold() != data["en"][k][0].casefold()
        and data["pt"][k][1] != data["en"][k][1]
    }
    eligible = ids.copy()
    for lang in LANG:
        pages = data[lang]
        index = viewer(pages, ids)
        require(len(set(index.pages)) == len(ids), "Duplicate paragraphs")
        for key in ids:
            title, body, _ = pages[key]
            if (
                len(title.split()) < 3
                or len(index.index.search(title, limit=9)) < 9
                or title.casefold() in body.casefold()
            ):
                eligible.discard(key)
    require(len(eligible) >= N, "Coverage")
    return (
        ids,
        sorted(eligible, key=lambda k: seal(["desk-help-1", k]))[:N],
        len(eligible),
    )


def plan():
    verify()
    isolated = network()
    installed = Path(model_pool_mcp.__file__).parent
    require(
        installed.is_relative_to(Path(sys.prefix))
        and tree(installed) == read(DELIVERY)["package"],
        "Installed package",
    )
    data = source()
    ids, chosen, total = sample(data)
    with bitext.store([routes.A]):
        receipt = verify_artifacts(routes.A)
        require(
            receipt["status"] == "ok" and receipt["revision"] == bitext.PINS[routes.A],
            "Weights",
        )
        engine = fingerprint()
    return {
        "protocol": LOCK,
        "delivery": digest(DELIVERY),
        "engine": engine,
        "network": isolated,
        "package": "GNOME User Documentation Project, gnome-user-docs 50.7-1.fc44, CC BY-SA 3.0. Local Mallard pages in C and pt.",
        "dataset": seal(data),
        "partition": seal(chosen),
        "pages": len(ids),
        "eligible": total,
        "pairs": N,
        "languages": list(LANG),
        "tracks": list(TRACKS),
        "arms": list(ARMS),
        "policy": POLICY,
        "jobs": JOBS,
        "case_seconds": 1200,
        "model": {routes.A: bitext.PINS[routes.A]},
        "prompts": routes.PROMPTS,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "desk_help.py",
                "help_pages.py",
                "../examples/help_search.py",
                "../examples/passage_index.py",
                "bitext.py",
                "cqa_trial.py",
                "route_matrix.py",
                "check.py",
                "delivery.py",
                "disconnected_trial.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
                "entity_validation.py",
                "horizon_trial.py",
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
                sys.version,
            ]
        ),
        "population": "First 48 paired topic filenames by salted SHA256. Use direct paragraph text, trimmed to 480 characters, at least 80. Distinct translated titles and bodies. At least three words in each title, title not a literal substring of own paragraph, at least nine positive expanded index hits in each language. Selection does not inspect rank of target.",
        "design": "Query by original help title. Build a fresh in-memory index with and without the source page before selection. Top eight positive matches of expanded index in hashed page order. No forced inclusion, no metadata sent. Rotate three arms, both languages and both catalogues within each page. One isolated server per shard, E5 only. All structured calls previewed. Check diagnostic ask and CLI per arm on first item per shard, language and track.",
        "primary": "Per language compare separate votes (support limit one) with native BM25, E5 reciprocal rank fusion, E5 rank alone, agreement with fusion, and withholding. Candidate task is exact source recovery. Mandatory abstention on removal. Primary paired loss charges 10 per wrong and one per supported omission. Report full and missing separately. Bootstrap paired by page, 2000 draws. Require >=98% precision, >=50% full coverage, zero missing proposals and lower loss than every alternative before considering transfer. No promotion.",
        "timing": "Measure catalogue build and lookup once per query and charge to each call along with preview, inference, transport and resolution. No server cold start. Replay-only controls have no timings. Error, missing trace, overrun or empty success fails the test.",
        "scope": "One new source in two correlated language views. Titles are editorial search proxies. Other pages can be relevant. No user actions, external lookup, release or change of model.",
    }


async def evaluate(client, home, index, title, lang, arm, check):
    started = time.monotonic()
    ids = index.candidates(title)
    require(len(ids) == 8, "Eight suggestions")
    req = index.request(title, ids, lang, dict(POLICY))
    if arm != "separate":
        req["inputs"].pop("retrieval_support_limit")
    if arm == "native":
        req["policy"]["exclude"] = ["embed"]
    pre = await client.tool("preview", request=req)
    require(
        pre["status"] == "preview"
        and not pre["execution"]["models_loaded"]
        and not pre["execution"]["steps_used"],
        "Preview",
    )
    if arm == "separate":
        require(pre["planning"]["retrieval_support_limit"] == 1, "Support preview")
    out = await client.tool("analyze", request=req)
    execution = out["execution"]

    def observe(output):
        if arm == "separate":
            row = cqa_trial.observe(output, req, home)
            resolved = index.resolve(ids, output)
            require(
                resolved
                == (None if row["top"] is None else index.ids[ids[row["top"]]]),
                "Local source",
            )
            return row
        row = routes.observation(output, req, home)
        require(
            row["models"] == ([] if arm == "native" else [routes.A]), "Participants"
        )
        hits = (output.get("result") or {}).get("ranking", [])
        return {
            "top": row["top"],
            "answer": row["answer"],
            "loads": len(row["models"]),
            "votes": [r["ranks"] for r in sorted(hits, key=lambda r: r["index"])],
        }

    row = observe(out)
    elapsed = time.monotonic() - started
    peak = execution.get("peak_tree_rss_kib", 0)
    require(
        0 < elapsed <= POLICY["max_seconds"]
        and (0 < peak <= POLICY["max_mib"] * 1024 if row["loads"] else peak == 0),
        "Cost",
    )
    if check:
        ask = await client.tool(
            "ask",
            instruction=routes.PROMPTS[int(lang == "en")],
            inputs=req["inputs"],
            policy=req["policy"],
            presentation="diagnostic",
        )
        cli = await asyncio.to_thread(routes.transport.cli, req)
        require(observe(ask) == row == observe(cli), "Interface parity")
    return {
        **row,
        "peak": peak,
        "seconds": elapsed,
        "checked": check,
        "input": seal(req["inputs"]),
    }


async def shard(j, engine):
    data = source()
    ids, chosen, _ = sample(data)
    folder = WORK / f"part-{j}"
    folder.mkdir()
    events = folder / "events"
    settings = {
        "PYTHONPATH": str(HERE / "observation") + os.pathsep + os.environ["PYTHONPATH"],
        "MODEL_POOL_TEST_EVENTS": str(events),
        "XDG_RUNTIME_DIR": str(folder),
    }
    expected = Counter({"started": 1, "server": 1})
    files = {}
    with bitext.store([routes.A]) as home, (folder / "logs").open("xb") as logs:
        require(fingerprint() == engine, "Worker drift")
        launch = asyncio.create_subprocess_exec

        async def logged(*args, **kwargs):
            return await launch(*args, stderr=logs, **kwargs)

        with (
            patch.object(asyncio, "create_subprocess_exec", logged),
            patch.dict(os.environ, settings),
        ):
            async with connect(settings, [str(home), str(ROOT)]) as client:
                for i in range(j, N, JOBS):
                    key = chosen[i]
                    for lang in LANG if i % 2 else LANG[::-1]:
                        for track in TRACKS if (i // 2) % 2 else TRACKS[::-1]:
                            start = time.monotonic()
                            index = viewer(
                                data[lang], ids if track == "present" else ids - {key}
                            )
                            duration = time.monotonic() - start
                            title = data[lang][key][0]
                            replies = {}
                            shift = (i + LANG.index(lang) + TRACKS.index(track)) % len(
                                ARMS
                            )
                            for arm in ARMS[shift:] + ARMS[:shift]:
                                row = await evaluate(
                                    client, home, index, title, lang, arm, i == j
                                )
                                replies[arm] = row
                                expected["worker"] += row["loads"] * (
                                    3 if row["checked"] else 1
                                )
                                expected["cli"] += int(row["checked"])
                            wall = time.monotonic() - start
                            require(wall <= 1200, "Case ceiling")
                            path = folder / f"{i:02}-{lang}-{track}.json"
                            save(
                                path,
                                {
                                    "page": seal(key),
                                    "build": duration,
                                    "wall": wall,
                                    "replies": replies,
                                },
                            )
                            files[path.name] = digest(path)
        private = (folder / "logs").read_text()
        require(
            fingerprint() == engine
            and all(t not in private for t in (str(ROOT), str(home)))
            and all(
                pages[key][1] not in private
                for pages in data.values()
                for key in chosen
            ),
            "Log check",
        )
    expected["started"] += expected["worker"] + expected["cli"]
    observed = Counter(events.read_text().splitlines())
    require(observed == expected, "Observer")
    return {"events": observed, "files": files}


def worker(j, engine):
    network()
    return asyncio.run(shard(j, engine))


def run():
    pin = plan()
    require(pin == read(PLAN), "Plan drift")
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        shards = list(pool.map(worker, range(JOBS), [pin["engine"]] * JOBS))
    require(plan() == pin, "Drift")
    save(WORK / "seal", {"plan": digest(PLAN), "shards": shards})


if __name__ == "__main__":
    if sys.argv[1] == "pin":
        save(PLAN, plan())
    elif sys.argv[1] == "run":
        run()
