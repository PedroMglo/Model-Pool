"""Administrative fetch of the public, mixed AMI headsets. Never run by inference."""

import fcntl
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from media_inventory import DATA, inventory, meetings

AUDIO = DATA / "M05/headsets"
SOURCE = "https://groups.inf.ed.ac.uk/ami/AMICorpusMirror/amicorpus/HeadsetAudio/"
LIMIT = 170 * 1024**2
BUDGET = 12 * 1024**3


def keys():
    verify()
    require(
        inventory() == json.loads((HERE / "media-files.json").read_text()),
        "Input drift",
    )
    result = {k: s for s, k, _ in meetings()}
    require(
        len(result) == 137
        and all(re.fullmatch(r"[A-Z]{2}[0-9]{4}[a-d]", k) for k in result),
        "IDs",
    )
    return result


def acquire(key):
    path = AUDIO / (key + ".Mix-Headset.wav")
    receipt = AUDIO / (key + ".json")
    if receipt.exists():
        r = json.loads(receipt.read_text())
        require(
            r["source"] == SOURCE + path.name and r["sha256"] == digest(path),
            "Changed audio",
        )
        return r["bytes"]
    require(not path.exists(), "Unrecorded file")
    with tempfile.NamedTemporaryFile(dir=AUDIO, delete=False) as tmp:
        result = subprocess.run(
            [
                "curl",
                "--disable",
                "--proto",
                "=https",
                "--fail",
                "--silent",
                "--show-error",
                "--connect-timeout",
                "30",
                "--max-time",
                "360",
                "--max-filesize",
                str(LIMIT),
                "--output",
                tmp.name,
                "--write-out",
                "%{response_code} %{size_download}",
                SOURCE + path.name,
            ],
            check=False,
            text=True,
            capture_output=True,
            timeout=1200,
        )
        if result.returncode:
            print(key, "unavailable", result.returncode, result.stdout[:3], flush=True)
            raise RuntimeError("Audio source unavailable, stop acquisition")
        size = Path(tmp.name).stat().st_size
        require(result.stdout == f"200 {size}" and 44 < size <= LIMIT, "Size")
        header = tmp.read(12)
        require(
            header[:4] == b"RIFF"
            and header[8:] == b"WAVE"
            and int.from_bytes(header[4:8], "little") == size - 8,
            "Wave",
        )
        Path(tmp.name).rename(path)
    row = {"source": SOURCE + path.name, "bytes": size, "sha256": digest(path)}
    with receipt.open("x") as f:
        json.dump(row, f, sort_keys=True)
    return size


def main():
    os.umask(0o077)
    ids = keys()
    AUDIO.mkdir(exist_ok=True)
    require(
        not AUDIO.is_symlink()
        and AUDIO.resolve().is_relative_to(HERE.parent.resolve()),
        "Local storage",
    )
    with (AUDIO / "fetch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        total = 0
        for i, k in enumerate(
            sorted(ids, key=lambda k: (("train", "val", "test").index(ids[k]), k))
        ):
            require(
                shutil.disk_usage(AUDIO).free >= 20 * 1024**3
                and total + LIMIT <= BUDGET,
                "Disk limit",
            )
            total += acquire(k)
            print(i + 1, total, flush=True)
        print(LOCK, digest(Path(__file__)), flush=True)


if __name__ == "__main__":
    main()
