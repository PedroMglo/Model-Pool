"""Last independent Q05 stratum. Suppress missing histories before interprocess transfer."""

import json
import math
import os
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from unittest.mock import patch

from check import HERE, digest, require
from gift_grouped import DATA, INDEX, PARTS, describe, freeze, worker

KEY = "temperature_rain/D/short"
JOBS = 4


def origins(targets):
    from gift_partitions import batches

    parts = json.loads(PARTS.read_text())["partitions"][KEY]
    spec = json.loads(INDEX.read_text())["entries"][KEY]
    require(not spec["overlap"] and parts["origins"] == 96216, "Population")
    index = 0
    for b in batches(spec):
        for series in b.column("target"):
            y = series.as_py()
            for step in range(parts["windows"], 0, -1):
                end = len(y) - step * spec["horizon"]
                values = y[end : end + spec["horizon"]] if targets else y[:end]
                if not all(x is not None and math.isfinite(x) for x in values):
                    values = [None]
                yield [index, values]
                index += 1
    require(index == parts["origins"], "Count")


def load(mode):
    p = subprocess.run(
        [str(DATA / "reader/bin/python"), str(Path(__file__).resolve()), mode],
        capture_output=True,
        text=True,
        timeout=240,
        check=True,
    )
    return {(KEY, i): values for i, values in json.loads(p.stdout)}


def receipt():
    pin = freeze()
    pin["helpers"]["gift_grouped.py"] = digest(HERE / "gift_grouped.py")
    pin.update(
        scope=[KEY],
        adapter=digest(Path(__file__)),
        workers=JOBS,
        population="all 96216 origins, nonfinite histories omitted with counts before scoring",
    )
    return pin


def run():
    start = time.monotonic()
    pin = receipt()
    folder = Path(tempfile.mkdtemp(dir=DATA, prefix="weather-"))
    print(folder.name, file=sys.stderr, flush=True)
    (folder / "freeze.json").write_text(json.dumps(pin, sort_keys=True))
    tasks = list(load("history").items())
    require(len(tasks) == 96216, "Missing histories")
    files = [folder / f"shard-{i}.jsonl" for i in range(JOBS)]
    with ProcessPoolExecutor(max_workers=JOBS) as pool:
        list(
            pool.map(
                worker, [(tasks[i::JOBS], path, pin) for i, path in enumerate(files)]
            )
        )
    require(receipt() == pin, "Drift")
    manifest = folder / "predictions.json"
    hashes = {p.name: digest(p) for p in files}
    manifest.write_text(json.dumps(hashes, sort_keys=True))
    require(all(digest(p) == hashes[p.name] for p in files), "Seal")
    rows = sorted(
        json.loads(line) for p in files for line in p.read_text().splitlines()
    )
    truth = load("targets")
    require([(k, i) for k, i, _ in rows] == sorted(truth), "Population")
    success = [row for _, _, row in rows if "cost" in row]
    durations = sorted(row["total"] for row in success)
    audits = sum(r["audit"] for r in success)
    return {
        "receipt": pin,
        "sealed": digest(manifest),
        **describe(rows, truth),
        "parity": audits,
        "traces": sum(len(r["cost"]) for r in success) + audits * 3,
        "predicted": len(success),
        "models_loaded": 0,
        "generative_calls": 0,
        "seconds": {
            name: sum(row["cost"][name] for row in success)
            for name in ("rolling", "local")
        },
        "component_seconds": sum(r["components"] for r in success),
        "peak_kib": max(r["peak"] for r in success),
        "case_max": max(durations),
        "p50": durations[math.ceil(0.5 * len(success)) - 1],
        "p95": durations[math.ceil(0.95 * len(success)) - 1],
        "wall_seconds": time.monotonic() - start,
    }


if __name__ == "__main__":
    if len(sys.argv) > 1:
        require(sys.argv[1] in ("history", "targets"), "selector")
        print(json.dumps(list(origins(sys.argv[1] == "targets")), allow_nan=False))
    else:
        with (
            tempfile.TemporaryDirectory() as home,
            patch.dict(os.environ, MODEL_POOL_HOME=home),
        ):
            print(json.dumps(run(), indent=2, allow_nan=False))
