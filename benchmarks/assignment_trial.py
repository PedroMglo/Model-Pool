"""Pre-registered one-to-one assignment, plus a paired missing-target stress test."""

import asyncio
import json
import os
import sys
import time
from collections import Counter
from unittest.mock import patch

import bitext as prior
import cascade_trial as main
import localization as base
from bitext_score import summary
from check import HERE, digest, require
from disconnected_trial import network
from isolation_probe import connect
from olm_review import cli

from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

ROOT = base.ROOT.parent / "assignment"
PLAN = HERE / "assignment-plan.json"
WORK = ROOT / "predictions"
NAMES = ["gnome-contacts", "diffutils", "konsole"]
ARMS = [*main.ARMS, "assignment"]
MARK = "private_assignment_f2c9"


def groups(rows):
    for idx, a, b in base.groups(rows):
        yield "complete", idx, a, b
        yield "missing", idx, a, [key for j, key in enumerate(b) if j % 5]


def inventory():
    seen = set()
    for prior_plan, folder, names in (
        (base.PLAN, base.DATA, base.NAMES),
        (main.PLAN, main.ROOT / "inputs", main.NAMES),
    ):
        old = json.loads(prior_plan.read_text())
        with patch.object(base, "DATA", folder):
            for name in names:
                require(
                    digest(folder / f"{name}.mo") == old["sources"][name]["dataset"],
                    "Prior corpus",
                )
                for pair in base.extract(name)[0].values():
                    seen.update(s.casefold() for s in pair)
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
        spec["partition"] = seal(list(groups(keep)))
        items[name] = keep
    return audit, items


def freeze():
    pin = main.freeze()
    pin["sources"], _ = inventory()
    for key in (
        "assignment_trial.py",
        "assignment_dev.py",
        "assignment_calibrate.py",
        "results/assignment-calibration.json",
        "cascade-plan.json",
    ):
        pin["helpers"][key] = digest(HERE / key)
    pin["engines"]["assignment"] = pin["engines"]["cascade"]
    pin["configurations"]["assignment"] = main.policy("assignment")
    pin["method"] += (
        " Add assignment (four neighbours, minimum loss 40000 millionths or any positive loss with reciprocal agreement). Exclude six earlier catalogues. Repeat each block without targets at zero-based indices divisible by five. Stress is paired with complete, never an independent replication."
    )
    return pin


def validate(out, left, right):
    if out["status"] != "ok":
        return main.validate(out, left, right, "assignment")
    r = out["result"]
    rev = r["review"]
    names = list(r["representations"])
    require(
        names == prior.ENCODERS[: len(names)]
        and names
        and rev["primary"] == names[0]
        and (len(names) == 2) == (rev["reason"] == "reviewed"),
        "Escalation",
    )
    added = []
    for h in r["alignments"]:
        if h["stage"] == "review":
            require(0 < h["exchange_loss_micros"] <= 500000 and len(names) == 2, "Loss")
            added.append([h["source"]["line"] - 1, h["target"]["line"] - 1])
        else:
            require(
                h["stage"] == "anchor" and "exchange_loss_micros" not in h, "Anchor"
            )
    require(
        len(added) == rev["added"]
        and len(r["alignments"]) == rev["initial"] - rev["conflicts"] + len(added),
        "Stage accounting",
    )
    if len(names) == 1:
        out = {
            **out,
            "result": {**r, "representation_id": r["representations"][names[0]]},
        }
    return {
        **prior.check(out, left, right, names, "assignment"),
        "review": rev,
        "added": added,
    }


async def measure(client, home, arm, left, right, audit, private):
    if arm != "assignment":
        return await main.measure(client, home, arm, left, right, audit, private)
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
                "alignment_mode": arm,
            },
            "policy": main.policy(arm),
        }
        req = {"capabilities": ["align"], **args}
        plan = await client.tool("preview", request=req)
        steps = [n for n in plan["planning"]["graph"] if n["capability"] == "embed"]
        names = prior.ENCODERS
        require(
            plan["status"] == "preview"
            and not plan["execution"]["steps"]
            and [n["provider"]["id"] for n in steps]
            == [k for k in names for _ in range(2)]
            and sum(n["condition"] == "unresolved_pairs" for n in steps) == 2,
            "Plan",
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
        row = validate(out, left, right)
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
                check = validate(other, left, right)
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
                    and "assignment" in info["contracts"]["align"]["alignment_mode"],
                    "Discovery",
                )
                overhead = time.monotonic() - started
                serial = 0
                for name, rows in items.items():
                    for track, idx, a, b in groups(rows):
                        for arm in (
                            ["assignment"] if probe else ARMS[serial:] + ARMS[:serial]
                        ):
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
                            file = f"{name}-{track}-{idx}-{arm}.json"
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


def score_group(name, track, rows, files, used):
    durations = Counter()
    methods, hits, errors, hashes, delta, stages = {}, {}, {}, {}, {}, {}
    for arm in ARMS:
        records = []
        progress = Counter()
        for kind, idx, a, b in groups(rows):
            if track != kind:
                continue
            file = f"{name}-{track}-{idx}-{arm}.json"
            hashes[file] = files[file]
            used.add(file)
            row = json.loads((WORK / file).read_text())
            records.append((a, b, row))
            durations[idx] += row["elapsed"]
            if "review" in row:
                rev = row["review"]
                progress.update(
                    {
                        rev["reason"]: 1,
                        "initial": rev["initial"],
                        "conflicts": rev["conflicts"],
                        "added": rev["added"],
                        "added_correct": sum(a[i] == b[j] for i, j in row["added"]),
                    }
                )
        if progress:
            stages[arm] = dict(progress)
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
    unique = {
        k: len(hits[k] - set().union(*(v for n, v in hits.items() if k != n)))
        for k in ARMS
    }
    return {
        "evidence": seal(hashes),
        "methods": methods,
        "unique": unique,
        "delta": delta,
        "stages": stages,
        "longest_batch": max(durations.values()),
    }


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

    stress = {}
    for name, rows in items.items():
        results[name] = score_group(name, "complete", rows, files, used)
        stress[name] = score_group(name, "missing", rows, files, used)
    require(used == set(files), "Incomplete scope")
    longest = (
        max(
            row["longest_batch"] + stress[name]["longest_batch"]
            for name, row in results.items()
        )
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
        "stress": stress,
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
