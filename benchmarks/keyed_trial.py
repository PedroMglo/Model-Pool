"""Engineering replay on known paired and disjoint lists. No new qualification."""

import asyncio
import json
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import field_ablation as old
from check import HERE, LOCK, call, digest, require, verify

t, b = old.t, old.b
PLAN = HERE / "keyed-plan.json"
WORK = old.short.ROOT / "keyed"
NAMES = ("history", "history-long", "field-rescue", "alternate")
CONSUMER = "catalog-review"
JOBS = 5
ARGS = {
    "inputs": {
        "alignment_mode": "record_review",
        "alignment_unit": "line",
        "alignment_records": t.r.RULE,
        "alignment_overflow": "pool",
    },
    "policy": {**b.bitext.POLICY, "max_steps": 64},
}


def inventory():
    cases, receipts = [], {}
    for name in NAMES:
        root, groups, _, report = old.inputs(name)
        receipts[name] = {"report": report, "seal": digest(root / "seal")}
        if name.startswith("history"):
            m = old.short if name == "history" else old.long_rows
            _, values, _ = m.inventory(
                b.read(m.DESIGN), b.read(old.short.LOCAL)["data"]
            )
            langs = old.short.SOURCES
        else:
            _, questions = b.inventory()
            _, fields = t.f.inventory()
            langs = tuple(b.FILES)
            values = {
                lang: {k: [q, *fields[lang][k]] for k, q in questions[lang].items()}
                for lang in langs
            }
        for i, group in enumerate(groups):
            for view in t.VIEWS[:: 1 if i % 2 == 0 else -1]:
                keys = group[view]
                cols = [
                    [x for k in side for x in values[lang][k]]
                    for lang, side in zip(langs, keys, strict=True)
                ]
                require(
                    all(
                        "\n".join(c).splitlines() == c and len("\n".join(c)) <= 100000
                        for c in cols
                    ),
                    "Layout",
                )
                cases.append((name, i, view, cols))
    return cases, receipts


def freeze():
    verify()
    require(os.getenv("MODEL_POOL_CONSUMER") == CONSUMER, "Consumer")
    cases, receipts = inventory()
    with b.bitext.store(b.bitext.ENCODERS):
        for k in b.bitext.ENCODERS:
            info = b.verify_artifacts(k)
            require(
                info["status"] == "ok" and info["revision"] == b.bitext.PINS[k], "Model"
            )
        engine = b.fingerprint()
    helpers = [
        "keyed_trial",
        "field_ablation",
        "history_long",
        "history_trial",
        "history_score",
        "alternate_questions",
        "field_rescue",
        "whole_trial",
        "whole_score",
        "option_fields",
        "belebele",
        *b.HELPERS,
    ]
    return {
        "lock": LOCK,
        "consumer": CONSUMER,
        "interface": b.network(),
        "engine": engine,
        "helpers": {k: digest(HERE / (k + ".py")) for k in helpers},
        "weights": b.bitext.PINS,
        "inputs": b.seal(cases),
        "prior": receipts,
        "cases": len(cases),
        "request": ARGS,
        "prompts": b.bitext.PROMPTS,
        "jobs": JOBS,
        "timeout": t.SECONDS,
        "objective": "Reproduce full pair and field offsets of E5 headings intersected with E5 fields. Abstain if this set is empty. Otherwise check remaining heading pairs against MiniLM fields in a separate unverified queue. Measure omitted proposals and cost. No promotion.",
        "controls": "Each preview, critical and too few steps. First partial of each population repeats through CLI and ask PT/EN plus a capped single encoder. No retries.",
    }


def cost(cols):
    sizes = [len(c) // 5 for c in cols]
    head, fields = [sum((n * k + 15) // 16 for n in sizes) for k in (1, 4)]
    return 1 + head + fields, fields


def extract(out, cols):
    ex = out["execution"]
    base, extra = cost(cols)
    sizes = [len(c) // 5 for c in cols]
    n = sum((x * 4 + 127) // 128 for x in sizes)
    loads = 2 + n
    require(
        not ex["generative_calls"]
        and 0 < ex["peak_tree_rss_kib"] <= ARGS["policy"]["max_mib"] * 1024,
        "Resource",
    )
    row = {
        "peak": ex["peak_tree_rss_kib"],
        "steps": ex["steps_used"],
        "loads": ex["models_loaded"],
    }
    if out["status"] == "abstain":
        fail = out["failure_trace"]
        require(
            fail["code"] == out["error"]["code"] == "insufficient_alignment_support"
            and not out.get("result")
            and not out.get("evidence")
            and fail["worker_attempts"] == loads
            and not fail["worker_errors"]
            and row["steps"] == base
            and row["loads"] == loads,
            "Abstention",
        )
        return {**row, "links": [], "suggestions": [], "reason": fail["code"]}
    require(out["status"] == "ok", "Status")
    data = out["result"]
    review = data["review"]
    peer = review["reason"] == "reviewed"
    providers = [t.BASE] + ([t.PEER] if peer else [])
    require(
        data["method"] == "record_review"
        and data["passages"] == sizes
        and review["primary"] == t.BASE
        and review["peer"] == (t.PEER if peer else None)
        and set(data["representations"]) == set(providers)
        and row["steps"] == base + extra * peer
        and row["loads"] == loads + n * peer,
        "Cost",
    )
    a, z, *deps, last = out["evidence"]
    ids = [d["id"] for d in deps]
    require(
        last["id"] in out["result_evidence"]["align"]
        and last["depends_on"] == ids
        and len(set(ids)) == row["loads"] == len(deps)
        and last["location"]["sources"] == [0, 1],
        "Trace",
    )
    stream = iter(deps)
    for name, role in [(t.BASE, "heading"), *((x, "field") for x in providers)]:
        for origin, c in zip((a, z), cols, strict=True):
            offsets = [
                i + 1 for i in range(len(c)) if (i % 5 == 0) == (role == "heading")
            ]
            for at in range(0, len(offsets), 128):
                e = next(stream)
                lines = offsets[at : at + 128]
                loc = e["location"]
                proof = e["provenance"]
                require(
                    loc["lines"] == lines
                    and loc["role"] == role
                    and loc["first_line"] == lines[0]
                    and loc["passages"] == len(lines) == len(loc["fragment_counts"])
                    and all(1 <= x <= 16 for x in loc["fragment_counts"])
                    and proof["model"] == name
                    and proof["revision"] == b.bitext.PINS[name]
                    and proof["representation_id"] == data["representations"][name]
                    and e["depends_on"]
                    == [origin["id"], *(ids[:loads] if name == t.PEER else [])],
                    "Provenance",
                )
    initial = data["records"]["links"]
    require(
        initial
        and review["initial"] == len(initial)
        and data["records"]["unmatched"]
        == data["unmatched"]
        == [x - len(initial) for x in sizes],
        "Counts",
    )
    matched = []
    for hit in data["alignments"]:
        pair = [hit[k]["line"] for k in ("source", "target")]
        require(
            [c[j - 1] for c, j in zip(cols, pair, strict=True)]
            == [hit[k]["text"] for k in ("source", "target")],
            "Original lines",
        )
        matched.append(pair)
    require(sorted(matched) == sorted(h["heading_lines"] for h in initial), "Anchors")
    return {
        **row,
        "links": initial,
        "suggestions": review["suggestions"],
        "reason": review["reason"],
        "proposed": review["proposed"],
    }


async def request(client, refs, cols, audit, home):
    args = {**ARGS, "file_refs": refs}
    req = {"capabilities": ["align"], **args}
    pre = await call(client, "preview", {"request": req})
    plan = pre["planning"]
    base, extra = cost(cols)
    costs = plan["cost_review"]
    require(
        pre["status"] == "preview"
        and not pre["execution"]["steps"]
        and costs["required_steps"] == base
        and costs["alignment"]["conditional_steps"] == extra
        and [n["provider"]["id"] for n in plan["graph"] if n["capability"] == "embed"]
        == [t.BASE] * 4 + [t.PEER] * 2,
        "Plan",
    )

    async def control(**changes):
        return await call(
            client,
            "analyze",
            {"request": {**req, "policy": {**ARGS["policy"], **changes}}},
        )

    for changes, code in [
        ({"risk": "critical"}, "independent_verification_unavailable"),
        ({"max_steps": base - 1}, "step_budget"),
    ]:
        denial = await control(**changes)
        require(
            denial.get("error", {}).get("code") == code
            and denial["execution"]["models_loaded"] == 0
            and not denial["execution"]["generative_calls"]
            and not denial.get("result"),
            "Denial",
        )
    start = time.monotonic()
    out = await control()
    seconds = time.monotonic() - start
    row = extract(out, cols)
    others = []
    if audit:
        solo = await control(max_steps=base)
        check = extract(solo, cols)
        require(
            check["reason"] == "step_budget"
            and check["links"] == row["links"]
            and not check["suggestions"],
            "Capped",
        )
        for text in b.bitext.PROMPTS:
            others.append(
                await call(
                    client,
                    "ask",
                    {**args, "instruction": text, "presentation": "diagnostic"},
                )
            )
        others.append(await asyncio.to_thread(b.cli, req))
        for other in others:
            require(
                other["result"] == out["result"]
                and extract(other, cols)["steps"] == row["steps"],
                "Parity",
            )
        others.append(solo)
    payload = json.dumps([pre, out, *others])
    require(all(x not in payload for x in [str(home), *refs]), "Private references")
    return {**row, "seconds": seconds, "denials": 2, "controls": len(others)}


async def run(part):
    cases, _ = inventory()
    pin = b.read(PLAN)
    require(b.seal(cases) == pin["inputs"], "Inputs")
    with b.bitext.store(b.bitext.ENCODERS) as home:
        require(
            b.fingerprint() == pin["engine"] and b.network() == pin["interface"],
            "Engine",
        )
        async with b.server() as (client, protocol):
            specs = await call(client, "capabilities", {})
            require(
                "record_review" in specs["contracts"]["align"]["alignment_mode"],
                "Discovery",
            )
            for j in range(part, len(cases), JOBS):
                name, i, view, cols = cases[j]
                refs = []
                start = time.monotonic()
                try:
                    for side, c in enumerate(cols):
                        path = home / f"{side}.txt"
                        path.write_text("\n".join(c))
                        refs.append(b.grant(path, ttl=900)["file_ref"])
                    row = await request(
                        client, refs, cols, i == 0 and view == "partial", home
                    )
                finally:
                    for ref in refs:
                        b.revoke(ref)
                elapsed = time.monotonic() - start
                require(elapsed < t.SECONDS, "Time")
                t.f.save(
                    WORK / str(j),
                    {"protocol": protocol, "elapsed": elapsed, "row": row},
                )
                print(j, name, i, view, round(elapsed, 1), flush=True)
        require(b.fingerprint() == pin["engine"], "Drift")


def batch(part):
    asyncio.run(run(part))


def receipt():
    return {
        "plan": digest(PLAN),
        "rows": [digest(WORK / str(i)) for i in range(b.read(PLAN)["cases"])],
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["freeze"]:
        t.f.save(PLAN, freeze())
    elif sys.argv[1:] == ["run"]:
        require(freeze() == b.read(PLAN), "Drift")
        WORK.mkdir()
        with ProcessPoolExecutor(JOBS) as pool:
            list(pool.map(batch, range(JOBS)))
        require(freeze() == b.read(PLAN), "Drift")
        t.f.save(WORK / "seal", receipt())
    else:
        raise SystemExit("freeze | run")
