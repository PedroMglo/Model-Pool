"""Cross over alignment guards with partial and absent translation overlap."""

import asyncio
import json
import os
import sys
import time
from unittest.mock import patch

import adaptive_trial as study
import assignment_trial as runner
import bitext
import distractors_trial as last
from cascade_effect import predictions, read
from check import HERE, digest, require
from isolation_probe import connect
from olm_review import cli

from model_pool_mcp.alignment_policy import selection
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

NAMES = ["gnome-bluetooth-3.0", "sed", "kconfigwidgets6"]
ROOT = last.ROOT.parent / "overlap"
WORK = ROOT / "predictions"
PRIOR = (*last.PRIOR, (last.PLAN, last.ROOT / "inputs"))
PLAN = HERE / "overlap-plan.json"
ARMS = [*study.ARMS, "guarded"]
GUARD = selection(10, "overlap")
BASE = runner.groups


def groups(rows):
    (_, i, left, right), _ = last.groups(rows)
    yield "partial", i, left, right
    sources = sorted(rows, key=lambda k: seal(["empty", k]))
    mid = len(sources) // 2
    yield (
        "disjoint",
        i,
        sorted(sources[:mid]),
        sorted(sources[mid:], key=lambda k: seal(["target", k])),
    )


def inventory():
    with (
        patch.object(runner, "groups", BASE),
        patch.multiple(study, ROOT=ROOT, NAMES=NAMES, PRIOR=PRIOR),
    ):
        spec, items = study.inventory()
    for name, rows in items.items():
        parts = list(groups(rows))
        spec[name]["partition"] = seal(parts)
        spec[name]["views"] = {
            tag: {
                "sources": len(a),
                "candidates": len(b),
                "available": len(set(a) & set(b)),
            }
            for tag, _, a, b in parts
        }
    return spec, items


def freeze():
    with patch.object(runner, "groups", BASE):
        pin = study.freeze()
    pin["sources"], _ = inventory()
    pin["engines"]["guarded"] = pin["engines"]["adaptive"]
    pin["configurations"]["guarded"] = pin["policy"]
    pin["guarded"] = GUARD
    pin["prices"] = [10]
    for f in (
        "overlap_trial.py",
        "distractors_trial.py",
        "distractors-plan.json",
        "adaptive-plan.json",
        "cascade_effect.py",
        "abstention_dev.py",
        "abstention_study.py",
        "results/abstention-dev.json",
    ):
        pin["helpers"][f] = digest(HERE / f)
    pin["method"] = (
        "Exclude both sides of eighteen earlier catalogs. Each application is one origin. Primary partial uses the equal-length distractors rule from distractors-plan.json. "
        "Diagnostic disjoint uses the first half by hash as sources and translations of the remainder as targets. No true partners. Do not pool views. "
        "Eight previous arms unchanged, plus adaptive at price 10 with overlap guard. Compare loss = ten times errors plus omitted available translations, precision and coverage on partial. "
        "Count links on disjoint. A missing denominator has no precision or recall estimate. Keep failures distinct from explicit abstention. Report the marginal changes vs adaptive. "
        "One isolated process per application, potentially concurrent, rotate arms, partial first. Both views in the case budget. No inference about warmup."
    )
    pin["audit"] = (
        "Discovery, preview and exclusion per model arm, both single exclusions plus budget and risk for guarded. Analyze, ask in PT and EN, CLI parity including abstentions. No access to references for scoring until all predictions sealed."
    )
    return pin


def validate(out, left, right, arm, names):
    ex = out["execution"]
    if out["status"] == "abstain":
        failure = out["failure_trace"]
        code = out["error"]["code"]
        allowed = {"ambiguous_alignment"}
        if arm == "guarded":
            allowed.add("insufficient_alignment_support")
        require(
            code in allowed
            and failure["code"] == code
            and not out.get("result")
            and not out.get("evidence")
            and not ex["generative_calls"]
            and not failure["worker_errors"]
            and failure["worker_attempts"] == 2 * len(names)
            and ex["models_loaded"] == 2 * len(names)
            and 0 < ex["peak_tree_rss_kib"] <= bitext.POLICY["max_mib"] * 1024
            and ex["steps_used"]
            == len(failure["charged_steps"])
            == 1 + len(names) * sum((len(x) + 15) // 16 for x in (left, right)),
            "Untraced abstention",
        )
        return {
            "links": [],
            "abstention": code,
            "steps": ex["steps_used"],
            "peak": ex["peak_tree_rss_kib"],
            "loads": ex["models_loaded"],
        }
    if arm == "adaptive":
        return study.validate(out, left, right)
    if arm == "guarded":
        row = bitext.check(out, left, right, names, "adaptive")
        if "error" in row:
            return row
        r = out["result"]
        support = r["review"]["support"]
        require(
            r["selection"] == GUARD
            and support["required"] == max(3, (max(len(left), len(right)) + 7) // 8)
            and support["observed"] >= support["required"]
            and support["rejected"] >= 0,
            "Guard",
        )
        return {**row, "support": support}
    if arm == "assignment":
        return runner.validate(out, left, right)
    return runner.main.validate(out, left, right, arm)


async def measure(client, home, arm, left, right, audit, private):
    if arm == "lexical":
        return await runner.main.measure(client, home, arm, left, right, audit, private)
    require(audit, "Parity required")
    refs = []
    try:
        for i, col in enumerate((left, right)):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(grant(path, ttl=bitext.CASE_SECONDS)["file_ref"])
        names = [arm] if arm in bitext.ENCODERS else bitext.ENCODERS
        inputs = {
            "alignment_mode": "reciprocal" if len(names) == 1 else arm,
            "alignment_overflow": "pool",
        }
        if arm in ("adaptive", "guarded"):
            inputs.update(alignment_mode="adaptive", alignment_error_cost=10)
        if arm == "guarded":
            inputs["alignment_guard"] = "overlap"
        args = {"file_refs": refs, "inputs": inputs, "policy": runner.main.policy(arm)}
        req = {"capabilities": ["align"], **args}
        pre = await client.tool("preview", request=req)
        steps = [n for n in pre["planning"]["graph"] if n["capability"] == "embed"]
        require(
            pre["status"] == "preview"
            and not pre["execution"]["steps"]
            and [n["provider"]["id"] for n in steps]
            == [k for k in names for _ in range(2)],
            "Preview",
        )
        denials = [({"exclude_models": bitext.ENCODERS}, "model_excluded")]
        if arm == "guarded":
            require(pre["planning"]["alignment_selection"] == GUARD, "Guard preview")
            denials = [({"exclude_models": [k]}, "model_excluded") for k in names] + [
                (
                    {"max_steps": 2 * sum((len(x) + 15) // 16 for x in (left, right))},
                    "step_budget",
                ),
                ({"risk": "critical"}, "independent_verification_unavailable"),
            ]
        for changes, code in denials:
            rejected = await client.tool(
                "analyze", request={**req, "policy": {**bitext.POLICY, **changes}}
            )
            ex = rejected["execution"]
            require(
                rejected.get("error", {}).get("code") == code
                and not rejected.get("result")
                and ex["models_loaded"] == 0
                and not ex["steps"]
                and not ex["generative_calls"],
                "Control",
            )
        start = time.monotonic()
        out = await client.tool("analyze", request=req)
        seconds = time.monotonic() - start
        row = validate(out, left, right, arm, names)
        others = [
            await client.tool("ask", **args, instruction=q, presentation="diagnostic")
            for q in bitext.PROMPTS
        ]
        others.append(await asyncio.to_thread(cli, req))
        require(not any(s in json.dumps(others) for s in private), "CLI disclosure")
        parity = []
        for other in others:
            checked = validate(other, left, right, arm, names)
            parity.append(
                other["status"] == out["status"]
                and row.get("abstention") == checked.get("abstention")
                and checked["links"] == row["links"]
                and out.get("result") == other.get("result")
            )
        return {
            **row,
            "seconds": seconds,
            "denied": True,
            "controls": len(denials),
            "parity": parity,
        }
    finally:
        for ref in refs:
            revoke(ref)


def run(home, name):
    require(name in NAMES, "Origin")

    def subset():
        spec, items = inventory()
        return spec, {name: items[name]}

    idx = NAMES.index(name) * 3
    with patch.multiple(
        runner,
        ROOT=ROOT,
        WORK=WORK / name,
        PLAN=PLAN,
        ARMS=ARMS[idx:] + ARMS[:idx],
        groups=groups,
        inventory=subset,
        freeze=freeze,
        measure=measure,
    ):
        asyncio.run(runner.generate(home))


async def probe(home):
    async with connect({}, [str(home)]) as client:
        for values in (["apple", "book", "blue", "tree"], ["boat"] * 4):
            row = await measure(
                client, home, "guarded", values, values[::-1], True, [str(home)]
            )
            print(
                row.get("abstention"),
                row["parity"],
                row["controls"],
                len(row["links"]),
                flush=True,
            )


def summarize(left, right, records):
    available = set(left) & set(right)
    methods = {}
    for arm, row in records.items():
        metrics, hits, errors = runner.summary([(left, right, row)], arm != "lexical")
        targets = len(available)
        wrong = len(errors)
        n = metrics["accepted"]
        metrics.update(
            targets=targets,
            candidates=len(right),
            batches=1,
            denied=int(row.get("denied", False)),
            controls=row.get("controls", 0),
            abstention=row.get("abstention"),
            support=row.get("support"),
            recall=len(hits) / targets if targets else None,
            f1=2 * len(hits) / (targets + n) if targets + n else None,
            loss=None
            if row.get("error")
            else 10 * wrong + targets - n + metrics["false_on_missing"],
        )
        methods[arm] = metrics
    baseline = records["adaptive"]
    guarded = records["guarded"]
    changes = None
    if not baseline.get("error") and not guarded.get("error"):
        old = set(map(tuple, baseline["links"]))
        current = set(map(tuple, guarded["links"]))
        require(current <= old, "Guard introduced a link")
        removed = old - current
        if not guarded.get("abstention"):
            require(len(removed) == guarded["support"]["rejected"], "Rejection count")
        changes = {
            "withheld": len(removed),
            "lost_correct": sum(left[i] == right[j] for i, j in removed),
            "avoided_wrong": sum(left[i] != right[j] for i, j in removed),
            "avoided_on_missing": sum(left[i] not in available for i, j in removed),
            "loss_change": methods["guarded"]["loss"] - methods["adaptive"]["loss"],
        }
    return {"methods": methods, "effect": changes, "defer_all": len(available)}


def score():
    start = time.monotonic()
    pin = freeze()
    require(pin == read(PLAN), "Plan drift")
    jobs = {k: predictions(WORK / k, PLAN) for k in NAMES}
    _, items = inventory()
    longest = 0
    views = {"partial": {}, "disjoint": {}}
    for name, rows in items.items():
        used = set()
        job = jobs[name]
        elapsed = job["overhead"]
        for tag, i, left, right in groups(rows):
            records, hashes = {}, {}
            for arm in ARMS:
                filename = f"{name}-{tag}-{i}-{arm}.json"
                hashes[filename] = job["files"][filename]
                used.add(filename)
                records[arm] = read(WORK / name / filename)
                elapsed += records[arm]["elapsed"]
            views[tag][name] = {
                **summarize(left, right, records),
                "evidence": seal(hashes),
            }
        require(used == set(job["files"]), "Extra predictions")
        longest = max(longest, elapsed)
    longest += time.monotonic() - start
    require(longest < pin["case_seconds"], "Deadline")
    return {
        "receipt": pin,
        "seal": seal({k: digest(WORK / k / "seal") for k in NAMES}),
        "max_case": longest,
        **views,
    }


if __name__ == "__main__":
    with (
        bitext.store(bitext.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
    ):
        action = sys.argv[1]
        if action == "probe":
            asyncio.run(probe(home))
        elif action == "run":
            run(home, sys.argv[2])
        else:
            require(action in ("plan", "score"), "Action")
            print(
                json.dumps(
                    freeze() if action == "plan" else score(), indent=2, allow_nan=False
                )
            )
