"""Distinguish a smaller candidate pool from mere changes to batch composition."""

import asyncio
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import single_fields_audit as audit
from check import HERE, LOCK, digest, require

b, f, p = audit.b, audit.f, audit.p
r = p.r
ARM = r.ARM
MODES = ("quota", "shuffle")
ROOT = b.BASE / "quota"
PLAN = HERE / "quota-plan.json"
SOURCE = HERE / "results/single-fields-audit.json"


def choose(i, view, mode):
    links = p.prior(i, view, ARM)["links"]
    count = len(p.prior(i, view, "consensus")["links"])
    require(0 < count <= len(links) and mode in MODES, "Size")
    ordered = sorted(links, key=lambda x: b.seal(["control-v1", i, view, *x]))
    if mode == "quota":
        keep = set(map(tuple, ordered[:count]))
        return [x for x in links if tuple(x) in keep]
    return ordered


def freeze():
    pin = b.freeze()
    require(audit.score() == b.read(SOURCE), "Source")
    return {
        "protocol": LOCK,
        "engine": pin["engine"],
        "network": pin["isolation"],
        "adapter": digest(Path(__file__)),
        "reference": digest(SOURCE),
        "jobs": p.JOBS,
        "batches": b.seal(
            [choose(i, v, m) for i in range(b.BLOCKS) for v in f.q.VIEWS for m in MODES]
        ),
        "design": "Known E5 proposals and strict control results. Fixed hash of view, block and zero-based pair indices, no labels. Quota keeps as many as consensus by hash then restores proposal order. Shuffle keeps all solo proposals, repartitions by the same hash. Same bounded batches, E5 four-of-four and two denial controls, rotate order. Seal before joining labels. No retries.",
        "primary": "Compare both to E5 alone and consensus then E5. Test if controls also prevent the two partial mistakes without higher partial loss than team. Also report disjoint, gains and losses vs solo, individual steps and loads within 64 per block per view. Quota borrows team size only and is not deployable. One draw each. No qualification.",
    }


async def run(part):
    pin = b.read(PLAN)
    groups, fields = f.inventory()
    with b.bitext.store(f.METHODS) as home:
        require(
            b.fingerprint() == pin["engine"] and b.network() == pin["network"], "Engine"
        )
        async with b.server() as (client, protocol):
            for i in range(part, b.BLOCKS, p.JOBS):
                cases = {}
                start = time.monotonic()
                for vi, view in enumerate(f.q.VIEWS):
                    rows = {}
                    for mode in MODES[:: 1 if (vi + i) % 2 == 0 else -1]:
                        runs = []
                        for j, chunk in enumerate(f.chunks(choose(i, view, mode))):
                            (_, left), (_, right) = f.inputs(
                                chunk, groups[i][view], fields
                            )
                            row = await r.request(
                                client, home, left, right, ARM, r.RULE
                            )
                            runs.append(row)
                            print(
                                i,
                                view,
                                mode,
                                j,
                                round(row["seconds"], 2),
                                file=sys.stderr,
                                flush=True,
                            )
                        rows[mode] = runs
                    cases[view] = rows
                elapsed = time.monotonic() - start
                require(elapsed < f.LIMIT, "Deadline")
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
        with ProcessPoolExecutor(p.JOBS) as pool:
            list(pool.map(batch, range(p.JOBS)))
        require(freeze() == b.read(PLAN), "Drift")
        f.save(ROOT / "seal", receipt())
    else:
        raise ValueError("Action")
