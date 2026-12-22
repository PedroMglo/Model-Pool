"""Fetch only the 137 fixed public PCM recordings. Separate from inference."""

import fcntl
import json
import os
import shutil
import subprocess
import sys
import wave
from pathlib import Path

from ami_download import AUDIO, BUDGET, LIMIT, keys
from check import HERE, LOCK, digest, require

REPO = "ggfox00000/dia-AMICorpus-all"
REV = "a249db53de253a3a0a864c93a51d613159dfec7c"
META = AUDIO.parent / "mirror-blobs.json"
DEST = AUDIO / "mirror"
INDEX = HERE / "ami-audio-files.json"


def name(key):
    return f"amicorpus/{key}/audio/{key}.Mix-Headset.wav"


def recording(key):
    if key == "ES2004a":
        return AUDIO / Path(name(key)).name
    return DEST / name(key)


def inputs():
    meta = json.loads(META.read_text())
    require(
        meta["id"] == REPO
        and meta["sha"] == REV
        and not meta["private"]
        and not meta["gated"]
        and meta["cardData"]["license"] == "cc-by-4.0",
        "Metadata",
    )
    files = {x["rfilename"]: x for x in meta["siblings"]}
    result = {}
    for key, part in keys().items():
        item = files[name(key)]
        require(44 < item["size"] == item["lfs"]["size"] <= LIMIT, "Size")
        result[key] = {
            "split": part,
            "bytes": item["size"],
            "sha256": item["lfs"]["sha256"],
        }
    require(sum(v["bytes"] for v in result.values()) == 8307546285 <= BUDGET, "Scope")
    require(
        digest(recording("ES2004a")) == result["ES2004a"]["sha256"],
        "Direct recording mismatch",
    )
    return result


def fetch():
    os.umask(0o077)
    ids = inputs()
    require(
        not DEST.is_symlink() and AUDIO.resolve().is_relative_to(HERE.parent.resolve()),
        "Local storage",
    )
    with (AUDIO / "fetch.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for i, k in enumerate(
            sorted(
                ids, key=lambda k: (("train", "val", "test").index(ids[k]["split"]), k)
            )
        ):
            require(shutil.disk_usage(AUDIO).free >= 20 * 1024**3, "Disk reserve")
            path = recording(k)
            if not path.exists():
                subprocess.run(
                    [
                        str(HERE.parent / ".venv/bin/hf"),
                        "download",
                        REPO,
                        name(k),
                        "--repo-type",
                        "dataset",
                        "--revision",
                        REV,
                        "--local-dir",
                        str(DEST),
                        "--max-workers",
                        "1",
                        "--quiet",
                    ],
                    env={
                        **os.environ,
                        "HF_HOME": str(AUDIO / "cache"),
                        "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
                        "HF_HUB_DISABLE_TELEMETRY": "1",
                    },
                    timeout=600,
                    check=True,
                    stdout=subprocess.DEVNULL,
                )
            require(
                path.stat().st_size == ids[k]["bytes"]
                and digest(path) == ids[k]["sha256"],
                "Digest",
            )
            print(i + 1, flush=True)


def inventory():
    files = inputs()
    for k, item in files.items():
        path = recording(k)
        require(
            path.stat().st_size == item["bytes"] and digest(path) == item["sha256"],
            "File",
        )
        with wave.open(str(path), "rb") as wav:
            channels = wav.getnchannels()
            require(
                channels in (1, 2)
                and (wav.getsampwidth(), wav.getframerate(), wav.getcomptype())
                == (2, 16000, "NONE"),
                "PCM",
            )
            item["channels"] = channels
            item["frames"] = wav.getnframes()
            require(0 < item["frames"] * channels * 2 <= item["bytes"] - 44, "Length")
    return {
        "protocol": LOCK,
        "source": REPO,
        "revision": REV,
        "license": "CC-BY-4.0",
        "direct_match": "ES2004a",
        "adapter": digest(Path(__file__)),
        "metadata": digest(META),
        "inventory": digest(HERE / "media-files.json"),
        "files": files,
    }


if __name__ == "__main__":
    require(sys.argv[1:] in (["fetch"], ["inventory"]), "Mode")
    if sys.argv[1] == "fetch":
        fetch()
    else:
        print(json.dumps(inventory(), indent=2, sort_keys=True))
