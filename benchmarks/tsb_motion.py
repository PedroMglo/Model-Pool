"""Further Q03 strata. Reuse the frozen channel evaluator unchanged."""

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

MANIFEST = HERE / "tsb-motion-files.json"
SOURCES = {
    "OPPORTUNITY": [
        "CC-BY-4.0",
        "https://archive.ics.uci.edu/dataset/226/opportunity+activity+recognition",
    ],
    "Daphnet": [
        "CC-BY-4.0",
        "https://archive.ics.uci.edu/dataset/245/daphnet+freezing+of+gait",
    ],
    "NAB": ["GPL", "https://github.com/numenta/NAB"],
}
EXPECTED = {"OPPORTUNITY/U": 29, "Daphnet/U": 1, "Daphnet/M": 1, "NAB/U": 28}
BASE_RECEIPT = review.receipt


def ranges():
    with patch.object(single, "SOURCES", SOURCES):
        selected = [(m, {**e, "kind": "U"}) for m, e in single.ranges()]
    with patch.object(multi, "SOURCES", {"Daphnet": SOURCES["Daphnet"]}):
        selected.extend(multi.ranges())
    counts = Counter(e["source"] + "/" + e["kind"] for _, e in selected)
    require(
        counts == EXPECTED and len({e["local"] for _, e in selected}) == len(selected),
        "Scope",
    )
    return selected


def inventory():
    files = {}
    for member, entry in ranges():
        raw = multi.payload(member, entry)
        width, stream = multi.records(raw)
        require(1 <= width <= 32, "Channels")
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
        "sources": SOURCES,
        "files": files,
        "adapter": digest(Path(__file__)),
    }


def receipt():
    with patch.object(review, "MANIFEST", multi.MANIFEST):
        pin = BASE_RECEIPT()
    info = json.loads(MANIFEST.read_text())
    require(
        info["base"] == digest(INDEX)
        and info["protocol"] == LOCK
        and info["adapter"] == digest(Path(__file__)),
        "Motion manifest",
    )
    pin["helpers"]["tsb_channel_review.py"] = pin["adapter"]
    pin["helpers"]["tsb_sources.py"] = digest(HERE / "tsb_sources.py")
    pin.update(
        adapter=digest(Path(__file__)),
        inventory=digest(MANIFEST),
        scope="OPPORTUNITY U, Daphnet U and M, NAB U. Official splits and 1024 consecutive rows. NAB replication only. Related signals and recordings are not independent.",
    )
    return pin


async def run():
    # Bind the original runner to a distinct work directory and inventory.
    with (
        patch.object(review, "WORK", DATA / "motion"),
        patch.object(review, "MANIFEST", MANIFEST),
        patch.object(review, "receipt", receipt),
        patch.object(review, "ranges", ranges),
    ):
        return await review.run()


if __name__ == "__main__":
    if sys.argv[1:] == ["ranges"]:
        for _, entry in ranges():
            if not (DATA / entry["local"]).exists():
                print(entry["local"], entry["start"], entry["end"])
    elif sys.argv[1:] == ["run"]:
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
    else:
        require(not sys.argv[1:], "Arguments")
        print(json.dumps(inventory(), indent=2, sort_keys=True))
