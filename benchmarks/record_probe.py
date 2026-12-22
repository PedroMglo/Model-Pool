"""Direct MCP replay for unordered field evidence with real local encoders."""

import asyncio
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import option_fields as f
import option_fields_score as source
from check import HERE, LOCK, call, digest, require

b = f.b
ARM = "e5-small"
RULE = {"size": 4, "minimum": 4}
ROOT = b.BASE / "record-check"
PLAN = HERE / "record-check-plan.json"
ORIGINAL = HERE / "results/option-fields.json"
JOBS = 3


def validate(out, left, right, arm, spec):
    names = b.bitext.ENCODERS if arm == "consensus" else [arm]
    ex = out["execution"]
    need = len(names) * sum((len(x) + 15) // 16 for x in (left, right)) + 1
    require(
        ex["steps_used"] == need
        and not ex["generative_calls"]
        and ex["models_loaded"] == len(names) * 2
        and 0 < ex["peak_tree_rss_kib"] <= b.bitext.POLICY["max_mib"] * 1024,
        "Costs",
    )
    status = out["status"]
    summary = {
        "steps": need,
        "loads": ex["models_loaded"],
        "peak": ex["peak_tree_rss_kib"],
        "status": status,
    }
    if status == "abstain":
        fail = out["failure_trace"]
        require(
            not out.get("result")
            and not out.get("evidence")
            and fail["code"] == out["error"]["code"]
            and fail["code"]
            in ("ambiguous_alignment", "insufficient_alignment_support")
            and not fail["worker_errors"]
            and fail["worker_attempts"] == 2 * len(names),
            "Untraced refusal",
        )
        return {**summary, "links": [], "reason": fail["code"]}
    require(status == "ok", "Unexpected status")
    result = out["result"]
    mode = "consensus" if len(names) == 2 else "reciprocal"
    raw = b.bitext.check(out, left, right, names, mode)
    size = spec["size"]
    records = result["records"]
    counts = [len(x) // size for x in (left, right)]
    pairs = records["links"]
    require(
        records["counts"] == counts
        and all(records[k] == v for k, v in spec.items())
        and records["unmatched"] == [n - len(pairs) for n in counts]
        and result["unmatched"] == [len(x) - len(raw["links"]) for x in (left, right)],
        "Counts",
    )
    lines = []
    links = []
    for pair in pairs:
        i, j = pair["source_index"], pair["target_index"]
        require(
            spec["minimum"] <= pair["support"] == len(pair["line_pairs"]) <= size,
            "Threshold",
        )
        for a, z in pair["line_pairs"]:
            require(((a - 1) // size, (z - 1) // size) == (i, j), "Record coordinates")
            lines.append([a - 1, z - 1])
        links.append([i, j])
    require(
        sorted(lines) == raw["links"]
        and len(links) == len({i for i, _ in links}) == len({j for _, j in links}),
        "Evidence",
    )
    return {**summary, "links": sorted(links), "fields": sorted(lines)}


async def request(client, home, left, right, arm, spec, parity=False):
    refs = []
    try:
        for i, col in enumerate((left, right)):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(b.grant(path, ttl=600)["file_ref"])
        args = {"file_refs": refs, **b.config(arm)}
        args["inputs"]["alignment_records"] = spec
        req = {"capabilities": ["align"], **args}
        pre = await call(client, "preview", {"request": req})
        plan = pre["planning"]
        require(
            pre["status"] == "preview"
            and not pre["execution"]["steps"]
            and plan["alignment_records"] == spec
            and plan["cost_review"]["alignment"]["records"]
            == [len(x) // spec["size"] for x in (left, right)],
            "Preview",
        )
        need = (2 if arm == "consensus" else 1) * sum(
            (len(x) + 15) // 16 for x in (left, right)
        ) + 1
        for changes, code in [
            ({"risk": "critical"}, "independent_verification_unavailable"),
            ({"max_steps": need - 1}, "step_budget"),
        ]:
            result = await call(
                client,
                "analyze",
                {"request": {**req, "policy": {**args["policy"], **changes}}},
            )
            require(
                result.get("error", {}).get("code") == code
                and not result.get("result")
                and result["execution"]["models_loaded"] == 0
                and not result["execution"]["generative_calls"],
                "Control " + code,
            )
        start = time.monotonic()
        out = await call(client, "analyze", {"request": req})
        row = {
            **validate(out, left, right, arm, spec),
            "seconds": time.monotonic() - start,
            "controls": 2,
            "parity": [],
        }
        others = []
        if parity:
            others = [
                await call(
                    client,
                    "ask",
                    {**args, "instruction": text, "presentation": "diagnostic"},
                )
                for text in b.bitext.PROMPTS
            ]
            others.append(await asyncio.to_thread(b.cli, req))
            for other in others:
                check = validate(other, left, right, arm, spec)
                row["parity"].append(
                    all(row[k] == v for k, v in check.items() if k != "peak")
                    and out.get("result") == other.get("result")
                )
        payload = json.dumps([pre, out, *others])
        require(all(k not in payload for k in [str(home), *refs]), "Private references")
        return row
    finally:
        for ref in refs:
            b.revoke(ref)


def freeze():
    pin = b.freeze()
    require(source.score() == b.read(ORIGINAL), "Reference")
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "engine": pin["engine"],
        "network": pin["isolation"],
        "original": digest(ORIGINAL),
        "arm": ARM,
        "rule": RULE,
        "jobs": JOBS,
        "design": "Post hoc. Replay every original E5 reciprocal field batch through the experimental grouped align mode. Four required links. Compare all projected links, counts, steps and loads to the sealed ungrouped responses. Two denials per call. Check PT and EN ask and CLI parity on first partial and disjoint batches. No qualification.",
    }


async def run(part):
    pin = b.read(PLAN)
    groups, fields = f.inventory()
    with b.bitext.store(f.METHODS) as home:
        require(
            b.fingerprint() == pin["engine"] and b.network() == pin["network"], "Engine"
        )
        async with b.server() as (client, protocol):
            specs = await call(client, "capabilities", {})
            require("alignment_records" in specs["contracts"]["align"], "Contract")
            for i in range(part, b.BLOCKS, JOBS):
                data = {}
                for view in f.q.VIEWS:
                    rows = []
                    for j, chunk in enumerate(f.chunks(f.proposals(i, view))):
                        (_, left), (_, right) = f.inputs(chunk, groups[i][view], fields)
                        r = await request(
                            client, home, left, right, ARM, RULE, i == j == 0
                        )
                        rows.append(r)
                        print(
                            i,
                            view,
                            j,
                            round(r["seconds"], 2),
                            file=sys.stderr,
                            flush=True,
                        )
                    data[view] = rows
                f.save(ROOT / str(i), {"protocol": protocol, "cases": data})
        require(b.fingerprint() == pin["engine"], "Drift")


def batch(part):
    asyncio.run(run(part))


def receipt():
    return {
        "plan": digest(PLAN),
        "blocks": [digest(ROOT / str(i)) for i in range(b.BLOCKS)],
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        f.save(PLAN, freeze())
    elif sys.argv[1:] == ["run"]:
        require(freeze() == b.read(PLAN), "Plan")
        ROOT.mkdir()
        with ProcessPoolExecutor(JOBS) as pool:
            list(pool.map(batch, range(JOBS)))
        require(freeze() == b.read(PLAN), "Drift")
        f.save(ROOT / "seal", receipt())
    else:
        raise ValueError("Action")
