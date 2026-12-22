"""Evaluate the one-line contract across a whole XKB catalogue and two interfaces."""

import asyncio
import json
import os
import re
import sys
import time
from collections import Counter
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, digest, require, verify
from delivery import tree
from disconnected_trial import network
from entity_validation import cli
from horizon_trial import save
from isolation_probe import connect
from wheel_inventory import peak, refusal

import model_pool_mcp
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

WORK = HERE.parent / "artifacts/benchmarks/v1/linelookup"
PLAN = HERE / "line-lookup-plan.json"
SOURCE = WORK / "rules.txt"
WHEEL = WORK.parent / "rebuilt-linelookup/model_pool_mcp-0.5.1-py3-none-any.whl"
POLICY = {
    "max_seconds": 20,
    "max_mib": 1024,
    "max_steps": 2,
    "max_threads": 1,
    "risk": "critical",
}
PROMPTS = {"pt": "Procura o texto literal", "en": "Find the literal text"}
CHANNELS = ["analyze", "pt", "en"]
CONTROL = {**POLICY, "risk": "standard", "max_steps": 1, "max_seconds": 10}


def cases(text):
    section = None
    variants = {}
    ambiguous = {}
    for number, line in enumerate(text.splitlines(), 1):
        if line.startswith("! "):
            section = line[2:].strip()
        elif section == "variant" and line.strip():
            key, layout, label = line.split(maxsplit=2)
            if not (
                re.fullmatch(r"[a-z0-9_-]+", key) and re.fullmatch(r"[a-z]+:", layout)
            ):
                continue
            variants.setdefault((layout, key), []).append(number)
            head = label.split()[0]
            if re.fullmatch("[A-Z][a-z]+", head):
                ambiguous.setdefault((layout, head), []).append(number)
    layouts, keys = map(set, zip(*variants, strict=True))
    groups = {
        "present": {k: v for k, v in variants.items() if len(v) == 1},
        "missing": {
            (layout, key): []
            for layout in layouts
            for key in keys
            if (layout, key) not in variants
        },
        "ambiguous": {k: v for k, v in ambiguous.items() if len(v) > 1},
    }
    output = []
    for group, n in (("present", 24), ("missing", 24), ("ambiguous", 12)):
        # Include prefix collisions where a substring intersection could mislead.
        def order(k, group=group):
            near = group == "missing" and any(
                k[0] == l and k[1] in v for l, v in variants
            )
            return (not near, seal(["variant-keys-1", group, k]))

        pool = groups[group]
        require(len(pool) >= n, "Population")
        for refs in sorted(pool, key=order)[:n]:
            output.append({"group": group, "refs": list(refs), "gold": pool[refs]})
    require(len({tuple(c["refs"]) for c in output}) == len(output), "Overlap")
    return output


def plan():
    verify()
    package = Path(model_pool_mcp.__file__).parent
    require(
        package.is_relative_to(Path(sys.prefix))
        and digest(SOURCE) == digest(Path("/usr/share/X11/xkb/rules/base.lst")),
        "Environment",
    )
    jobs = cases(SOURCE.read_text())
    return {
        "protocol": LOCK,
        "isolation": network(),
        "wheel": digest(WHEEL),
        "package": seal(tree(package)),
        "engine": fingerprint(),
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
        "source": "xkeyboard-config-2.47-1.fc44, /usr/share/X11/xkb/rules/base.lst. Unmodified local copy. No keyboard changes.",
        "dataset": digest(SOURCE),
        "partition": seal(jobs),
        "cases": [{"group": c["group"], "key": seal(c)} for c in jobs],
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "line_trial.py",
                "check.py",
                "delivery.py",
                "horizon_trial.py",
                "entity_validation.py",
                "observation/sitecustomize.py",
                "isolation_probe.py",
                "disconnected_trial.py",
                "wheel_inventory.py",
            )
        },
        "policy": POLICY,
        "per_control_call": CONTROL,
        "case_seconds": 120,
        "prompts": PROMPTS,
        "design": "XKB variant section. Select 24 unique layout and variant keys by salted hash, 24 absent pairings prioritising embedded names, 12 layout plus label word ambiguities. Transport the entire file. One paired population, PT and EN instructions and structured requests. Compare with two single literal calls intersected by line. Equal total ceilings. Only the new method admits critical risk. No promotion.",
        "audit": "Compare every line with the independent field parser and every span against source. Count no match and ambiguous separately. Require all approvals independently checked, no private paths, workers, generation or downloads, no result on refusal. Preview every case and test exclusions. CLI on two cases per stratum. Timings exclude preview and control probes. Peak is cumulative server VmHWM.",
    }


def observe(out, case, lines):
    ex = out["execution"]
    require(
        ex["models_loaded"] == ex["generative_calls"] == ex["peak_tree_rss_kib"] == 0
        and out.get("planning", out.get("plan"))["literal_lookup"]
        == {"method": "unique_line", "references": 2},
        "Selection",
    )
    if out["status"] == "abstain":
        code = out["error"]["code"]
        trace = out["failure_trace"]
        require(
            code in ("no_matching_line", "ambiguous_line")
            and trace["code"] == code
            and trace["charged_steps"] == ["literal"]
            and trace["worker_attempts"] == 0
            and not any(
                out.get(k)
                for k in ("evidence", "operations", "result_evidence", "result")
            )
            and ex["steps_used"] == 1
            and not ex.get("critical_checks"),
            "Refusal",
        )
        return {
            "decision": code,
            "correct": code
            == {"missing": "no_matching_line", "ambiguous": "ambiguous_line"}.get(
                case["group"]
            ),
        }
    result = out["result"]
    first, last = out["evidence"]
    (hit,) = result["matches"]
    require(
        out["status"] == "ok"
        and result["count"] == 1
        and not result["truncated"]
        and result["case_sensitive"]
        and result["method"] == "unique_line"
        and first["capability"] == "literal"
        and first["location"] == hit
        and first["depends_on"] == []
        and first["source"] == last["source"] == 0
        and first["id"] == "e0"
        and last["id"] == "e1"
        and out["result_evidence"] == {"literal": ["e0", "e1"]}
        and last["depends_on"] == ["e0"]
        and last["capability"] == "unique_line_recount"
        and ex["steps_used"] == 2
        and ex["critical_checks"]
        == [
            {
                "goal": "literal",
                "capability": "literal",
                "verified": True,
                "proposal_id": "e0",
                "verification_id": "e1",
                "method": "unique_line_recount",
            }
        ]
        and result["verification"]
        == {"verified": True, "method": "unique_line_recount"},
        "Proof",
    )
    number = hit["line"]
    require(type(number) is int and 1 <= number <= len(lines), "Bounds")
    spans = []
    for ref in case["refs"]:
        match = re.search(
            r"(?<![\w-])" + re.escape(ref) + r"(?![\w-])", lines[number - 1]
        )
        require(match, "Reference")
        spans.append({"start": match.start(), "end": match.end()})
    require(
        hit
        == {
            "page": None,
            "line": number,
            "column": spans[0]["start"] + 1,
            "spans": spans,
        },
        "First spans",
    )
    return {
        "decision": "accept",
        "correct": case["gold"] == [number],
        "result": seal(result),
        "certificate": seal(ex["critical_checks"]),
    }


async def baseline(client, token, case, lines):
    found = None
    for term in case["refs"]:
        req = {
            "file_ref": token,
            "inputs": {"query": term},
            "capabilities": ["literal"],
            "policy": CONTROL,
        }
        out = await client.tool("analyze", request=req)
        ex = out["execution"]
        result = out["result"]
        require(
            out["status"] == "ok"
            and not result["truncated"]
            and ex["steps_used"] == 1
            and ex["models_loaded"] == ex["generative_calls"] == 0
            and out["result_evidence"] == {"literal": ["e0", "e1"]},
            "Single literal",
        )
        rows = {m["line"] for m in result["matches"]}
        require(
            rows == {i for i, line in enumerate(lines, 1) if term in line},
            "Control hits",
        )
        found = rows if found is None else found & rows
    state = (
        "no_matching_line"
        if not found
        else "ambiguous_line"
        if len(found) > 1
        else "accept"
    )
    return {
        "decision": state,
        "correct": (
            sorted(found) == case["gold"] if len(found) < 2 else len(case["gold"]) > 1
        ),
    }


async def run():
    pin = plan()
    require(pin == json.loads(PLAN.read_bytes()), "Plan drift")
    lines = SOURCE.read_text().splitlines()
    events = WORK / "events"
    settings = {
        "PYTHONPATH": str(HERE / "observation") + os.pathsep + os.environ["PYTHONPATH"],
        "MODEL_POOL_TEST_EVENTS": str(events),
    }
    rows = []
    private = [str(HERE.parent), str(SOURCE), SOURCE.name]
    with patch.dict(os.environ, settings):
        async with connect(settings, private) as client:
            info = await client.tool("capabilities")
            require("literal_with" in info["contracts"]["literal"], "Discovery")
            token = grant(SOURCE, ttl=900)["file_ref"]
            private.append(token)
            try:
                for i, case in enumerate(cases(SOURCE.read_text())):
                    start = time.monotonic()
                    data = {"query": case["refs"][0], "literal_with": case["refs"][1:]}
                    req = {
                        "inputs": data,
                        "policy": POLICY,
                        "capabilities": ["literal"],
                        "file_ref": token,
                    }
                    pre = await client.tool("preview", request=req)
                    require(
                        pre["status"] == "preview"
                        and not pre["execution"]["steps_used"]
                        and not pre["execution"]["models_loaded"]
                        and [n["capability"] for n in pre["planning"]["graph"]]
                        == ["literal", "unique_line_recount"],
                        "Preview",
                    )
                    refusal(
                        await client.tool(
                            "analyze",
                            request={
                                **req,
                                "policy": {**POLICY, "exclude": ["literal"]},
                            },
                        ),
                        "excluded",
                    )
                    times = {}
                    methods = {}
                    for j in range(4):
                        arm = (*CHANNELS, "pair")[(i + j) % 4]
                        t = time.monotonic()
                        if arm == "pair":
                            methods[arm] = await baseline(client, token, case, lines)
                        else:
                            if arm == "analyze":
                                out = await client.tool("analyze", request=req)
                            else:
                                out = await client.tool(
                                    "ask",
                                    instruction=PROMPTS[arm],
                                    file_ref=token,
                                    inputs=data,
                                    policy=POLICY,
                                    presentation="diagnostic",
                                )
                            methods[arm] = observe(out, case, lines)
                        times[arm] = time.monotonic() - t
                    require(
                        methods["analyze"] == methods["pt"] == methods["en"],
                        "Interface drift",
                    )
                    parity = i in (0, 1, 24, 25, 48, 49)
                    if parity:
                        out = await asyncio.to_thread(cli, req)
                        require(
                            not any(k in json.dumps(out) for k in private)
                            and observe(out, case, lines) == methods["analyze"],
                            "CLI",
                        )
                    elapsed = time.monotonic() - start
                    rss = peak(client)
                    require(
                        0 < min(times.values()) <= max(times.values()) < 20
                        and elapsed < 120
                        and 0 < rss <= 1024 * 1024,
                        "Budget",
                    )
                    rows.append(
                        {
                            "key": seal(case),
                            "choice": methods["analyze"],
                            "control": methods["pair"],
                            "times": times,
                            "elapsed": elapsed,
                            "rss": rss,
                            "cli": parity,
                        }
                    )
            finally:
                revoke(token)
            refusal(await client.tool("analyze", request=req), "invalid_reference")
    require(plan() == pin, "Drift")
    counts = Counter(events.read_text().splitlines())
    require(counts == {"started": 7, "server": 1, "cli": 6}, "Unexpected execution")
    save(
        WORK / "report.json",
        {
            "plan": digest(PLAN),
            "events": counts,
            "rows": rows,
            "previews": len(rows),
            "exclusions": len(rows),
            "revocations": 1,
        },
    )


if __name__ == "__main__":
    if sys.argv[1] == "pin":
        save(PLAN, plan())
    elif sys.argv[1] == "run":
        asyncio.run(run())
