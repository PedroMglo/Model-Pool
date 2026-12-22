"""Audit shared competition on whole lists, with fresh proposals and independent orders."""

import asyncio
import json
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import quota_score
from check import HERE, LOCK, call, digest, require

q = quota_score.q
b, f, r = q.b, q.f, q.r
PLAN = HERE / "whole-plan.json"
ROOT = b.BASE / "whole"
OLD = HERE / "results/quota.json"
BASE, PEER = f.METHODS
ARMS = (*f.METHODS, "consensus")
VIEWS = f.q.VIEWS
JOBS = 4
TASKS = (
    [("question", a, 0) for a in ARMS]
    + [("fields", a, 0) for a in f.METHODS]
    + [("fields", BASE, k) for k in (1, 2)]
)
LIMIT = 64
SECONDS = 1200


def order(i, v, side, n, k):
    if k == 0:
        return list(range(n))
    if k == 1:
        offset = 13 if side == 0 else 31
        return [(j + offset) % n for j in range(n)]
    return sorted(range(n), key=lambda j: b.seal(["whole-v1", i, v, side, j]))


def columns(i, view, mode, k, keys, data):
    values = []
    for side, lang in enumerate(("eng", "por")):
        indices = order(i, view, side, len(keys[side]), k)
        col = [data[lang][keys[side][j]] for j in indices]
        values.append([x for row in col for x in row] if mode == "fields" else col)
    return values


def name(mode, arm, k):
    return f"{mode}/{arm}/{k}"


def freeze():
    pin = b.freeze()
    require(quota_score.score() == b.read(OLD), "Old controls")
    groups, fields = f.inventory()
    return {
        "protocol": LOCK,
        "engine": pin["engine"],
        "hardware": pin["hardware"],
        "isolation": pin["isolation"],
        "adapter": digest(Path(__file__)),
        "reference": digest(OLD),
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "belebele.py",
                "belebele_score.py",
                "bitext.py",
                "record_probe.py",
                "quota_score.py",
                "option_fields.py",
                "check.py",
                "paired.py",
            )
        },
        "groups": b.seal(groups),
        "fields": b.seal(fields),
        "jobs": JOBS,
        "arms": {a: b.config(a) for a in ARMS},
        "rule": r.RULE,
        "tasks": [list(x) for x in TASKS],
        "max_steps_per_method": LIMIT,
        "seconds_per_block": SECONDS,
        "design": "Same known partial and disjoint question blocks. Blind question proposals with E5, MiniLM and consensus. Every field verifier sees the full same list, no shortlist or pairing. Require all four reciprocal links, then intersect with each proposal. Both single encoders verify. Repeat whole E5 after side-specific circular shifts and independent permutations by hash. Verify identical source and target evidence after undoing both. Rotate order, preview and at least one denial each call, parity for first partial E5 field verification. Seal before joining labels. No retries.",
        "primary": "Compare consensus then E5 to each solo using its own verifier under 64 total steps per block/view, 10 per wrong and one per omitted available source. Require lower partial loss than both and defer, paired bootstrap lower bounds above zero, >=98% precision with decisions each partial block, no disjoint links, stable controls and original question parity. Report every cross and verifier alone, costs and marginal errors. No promotion.",
    }


def evidence(out, cols, arm):
    ex = out["execution"]
    loads = [(len(col) + 127) // 128 for col in cols]
    steps = 1 + sum((len(col) + 15) // 16 for col in cols)
    require(
        ex["steps_used"] == steps
        and ex["models_loaded"] == sum(loads)
        and not ex["generative_calls"]
        and 0 < ex["peak_tree_rss_kib"] <= b.bitext.POLICY["max_mib"] * 1024,
        "Costs",
    )
    row = {
        "steps": steps,
        "loads": sum(loads),
        "peak": ex["peak_tree_rss_kib"],
        "links": [],
        "fields": [],
    }
    if out["status"] == "abstain":
        fail = out["failure_trace"]
        require(
            fail["code"] == out["error"]["code"]
            and fail["code"]
            in ("ambiguous_alignment", "insufficient_alignment_support")
            and not out.get("result")
            and not out.get("evidence")
            and fail["worker_attempts"] == sum(loads)
            and not fail["worker_errors"]
            and len(fail["charged_steps"]) == steps,
            "Abstention",
        )
        return {**row, "abstention": fail["code"]}
    require(
        out["status"] == "ok" and ex["steps"] == ["embed"] * sum(loads) + ["align"],
        "Result",
    )
    data = out["result"]
    records = data["records"]
    counts = [len(c) // 4 for c in cols]
    require(
        records["counts"] == counts
        and all(records[k] == v for k, v in r.RULE.items())
        and b.bitext.PINS[arm] in data["representation_id"]
        and data["passages"] == [len(x) for x in cols],
        "Identity",
    )
    a, z, *deps, trace = out["evidence"]
    require(
        trace["id"] in out["result_evidence"]["align"]
        and trace["location"]["sources"] == [0, 1]
        and trace["depends_on"] == [x["id"] for x in deps]
        and len(set(trace["depends_on"])) == sum(loads),
        "Trace",
    )
    expected = [
        ([origin["id"]], j + 1, min(128, len(c) - j))
        for origin, c in zip((a, z), cols, strict=True)
        for j in range(0, len(c), 128)
    ]
    require(
        [
            (e["depends_on"], e["location"]["first_line"], e["location"]["passages"])
            for e in deps
        ]
        == expected,
        "Batch offsets",
    )
    fields = []
    for hit in data["alignments"]:
        pair = [hit[k]["line"] - 1 for k in ("source", "target")]
        require(
            -1 <= hit["cosine"] <= 1
            and all(
                0 <= j < len(c) and c[j] == hit[k]["text"]
                for c, j, k in zip(cols, pair, ("source", "target"), strict=True)
            ),
            "Lines",
        )
        fields.append(pair)
    links = []
    back = []
    for h in records["links"]:
        i, j = h["source_index"], h["target_index"]
        require(h["support"] == len(h["line_pairs"]) == 4, "Support")
        for u, w in h["line_pairs"]:
            require(((u - 1) // 4, (w - 1) // 4) == (i, j), "Group")
            back.append([u - 1, w - 1])
        links.append([i, j])
    for pairs in (fields, links):
        require(
            pairs
            and len(pairs) == len({i for i, j in pairs}) == len({j for i, j in pairs}),
            "Bijection",
        )
    require(
        sorted(back) == sorted(fields)
        and records["unmatched"] == [n - len(links) for n in counts]
        and data["unmatched"] == [len(c) - len(fields) for c in cols],
        "Offsets",
    )
    return {**row, "links": sorted(links), "fields": sorted(fields)}


async def request(client, home, refs, cols, arm, parity):
    args = {"file_refs": refs, **b.config(arm)}
    args["inputs"]["alignment_records"] = r.RULE
    req = {"capabilities": ["align"], **args}
    pre = await call(client, "preview", {"request": req})
    cost = pre["planning"]["cost_review"]
    need = sum((len(col) + 15) // 16 for col in cols) + 1
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps"]
        and cost["required_steps"] == need
        and cost["alignment"]["records"] == [len(col) // 4 for col in cols]
        and cost["alignment"]["loads_per_encoder"]
        == [(len(c) + 127) // 128 for c in cols],
        "Preview",
    )
    for extra, code in [
        ({"max_steps": need - 1}, "step_budget"),
        ({"risk": "critical"}, "independent_verification_unavailable"),
    ]:
        denial = await call(
            client,
            "analyze",
            {"request": {**req, "policy": {**args["policy"], **extra}}},
        )
        require(
            denial.get("error", {}).get("code") == code
            and not denial.get("result")
            and denial["execution"]["models_loaded"] == 0
            and not denial["execution"]["generative_calls"],
            "Control",
        )
    start = time.monotonic()
    out = await call(client, "analyze", {"request": req})
    seconds = time.monotonic() - start
    row = evidence(out, cols, arm)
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
            check = evidence(other, cols, arm)
            require(
                all(row[k] == v for k, v in check.items() if k != "peak")
                and out.get("result") == other.get("result"),
                "Parity",
            )
    payload = json.dumps([pre, out, *others])
    require(all(x not in payload for x in [str(home), *refs]), "Private references")
    return {**row, "controls": 2, "seconds": seconds, "parity": len(others)}


async def run(part):
    pin = b.read(PLAN)
    groups, fields = f.inventory()
    _, questions = b.inventory()
    with b.bitext.store(f.METHODS) as home:
        require(
            b.fingerprint() == pin["engine"] and b.network() == pin["isolation"],
            "Engine",
        )
        async with b.server() as (client, protocol):
            for i in range(part, b.BLOCKS, JOBS):
                cases = {}
                start = time.monotonic()
                for vi, view in enumerate(VIEWS[:: 1 if i % 2 == 0 else -1]):
                    rows = {}
                    n = (i * 2 + vi) % len(TASKS)
                    for mode, arm, k in TASKS[n:] + TASKS[:n]:
                        cols = columns(
                            i,
                            view,
                            mode,
                            k,
                            groups[i][view],
                            fields if mode == "fields" else questions,
                        )
                        refs = []
                        try:
                            for j, col in enumerate(cols):
                                path = home / f"{j}.txt"
                                path.write_text("\n".join(col))
                                refs.append(b.grant(path, ttl=600)["file_ref"])
                            if mode == "question":
                                row = await b.measure(
                                    client, refs, arm, *cols, False, str(home)
                                )
                            else:
                                row = await request(
                                    client,
                                    home,
                                    refs,
                                    cols,
                                    arm,
                                    i == k == 0 and view == "partial" and arm == BASE,
                                )
                            key = name(mode, arm, k)
                            rows[key] = row
                            print(
                                i,
                                view,
                                key,
                                round(row["seconds"], 2),
                                file=sys.stderr,
                                flush=True,
                            )
                        finally:
                            for token in refs:
                                b.revoke(token)
                    cases[view] = rows
                elapsed = time.monotonic() - start
                require(elapsed < SECONDS, "Deadline")
                f.save(
                    ROOT / str(i),
                    {"cases": cases, "elapsed": elapsed, "protocol": protocol},
                )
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
