"""Independent transfer to CLINC OOS+. Keep every official evaluation request."""

import json
import subprocess
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import banking_vectors as base
from check import HERE, digest, require
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from model_pool_mcp.qualification import seal

ROOT = HERE.parent / "artifacts/benchmarks/v1/clinc_oos"
WORK = ROOT / "vectors"
PLAN = HERE / "clinc-vectors-plan.json"
SIZES = {"train": 15250, "test": 5500}
FILES = {
    "plus/train-00000-of-00001.parquet": "30188119cf9f86fc9db27e1c22442d091cb5cb0913c9496f945fe11e7a02a28f",
    "plus/test-00000-of-00001.parquet": "3e60e45b25bf86543aa5df8ba4fcc674114164e6184f0197690648c2908d0102",
    "README.md": "e28704a3c04f6b05c286ca2a8891bbf32c69c000dedfc5825d6e1713369b7a89",
}
OUTSIDE = 42


def column(split, field):
    key = f"plus/{split}-00000-of-00001.parquet"
    require(digest(ROOT / "in" / key) == FILES[key], "Input")
    version, values = json.loads(
        subprocess.check_output(
            [
                ROOT.parent / "Q05/reader/bin/python",
                "-I",
                HERE / "clinc_read.py",
                split,
                field,
            ],
            timeout=60,
        )
    )
    require(version == "26.0.1" and len(values) == SIZES[split], "Schema")
    rows = {f"{split}-{i}": x for i, x in enumerate(values)}
    return {i: rows[i] for i in sorted(rows, key=seal)}


def inventory():
    network()
    require(digest(ROOT / "in/README.md") == FILES["README.md"], "Data card")
    return {
        role: {i: t.strip() for i, t in column(split, "text").items()}
        for role, split in (("passage", "train"), ("query", "test"))
    }


def plan(parts):
    require(
        all(0 < len(t) <= 136 for rows in parts.values() for t in rows.values()),
        "Length",
    )
    common = base.plan(parts)
    require(common["overlap"] == 2, "Overlap")
    return {
        **common,
        "helpers": {
            **common["helpers"],
            "clinc_vectors.py": digest(HERE / "clinc_vectors.py"),
            "clinc_read.py": digest(HERE / "clinc_read.py"),
        },
        "files": FILES,
        "delivery": digest(HERE / "results/delivery-banking.json"),
        "prior": digest(HERE / "results/banking-missing.json"),
        "source": "Larson et al. CLINC OOS+, clinc/clinc_oos, English, CC BY 3.0. Private research. No commands executed.",
        "revision": "155b9c710419136e17307b80d0a13e68cd46b4ec",
        "outside": OUTSIDE,
        "execution": "Full official plus train (15250) and test (5500). No validation or threshold tuning. Preview and analyze all batches of up to 16. Eight edge batches checked via PT and EN diagnostic ask and CLI. Only texts enter the model. Consumer uses train labels after embedding, test labels only after both policies sealed. No retries.",
        "primary": "Compare reserved unanimity against unanimous BM25, E5, MiniLM, triple and BM25+MiniLM, consensus and cascade. Exclude all out-of-scope training examples in main arm as in prior restricted inventory. Measure pooled precision on proposals and total coverage, false proposals on 1000 unsupported requests, errors and omissions on 4500 supported. Score cost 10 per wrong and 1 per withheld supported request. Require >=98% precision, fewer false proposals than cascade, and lower loss against all qualifying individual methods with positive paired lower bounds before recommending replication.",
        "secondary": "Repeat after including 250 marked out-of-scope training examples, rejecting outside votes. No added inference. Compare paired changes, sensitivity at costs 1 and 50 and disjoint queries. No promotion. Separately report top-eight availability for supported requests.",
    }


def lane(items):
    with patch.object(base, "WORK", WORK):
        base.lane(items)


def audit(parts):
    with patch.multiple(base, WORK=WORK, PLAN=PLAN):
        return base.audit(parts)


def main(action):
    start = time.monotonic()
    parts = inventory()
    pin = plan(parts)
    if action == "pin":
        save(PLAN, pin)
        return
    require(action == "run" and read(PLAN) == pin, "Plan")
    items = list(enumerate(base.vectors.batches(parts)))
    WORK.mkdir(mode=0o700)
    workers = pin["jobs"]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        list(pool.map(lane, [items[i::workers] for i in range(workers)]))
    require(plan(inventory()) == pin, "Final drift")
    hashes = [digest(WORK / f"{i}.json") for i, _ in items]
    elapsed = time.monotonic() - start
    require(elapsed <= base.vectors.SHARED_SECONDS, "Deadline")
    save(WORK / "seal", {"plan": digest(PLAN), "hashes": hashes, "seconds": elapsed})


if __name__ == "__main__":
    main(sys.argv[1])
