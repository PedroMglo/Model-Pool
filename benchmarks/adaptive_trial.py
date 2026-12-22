"""Evaluate the frozen adaptive aligner in fresh applications with all controls."""

import asyncio
import json
import os
import sys
import time
from collections import Counter
from unittest.mock import patch

import assignment_trial as runner
import bitext
import link_cost_trial as cost
from check import HERE, digest, require
from isolation_probe import connect
from olm_review import cli

from model_pool_mcp.alignment_policy import selection
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

ROOT = cost.ROOT.parent / "adaptive"
PLAN = HERE / "adaptive-plan.json"
PROFILE = HERE.parent / "src/model_pool_mcp/alignment_profile.json"
WORK = ROOT / "predictions"
NAMES = ["gnome-clocks", "grep", "kdialog"]
ARMS = [*runner.ARMS, "adaptive"]
PRIOR = (*cost.PREVIOUS, (cost.PLAN, cost.ROOT / "inputs"))
ORIGINAL = runner.measure
PRICE = 10


def read(path):
    return json.loads(path.read_text())


def inventory():
    with patch.multiple(cost, ROOT=ROOT, NAMES=NAMES, PREVIOUS=PRIOR):
        return cost.inventory()


def freeze():
    pin = cost.freeze()
    pin["sources"], _ = inventory()
    pin["helpers"].update(
        {
            k: digest(HERE / k)
            for k in (
                "adaptive_trial.py",
                "link-cost-plan.json",
                "alignment_calibration.py",
            )
        }
    )
    pin["engines"]["adaptive"] = pin["engines"]["assignment"]
    pin["configurations"]["adaptive"] = pin["policy"]
    pin["selection"] = selection(PRICE)
    info = read(PROFILE)
    require(
        pin["selection"]["profile"] == digest(PROFILE)
        and info["adapter"] == pin["helpers"]["alignment_calibration.py"]
        and all(digest(HERE / "results" / k) == v for k, v in info["inputs"].items()),
        "Calibration",
    )
    pin["method"] = pin["method"].replace("nine earlier", "twelve earlier")
    pin["method"] += (
        " Adaptive with fixed error cost 10. Recover primary reciprocal proposals from centered mean only at unused assignment endpoints. Calibration on six previously evaluated applications. Secondary prices only rescore fixed predictions without changing the engine price. One process and network namespace per application, potentially concurrent, rotated arm order, both complete and missing views in the case budget. Audit every block in both languages and CLI. Report initial complete and subsequent missing views separately, without inferring a warm-up effect. Never pool controls as independent sources."
    )
    return pin


def validate(out, left, right):
    row = bitext.check(out, left, right, bitext.ENCODERS, "adaptive")
    if row.get("error"):
        return row
    r = out["result"]
    stats = r["review"]
    policy = selection(PRICE)
    require(r["selection"] == policy and stats["assignment_evaluated"], "Policy drift")
    groups = {}
    for hit in r["alignments"]:
        k = hit["stage"]
        require(k in policy["eligible"], "Unapproved tier")
        gap = hit.get("exchange_loss_micros")
        require(
            0 < gap <= 500000 if k == "assignment" else gap is None, "Exchange loss"
        )
        groups.setdefault(k, []).append(
            [hit["source"]["line"] - 1, hit["target"]["line"] - 1]
        )
    require(
        stats["accepted"] == {k: len(groups.get(k, [])) for k in policy["eligible"]},
        "Tier count",
    )
    return {**row, "groups": groups, "conflicts": stats["conflicts"]}


async def measure(client, home, arm, left, right, audit, private):
    if arm != "adaptive":
        return await ORIGINAL(client, home, arm, left, right, audit, private)
    require(audit, "Expected one block per application")
    refs = []
    try:
        for i, col in enumerate((left, right)):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(grant(path, ttl=bitext.CASE_SECONDS)["file_ref"])
        args = {
            "file_refs": refs,
            "inputs": {
                "alignment_overflow": "pool",
                "alignment_mode": arm,
                "alignment_error_cost": PRICE,
            },
            "policy": bitext.POLICY,
        }
        req = {"capabilities": ["align"], **args}
        pre = await client.tool("preview", request=req)
        steps = [n for n in pre["planning"]["graph"] if n["capability"] == "embed"]
        require(
            pre["status"] == "preview"
            and not pre["execution"]["steps"]
            and pre["planning"]["alignment_selection"] == selection(PRICE)
            and [n["provider"]["id"] for n in steps]
            == [k for k in bitext.ENCODERS for _ in range(2)],
            "Preview",
        )
        need = 2 * sum((len(x) + 15) // 16 for x in (left, right)) + 1
        for changes, code in (
            ({"max_steps": need - 1}, "step_budget"),
            *[({"exclude_models": [k]}, "model_excluded") for k in bitext.ENCODERS],
            ({"risk": "critical"}, "independent_verification_unavailable"),
        ):
            out = await client.tool(
                "analyze", request={**req, "policy": {**bitext.POLICY, **changes}}
            )
            ex = out["execution"]
            require(
                out.get("error", {}).get("code") == code
                and not out.get("result")
                and not ex["models_loaded"]
                and not ex["generative_calls"]
                and not ex["steps"],
                "Refusal " + code,
            )
        tick = time.monotonic()
        out = await client.tool("analyze", request=req)
        seconds = time.monotonic() - tick
        row = validate(out, left, right)
        others = [
            await client.tool("ask", **args, instruction=q, presentation="diagnostic")
            for q in bitext.PROMPTS
        ]
        others.append(await asyncio.to_thread(cli, req))
        require(not any(k in json.dumps(others) for k in private), "CLI disclosure")
        parity = []
        for other in others:
            checked = validate(other, left, right)
            parity.append(
                other["status"] == out["status"] == "ok"
                and checked["links"] == row["links"]
                and other["result"] == out["result"]
            )
        return {
            **row,
            "seconds": seconds,
            "denied": True,
            "parity": parity,
            "controls": 4,
        }
    finally:
        for ref in refs:
            revoke(ref)


async def probe(home):
    items = ["red apple", "green banana", "car", "car"]
    async with connect({}, [str(home)]) as client:
        row = await measure(
            client, home, "adaptive", items, items[::-1], True, [str(home)]
        )
        print(
            row.get("error"), row.get("parity"), len(row["links"]), row.get("controls")
        )


def execution(home, name):
    require(name in NAMES, "Source")

    def subset():
        spec, items = inventory()
        return spec, {name: items[name]}

    idx = NAMES.index(name) * 2
    with patch.multiple(
        runner,
        ROOT=ROOT,
        WORK=WORK / name,
        PLAN=PLAN,
        ARMS=ARMS[idx:] + ARMS[:idx],
        inventory=subset,
        freeze=freeze,
        measure=measure,
    ):
        asyncio.run(runner.generate(home))


def score():
    start = time.monotonic()
    pin = freeze()
    require(pin == read(PLAN), "Frozen engine")
    jobs = {k: read(WORK / k / "seal") for k in NAMES}
    _, items = inventory()
    results = {"results": {}, "stress": {}}
    longest = 0
    for name, rows in items.items():
        job = jobs[name]
        files = job["files"]
        folder = WORK / name
        require(
            job["plan"] == digest(PLAN)
            and all(digest(folder / f) == v for f, v in files.items()),
            "Seal drift",
        )
        used = set()
        elapsed = job["overhead"]
        with patch.multiple(runner, ARMS=ARMS, WORK=folder):
            for tag, key in (("complete", "results"), ("missing", "stress")):
                group = runner.score_group(name, tag, rows, files, used)
                elapsed += group["longest_batch"]
                group["loss"] = {k: cost.price(r) for k, r in group["methods"].items()}
                group["defer_all"] = group["methods"]["lexical"]["targets"]
                group["controls"] = 0
                counts = Counter()
                for kind, i, left, right in runner.groups(rows):
                    if tag != kind:
                        continue
                    rec = read(folder / f"{name}-{tag}-{i}-adaptive.json")
                    group["controls"] += rec["controls"]
                    for tier, edges in rec.get("groups", {}).items():
                        counts[tier] += len(edges)
                        counts[tier + "_correct"] += sum(
                            left[x] == right[y] for x, y in edges
                        )
                group["tiers"] = dict(counts)
                results[key][name] = group
        require(used == set(files), "Population")
        longest = max(longest, elapsed)
    longest += time.monotonic() - start
    require(longest < pin["case_seconds"], "Deadline")
    return {
        "receipt": pin,
        "seal": seal({k: digest(WORK / k / "seal") for k in NAMES}),
        "max_case": longest,
        **results,
    }


def main():
    with (
        bitext.store(bitext.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
    ):
        action = sys.argv[1]
        if action == "probe":
            asyncio.run(probe(home))
        elif action == "run":
            execution(home, sys.argv[2])
        else:
            require(action in ("plan", "score"), "Action")
            print(
                json.dumps(
                    freeze() if action == "plan" else score(), indent=2, allow_nan=False
                )
            )


if __name__ == "__main__":
    main()
