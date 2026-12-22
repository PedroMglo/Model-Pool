"""Reproducible, chronological Q01 load diagrams. Last 2015 stamp is outside 2014."""

import hashlib
import json
from datetime import datetime, timedelta
from zipfile import ZipFile

import numpy as np
from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/Q01"
ARCHIVE = DATA / "uci.zip"
SHA = "f6c4d0e0df12ecdb9ea008dd6eef3518adb52c559d04a9bac2e1b81dcfc8d4e1"
N = 365 * 96
PERIOD = 96
HORIZON = 24
PAST = 672


def prepare():
    verify()
    require(digest(ARCHIVE) == SHA, "Invalid UCI archive")
    matrix = np.empty((2 * N, 370))
    start = datetime(2013, 1, 1)
    first = datetime(2011, 1, 1, 0, 15)
    step = timedelta(minutes=15)
    rows = 0
    with ZipFile(ARCHIVE) as z, z.open("LD2011_2014.txt") as f:
        ids = [k.strip('"') for k in f.readline().decode().strip().split(";")[1:]]
        require(len(set(ids)) == len(ids) == 370, "UCI client columns")
        for i, line in enumerate(f):
            stamp, values = line.split(b";", 1)
            when = datetime.fromisoformat(stamp.decode().strip('"'))
            require(when == first + i * step, "Time grid")
            if start <= when < datetime(2015, 1, 1):
                fields = values.replace(b",", b".").split(b";")
                require(len(fields) == len(ids), "UCI fields")
                matrix[rows] = fields
                rows += 1
    require(rows == 2 * N and np.isfinite(matrix).all(), "Data incomplete")
    ranked = sorted(
        ids, key=lambda k: (hashlib.sha256(f"v1/Q01/{k}".encode()).digest(), k)
    )
    by_split = {"dev": ranked[:74], "evaluation": ranked[74:]}
    index = {
        "lock": LOCK,
        "dataset": "Artur Trindade, 2015. ElectricityLoadDiagrams20112014. CC BY 4.0",
        "doi": "https://doi.org/10.24432/C58C86",
        "sha256": SHA,
        "source_rows": i + 1,
        "splits": {},
    }
    for split, names in by_split.items():
        path = DATA / (split + ".npy")
        np.save(path, matrix[:, [ids.index(k) for k in names]].T)
        index["splits"][split] = {"clients": names, "sha256": digest(path)}
    (DATA / "split.json").write_text(json.dumps(index, indent=2) + "\n")


def clients(split):
    verify()
    index = json.loads((HERE / "uci-files.json").read_text())
    require(index["sha256"] == SHA and index["lock"] == LOCK, "Q01 receipt")
    partition = index["splits"][split]
    path = DATA / (split + ".npy")
    require(digest(path) == partition["sha256"], "Split changed")
    for name, row in zip(
        partition["clients"],
        np.load(path, mmap_mode="r", allow_pickle=False),
        strict=True,
    ):
        calibration = row[:N]
        cap = (
            np.quantile(calibration, 0.95, method="inverted_cdf")
            if max(calibration) > 0
            else None
        )
        windows = np.lib.stride_tricks.sliding_window_view(
            row[N - PAST :], PAST + HORIZON
        )[::HORIZON]
        yield name, cap, windows[:, :PAST], windows[:, PAST:]


if __name__ == "__main__":
    prepare()
