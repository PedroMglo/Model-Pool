"""M05. Paired replay on every observed early exit, including the 12 known misses."""

import asyncio
import json
import sys
from concurrent.futures import ProcessPoolExecutor

import meeting_stop as m
import reading_stop as trial
from check import HERE, LOCK, digest, require, verify
from paired import paired

s, q = m.s, m.q
PLAN = HERE / "meeting-pairs-plan.json"
SOURCE = HERE / "results/meeting-stop.json"
ROOT = q.DATA / "stop-pairs"
JOBS = 3


def selected(rows):
    for meeting in rows:
        key = meeting["key"]
        for i, (query, r) in enumerate(
            zip(meeting["questions"], s.read(m.ROOT / key)["queries"], strict=True)
        ):
            if r["stopped"]:
                yield key, i, query, meeting["turns"], r["context"]


def freeze():
    verify()
    rows = q.inputs()
    require(
        s.seal(rows) == s.read(m.PLAN)["inputs"]
        and m.receipt(rows) == s.read(m.ROOT / "seal")
        and digest(m.ROOT / "seal") == s.read(SOURCE)["seal"],
        "Input",
    )
    cases = list(selected(rows))
    require(len(cases) == s.read(SOURCE)["all"]["stops"], "Stops")
    with s.research():
        for name, revision in s.PINS.items():
            status = s.verify_artifacts(name)
            require(
                status["status"] == "ok" and status["revision"] == revision, "Weights"
            )
        engine = s.fingerprint()
    return {
        "protocol": LOCK,
        "engine": engine,
        "pins": s.PINS,
        "network": s.network(),
        "jobs": JOBS,
        "source": digest(SOURCE),
        "sample": s.seal(cases),
        "n": len(cases),
        "policy": s.POLICY,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "meeting_pairs.py",
                "meeting_stop.py",
                "meeting-stop-plan.json",
                "reading_stop.py",
                "squad_context.py",
                "qmsum_rank.py",
                "qmsum_score.py",
                "paired.py",
                "check.py",
            )
        },
        "design": "Post hoc. Replay every triggered question through both cooperative paths with the same three steps, pooling and research store. Rotate order by index. No model selection by grade. Verify that stop replicates the original context. Seal before joining labels.",
        "metrics": "Compare specialist escalation to lexical stop. Primary any overlap with labelled turns. Count gains and losses, cluster by connected participants. Secondary touched intervals, first hit, execution errors, loads, steps, seconds. No extrapolation to non-stops or promotion.",
    }


async def run(part):
    cases = selected(q.inputs())
    with s.research() as directory:
        require(s.fingerprint() == s.read(PLAN)["engine"], "Engine")
        async with s.server() as (client, protocol):
            for i, (_, _, query, turns, expected) in enumerate(cases):
                if i % JOBS != part:
                    continue
                lines, _ = m.document(turns)
                path = directory.parent / "meeting.txt"
                path.write_text("\n".join(lines))
                token = s.grant(path, ttl=600)["file_ref"]
                try:
                    arms = ["stop", "pool"] if i % 2 else ["pool", "stop"]
                    results = {
                        a: await trial.request(client, token, lines, query, 1, a)
                        for a in arms
                    }
                finally:
                    s.revoke(token)
                require(
                    results["stop"]["review"]["stop"]
                    and results["stop"]["context"] == expected,
                    "Replication",
                )
                m.save(ROOT / str(i), {"arms": results, "protocol": protocol})
                print(i, results["pool"]["status"], file=sys.stderr, flush=True)


def worker(part):
    asyncio.run(run(part))


def receipt():
    return {
        "plan": digest(PLAN),
        "files": [digest(ROOT / str(i)) for i in range(s.read(PLAN)["n"])],
    }


def grade(row, ranges, windows):
    first = m.metrics.compare(m.touched(row.get("rank", [])[:1], ranges), windows)
    ctx = m.metrics.compare(m.touched(row.get("context", []), ranges), windows)
    return {
        "first": int(first["tp"] > 0),
        "context": int(ctx["tp"] > 0),
        "contained": int(ctx["contained"] > 0),
        "error": row.get("error"),
        **{k: row[k] for k in ("seconds", "steps", "loads")},
    }


def compare(cases):
    result = {}
    for arm in ("pool", "stop"):
        rows = [r[arm] for r in cases]
        result[arm] = {
            **{
                k: sum(r[k] for r in rows)
                for k in ("first", "context", "contained", "steps", "seconds")
            },
            "loads": sum(r["loads"] or 0 for r in rows),
            "unknown": sum(r["loads"] is None for r in rows),
            "errors": sum(r["error"] is not None for r in rows),
        }
    result["pool_vs_stop"] = {
        k: paired((r["unit"], r["stop"][k], r["pool"][k]) for r in cases)
        for k in ("first", "context", "contained")
    }
    return result


def score():
    verify()
    pin = s.read(PLAN)
    rows = q.inputs()
    require(
        receipt() == s.read(ROOT / "seal")
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["source"] == digest(SOURCE)
        and pin["sample"] == s.seal(list(selected(rows))),
        "Integrity",
    )
    answers = {r["key"]: r for r in q.exported(True)}
    cases = []
    units = {}
    for i, (key, j, _, turns, expected) in enumerate(selected(rows)):
        mrow = answers[key]
        windows = m.metrics.spans(mrow["labels"][j], len(turns))
        _, ranges = m.document(turns)
        record = s.read(ROOT / str(i))["arms"]
        require(record["stop"]["context"] == expected, "Changed stop")
        cases.append(
            {
                "unit": units.setdefault(mrow["unit"], len(units)),
                "split": mrow["split"],
                **{
                    arm: grade(record[arm], ranges, windows) for arm in ("pool", "stop")
                },
            }
        )
    result = compare(cases)
    require(result["stop"]["context"] == s.read(SOURCE)["all"]["context"], "Reference")
    return {
        "plan": digest(PLAN),
        "seal": digest(ROOT / "seal"),
        "summary": result,
        "cases": cases,
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        m.save(PLAN, freeze())
    elif sys.argv[1:] == ["run"]:
        require(freeze() == s.read(PLAN), "Plan")
        ROOT.mkdir()
        with ProcessPoolExecutor(JOBS) as pool:
            list(pool.map(worker, range(JOBS)))
        require(freeze() == s.read(PLAN), "Drift")
        m.save(ROOT / "seal", receipt())
    elif sys.argv[1:] == ["score"]:
        print(json.dumps(score(), indent=2, allow_nan=False))
    else:
        raise ValueError("Action")
