"""Audit only training histories and original IDs. Never use targets as linkage keys."""

import hashlib
import json
import struct
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from gift_partitions import INDEX, batches
from m4_inventory import DATA, records


def identify(y):
    return hashlib.sha256(struct.pack(f"<{len(y)}f", *y)).digest()


def run():
    verify()
    files = json.loads(INDEX.read_text())
    refs = [
        HERE / n
        for n in (
            "m4-files.json",
            "uci-files.json",
            "gift-files.json",
            "gift_partitions.py",
            "m4_inventory.py",
        )
    ]
    m4, uci = [json.loads(p.read_text()) for p in refs[:2]]
    groups = {}
    for key, spec in files["entries"].items():
        if not spec.get("overlap"):
            continue
        if spec["overlap"] == "Q04":
            freq = key.split("/")[0].removeprefix("m4_")
            source = m4["archives"][freq]
            h = spec["horizon"]
            require(
                source["horizon"] == h
                and digest(DATA / f"{freq}.zip") == source["sha256"],
                "M4",
            )
            known = Counter(identify(y) for _, y, _ in records(freq))
            other = Counter(
                identify(row.as_py()[:-h])
                for batch in batches(spec)
                for row in batch.column("target")
            )
        else:
            known = Counter(
                uci["splits"]["dev"]["clients"] + uci["splits"]["evaluation"]["clients"]
            )
            other = Counter(
                str(row) for batch in batches(spec) for row in batch.column("item_id")
            )
        groups[key] = {
            "source": spec["overlap"],
            "prior": known.total(),
            "current": other.total(),
            "matched": (known & other).total(),
            "unique_matched": len(known & other),
            "unmatched": (other - known).total(),
            "missing_from_current": (known - other).total(),
        }
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "inputs": {p.name: digest(p) for p in refs},
        "linkage": "Multiset intersection of training series converted to little-endian float32 for M4, exact original customer ID for electricity. All configurations treated as replications, including unmatched cases.",
        "groups": groups,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
