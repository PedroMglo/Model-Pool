"""Cross-application alignment. Freeze and seal before reading evaluation scores."""

import asyncio
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import bitext as prior
import localization as base
from bitext_score import summary
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from isolation_probe import connect
from olm_review import cli

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.provision import verify_artifacts
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

ROOT = base.ROOT.parent / "cascade"
PLAN = HERE / "cascade-plan.json"
WORK = ROOT / "predictions"
NAMES = ["gnome-logs", "findutils", "meld"]
ARMS = ["lexical", *prior.ARMS, "cascade"]
MARK = "private_cascade_7bd81"


def inventory():
    # Include previous messages when testing for ambiguous or seen text.
    old = json.loads(base.PLAN.read_text())
    seen = set()
    for name in base.NAMES:
        require(
            digest(base.DATA / f"{name}.mo") == old["sources"][name]["dataset"],
            "Previous data drift",
        )
        for pair in base.extract(name)[0].values():
            seen.update(t.casefold() for t in pair)
    with (
        patch.object(base, "DATA", ROOT / "inputs"),
        patch.object(base, "NAMES", NAMES),
    ):
        audit, items = base.inventory()
    for name, rows in items.items():
        keep = {
            key: pair
            for key, pair in rows.items()
            if not any(t.casefold() in seen for t in pair)
        }
        spec = audit[name]
        spec["counts"].update(eligible=len(keep), seen=len(rows) - len(keep))
        spec["partition"] = seal(list(base.groups(keep)))
        items[name] = keep
    return audit, items


def policy(arm):
    if arm not in prior.ENCODERS:
        return prior.POLICY
    return {**prior.POLICY, "exclude_models": [k for k in prior.ENCODERS if k != arm]}


def freeze():
    verify()
    network()
    require(os.getenv("MODEL_POOL_CONSUMER") == "cascade", "Consumer")
    sources, _ = inventory()
    for name in prior.ENCODERS:
        info = verify_artifacts(name)
        require(
            info["status"] == "ok" and info["revision"] == prior.PINS[name], "Weights"
        )
    return {
        "protocol": LOCK,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "cascade_trial.py",
                "localization.py",
                "localization-plan.json",
                "bitext.py",
                "bitext_score.py",
                "check.py",
                "retrieval_diagnostic.py",
                "olm_review.py",
                "isolation_probe.py",
                "disconnected_trial.py",
            )
        },
        "sources": sources,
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
        "engines": dict.fromkeys(ARMS[1:], fingerprint()),
        "models": {k: prior.PINS[k] for k in prior.ENCODERS},
        "policy": prior.POLICY,
        "case_seconds": 1200,
        "prompts": prior.PROMPTS,
        "configurations": {k: policy(k) for k in ARMS[1:]},
        "scope": "Supplement. Installed public UI catalogues, English to Portuguese. One group per application. Exclude prior text on either side, plurals, identical, overlong, nonprintable and ambiguous pairs. All eligible pairs, no training or tuning. No redistribution of text.",
        "method": "Balanced blocks up to 128, sorted by hash independently on each side. Rotate per block. Jaccard reference, E5, MiniLM, mean cosine, strict consensus, conditional cascade. Pool overflow. Same installation, E5 or MiniLM ablated via request policy. Link F1, precision and coverage. Compare each against all alternatives per application.",
        "audit": "Preview, deny both encoders and analyze each model arm. First block of each source and method also via ask PT/EN and CLI. Charge end-to-end to the block. Check steps, memory, coordinates, identity, provenance, execution markers and parity. One session, external network disabled.",
    }


def validate(out, left, right, arm):
    mode = "reciprocal" if arm in prior.ENCODERS else arm
    if out["status"] != "ok":
        require(
            not out.get("result") and not out["execution"]["generative_calls"],
            "Unexpected partial",
        )
        return {"error": out.get("error", {}).get("code", out["status"]), "links": []}
    names = [arm] if mode == "reciprocal" else prior.ENCODERS
    r = out["result"]
    proof = {}
    if mode == "cascade":
        review = r["review"]
        names = list(r["representations"])
        require(
            names == prior.ENCODERS[: len(names)]
            and names
            and review["primary"] == names[0],
            "Cascade order",
        )
        require((len(names) == 2) == (review["reason"] == "reviewed"), "Escalation")
        require(
            len(r["alignments"])
            == review["initial"] - review["conflicts"] + review["added"],
            "Link audit",
        )
        proof = {
            "review": review,
            "added": [
                [h["source"]["line"] - 1, h["target"]["line"] - 1]
                for h in r["alignments"]
                if h["stage"] == "review"
            ],
        }
        require(len(proof["added"]) == review["added"], "Stage count")
        if len(names) == 1:
            out = {
                **out,
                "result": {**r, "representation_id": r["representations"][names[0]]},
            }
    checked = prior.check(out, left, right, names, mode)
    return {**checked, **proof}


async def measure(client, home, arm, left, right, audit, private):
    if arm == "lexical":
        start = time.monotonic()
        links = prior.lexical(left, right)
        return {"links": links, "seconds": time.monotonic() - start}
    refs = []
    try:
        for i, col in enumerate((left, right)):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(grant(path, ttl=prior.CASE_SECONDS)["file_ref"])
        args = {
            "file_refs": refs,
            "inputs": {
                "alignment_overflow": "pool",
                "alignment_mode": "reciprocal" if arm in prior.ENCODERS else arm,
            },
            "policy": policy(arm),
        }
        req = {"capabilities": ["align"], **args}
        plan = await client.tool("preview", request=req)
        steps = [n for n in plan["planning"]["graph"] if n["capability"] == "embed"]
        names = [arm] if arm in prior.ENCODERS else prior.ENCODERS
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and [n["provider"]["id"] for n in steps]
            == [k for k in names for _ in range(2)]
            and sum(n["condition"] == "unresolved_pairs" for n in steps)
            == (2 if arm == "cascade" else 0),
            "Plan",
        )
        if len(names) == 1:
            require(
                all(
                    any(
                        c["reason"] == "excluded_model"
                        for c in n["comparison"]["rejected"]
                    )
                    for n in steps
                ),
                "Model exclusion",
            )
        denied = await client.tool(
            "analyze",
            request={
                **req,
                "policy": {**prior.POLICY, "exclude_models": prior.ENCODERS},
            },
        )
        require(
            denied.get("error", {}).get("code") == "model_excluded"
            and not denied.get("result")
            and denied["execution"]["models_loaded"] == 0
            and not denied["execution"]["generative_calls"]
            and not denied["execution"]["steps"],
            "Denied model ran",
        )
        start = time.monotonic()
        out = await client.tool("analyze", request=req)
        elapsed = time.monotonic() - start
        row = validate(out, left, right, arm)
        row.update(seconds=elapsed, denied=True)
        if audit:
            others = [
                await client.tool(
                    "ask", **args, instruction=q, presentation="diagnostic"
                )
                for q in prior.PROMPTS
            ]
            others.append(await asyncio.to_thread(cli, req))
            require(not any(k in json.dumps(others) for k in private), "CLI disclosure")
            row["parity"] = []
            for other in others:
                check = validate(other, left, right, arm)
                row["parity"].append(
                    out["status"] == other["status"] == "ok"
                    and check["links"] == row["links"]
                    and check.get("review") == row.get("review")
                )
        return row
    finally:
        for token in refs:
            revoke(token)


async def generate(home, probe=False):
    started = time.monotonic()
    network()
    if probe:
        items = {
            "synthetic": {
                str(i): (s, s)
                for i, s in enumerate(["small red car", "green boat", "cats", "cats"])
            }
        }
    else:
        pin = freeze()
        require(pin == json.loads(PLAN.read_text()), "Drift")
        WORK.mkdir()
        _, items = inventory()
    (home / MARK).write_text(MARK)
    private = [MARK, str(home), str(ROOT)]
    launch = asyncio.create_subprocess_exec
    files = {}
    with (home / "server.log").open("xb") as log:

        async def logged(*args, **kwargs):
            return await launch(*args, stderr=log, **kwargs)

        with patch.object(asyncio, "create_subprocess_exec", logged):
            async with connect({}, private) as client:
                info = await client.tool("capabilities")
                require(
                    "exclude_models" in info
                    and "cascade" in info["contracts"]["align"]["alignment_mode"],
                    "Discovery",
                )
                overhead = time.monotonic() - started
                serial = 0
                for name, rows in items.items():
                    for idx, a, b in base.groups(rows):
                        for arm in ARMS[serial:] + ARMS[:serial]:
                            start = time.monotonic()
                            row = await measure(
                                client,
                                home,
                                arm,
                                [rows[k][0] for k in a],
                                [rows[k][1] for k in b],
                                idx == 0 and not probe,
                                private,
                            )
                            row["elapsed"] = time.monotonic() - start
                            file = f"{name}-{idx}-{arm}.json"
                            if probe:
                                print(
                                    arm, row.get("error"), row.get("review"), flush=True
                                )
                            else:
                                with (WORK / file).open("x") as stream:
                                    json.dump(row, stream, allow_nan=False)
                                files[file] = digest(WORK / file)
                                print(file, file=sys.stderr, flush=True)
                        serial = (serial + 1) % len(ARMS)
        log.flush()
        require(
            not any(k in (home / "server.log").read_text() for k in private),
            "Log disclosure",
        )
    if not probe:
        require(pin == freeze(), "Final drift")
        with (WORK / "seal").open("x") as stream:
            json.dump(
                {"plan": digest(PLAN), "files": files, "overhead": overhead},
                stream,
                sort_keys=True,
            )


def score():
    start = time.monotonic()
    receipt = json.loads((WORK / "seal").read_text())
    pin = freeze()
    files = receipt["files"]
    require(
        receipt["plan"] == digest(PLAN)
        and pin == json.loads(PLAN.read_text())
        and all(digest(WORK / k) == v for k, v in files.items()),
        "Seal",
    )
    _, items = inventory()
    results, used = {}, set()
    for name, rows in items.items():
        durations = Counter()
        methods, hits, errors, hashes, delta = {}, {}, {}, {}, {}
        stages = Counter()
        for arm in ARMS:
            records = []
            for idx, a, b in base.groups(rows):
                file = f"{name}-{idx}-{arm}.json"
                hashes[file] = files[file]
                used.add(file)
                row = json.loads((WORK / file).read_text())
                records.append((a, b, row))
                durations[idx] += row["elapsed"]
                if "review" in row:
                    rev = row["review"]
                    stages.update(
                        {
                            rev["reason"]: 1,
                            "initial": rev["initial"],
                            "conflicts": rev["conflicts"],
                            "added": rev["added"],
                            "added_correct": sum(a[i] == b[j] for i, j in row["added"]),
                        }
                    )
            metrics, hits[arm], errors[arm] = summary(records, arm != "lexical")
            metrics.update(
                batches=len(records),
                denied=sum(r.get("denied", False) for _, _, r in records),
            )
            methods[arm] = metrics
        for arm in ARMS[1:]:
            delta[arm] = {
                other: {
                    "gained": len(hits[arm] - hits[other]),
                    "lost": len(hits[other] - hits[arm]),
                    "new_errors": len(errors[arm] - errors[other]),
                    "shared_errors": len(errors[arm] & errors[other]),
                    "avoided_errors": len(errors[other] - errors[arm]),
                }
                for other in ARMS
                if other != arm
            }
        results[name] = {
            "evidence": seal(hashes),
            "methods": methods,
            "delta": delta,
            "stages": dict(stages),
            "longest_batch": max(durations.values()),
        }
    require(used == set(files), "Incomplete scope")
    longest = (
        max(row["longest_batch"] for row in results.values())
        + receipt["overhead"]
        + time.monotonic()
        - start
    )
    require(longest < pin["case_seconds"], "Deadline")
    return {
        "receipt": pin,
        "seal": digest(WORK / "seal"),
        "max_case": longest,
        "results": results,
    }


if __name__ == "__main__":
    with (
        prior.store(prior.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
    ):
        action = sys.argv[1]
        if action in ("probe", "run"):
            asyncio.run(generate(home, action == "probe"))
        elif action in ("plan", "score"):
            print(
                json.dumps(
                    freeze() if action == "plan" else score(), indent=2, allow_nan=False
                )
            )
        else:
            raise ValueError("Unexpected action")
