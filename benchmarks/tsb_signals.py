"""Q03. Separate public signal strata. No clinical interpretation."""

import asyncio
import hashlib
import json
import math
import os
import sys
import tempfile
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import tsb_channel_review as review
import tsb_channels as multi
import tsb_sources as single
from check import HERE, LOCK, digest, require
from tsb_inventory import DATA, INDEX

COUNTS = {"ltdb": (9, 5), "mitdb": (8, 13), "svdb": (20, 31)}
BASE_RECEIPT = review.receipt


def manifest(name):
    require(name in COUNTS, "Source")
    return HERE / f"tsb-{name}-files.json"


def ranges(name):
    totals = COUNTS[name]
    sources = {name.upper()}
    with patch.object(single, "SOURCES", sources):
        selected = [(m, {**e, "kind": "U"}) for m, e in single.ranges()]
    with patch.object(multi, "SOURCES", sources):
        selected.extend(multi.ranges())
    counts = Counter(e["kind"] for _, e in selected)
    require(
        counts == dict(zip("UM", totals, strict=True))
        and len({e["local"] for _, e in selected}) == sum(totals),
        "Scope",
    )
    return selected


def inventory(name):
    files = {}
    for member, entry in ranges(name):
        raw = multi.payload(member, entry)
        width, stream = multi.records(raw)
        require(1 <= width <= 32, "Width")
        n = 0
        for row in stream:
            require(
                len(row) == width + 1
                and all(math.isfinite(float(x)) for x in row[:-1]),
                "Features",
            )
            n += 1
        require(n >= 32 and member.filename not in files, "Population")
        files[member.filename] = {
            **entry,
            "rows": n,
            "channels": width,
            "sha256": hashlib.sha256(raw).hexdigest(),
        }
    return {
        "protocol": LOCK,
        "base": digest(INDEX),
        "files": files,
        "source": f"https://physionet.org/content/{name}/1.0.0/",
        "license": "ODC-By-1.0",
        "adapter": digest(Path(__file__)),
    }


def receipt(name):
    with patch.object(review, "MANIFEST", multi.MANIFEST):
        pin = BASE_RECEIPT()
    info = json.loads(manifest(name).read_text())
    require(
        info["base"] == digest(INDEX)
        and info["protocol"] == LOCK
        and info["adapter"] == digest(Path(__file__)),
        "Signal inventory",
    )
    pin["helpers"]["tsb_channel_review.py"] = pin["adapter"]
    pin["helpers"]["tsb_sources.py"] = digest(HERE / "tsb_sources.py")
    pin.update(
        adapter=digest(Path(__file__)),
        inventory=digest(manifest(name)),
        scope=f"{name.upper()} U and M. Official splits. Blocks of 1024 consecutive rows. Signals may be related. Retrospective event detection only.",
    )
    return pin


async def run(name):
    with (
        patch.object(review, "WORK", DATA / name),
        patch.object(review, "MANIFEST", manifest(name)),
        patch.object(review, "receipt", lambda: receipt(name)),
        patch.object(review, "ranges", lambda: ranges(name)),
    ):
        return await review.run()


if __name__ == "__main__":
    task, key = sys.argv[1:]
    require(key in COUNTS, "Unknown source")
    if task == "ranges":
        for _, entry in ranges(key):
            if not (DATA / entry["local"]).exists():
                print(entry["local"], entry["start"], entry["end"])
    elif task == "run":
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            print(json.dumps(asyncio.run(run(key)), indent=2, allow_nan=False))
    else:
        require(task == "inventory", "Mode")
        print(json.dumps(inventory(key), indent=2, sort_keys=True))
