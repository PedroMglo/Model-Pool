"""Private research acquisition. Never import or execute a corpus entry."""

import fcntl
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/R04"
DEST = DATA / "corpora"
INDEX = HERE / "coir-files.json"
SOURCE = HERE / "retrieval-files.json"
TERMS = {
    "CodeSearchNet": "MIT-NC-research",
    "CodeSearchNet-ccr": "MIT-NC-research",
    "apps": "MIT-NC-research",
    "cosqa": "MIT-NC-research",
    "codefeedback-mt": "Apache-2.0",
    "codefeedback-st": "Apache-2.0",
    "synthetic-text2sql": "Apache-2.0",
    "stackoverflow-qa": "CC-BY-SA-3.0",
}


def inventory():
    verify()
    tasks = json.loads(SOURCE.read_text())["R04"]["tasks"]
    require(
        set(tasks) - TERMS.keys() == {"codetrans-contest", "codetrans-dl"}, "Coverage"
    )
    trials = {}
    total = 0
    for name, terms in TERMS.items():
        task = tasks[name]
        meta = DATA / f"{name}-metadata.json"
        doc = json.loads(meta.read_text())
        require(
            doc["id"] == "CoIR-Retrieval/" + name
            and doc["sha"] == task["revision"]
            and not doc["private"]
            and not doc["gated"],
            "Revision",
        )
        files = {f["rfilename"]: f for f in doc["siblings"]}
        for config, size in task["configs"].items():
            require(
                config
                in ("default", "go", "java", "javascript", "php", "python", "ruby"),
                "Language",
            )
            refs = {}
            for role in ("corpus", "queries", "test"):
                folder = "data" if role == "test" else role
                if config != "default":
                    folder = config + "-" + ("qrels" if role == "test" else role)
                key = folder + "/" + role + "-00000-of-00001.parquet"
                entry = files[key]
                require(
                    0 < entry["size"] == entry["lfs"]["size"]
                    and len(entry["lfs"]["sha256"]) == 64,
                    "Blob",
                )
                total += entry["size"]
                refs[role] = {
                    "name": key,
                    "bytes": entry["size"],
                    "sha256": entry["lfs"]["sha256"],
                }
            trials[name + "." + config] = {
                "task": name,
                "config": config,
                "terms": terms,
                "repo": doc["id"],
                "revision": task["revision"],
                "metadata": digest(meta),
                "sizes": size,
                "files": refs,
            }
    require(len(trials) == 18 and 0 < total < 2 * 1024**3, "Size")
    return {
        "protocol": LOCK,
        "source": digest(SOURCE),
        "adapter": digest(Path(__file__)),
        "terms_reference": "https://aclanthology.org/2025.acl-long.1072.pdf#page=9",
        "scope": "Local non-commercial research only. MIT-NC-research denotes MIT with the research restriction reported in section 8 of CoIR. Exclude training and validation relations and one orphan corpus. Private texts. No redistribution.",
        "bytes": total,
        "trials": trials,
    }


def fetch():
    os.umask(0o077)
    expected = inventory()
    require(expected == json.loads(INDEX.read_text()), "Inventory")
    DEST.mkdir(exist_ok=True)
    require(DEST.resolve() == DEST and DEST.is_relative_to(HERE.parent), "Store")
    with (DEST / "acquire.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for tag, item in sorted(
            expected["trials"].items(), key=lambda t: t[1]["sizes"]["test_relations"]
        ):
            folder = DEST / item["task"]
            for ref in item["files"].values():
                path = folder / ref["name"]
                require(
                    path.resolve() == path
                    and shutil.disk_usage(DATA).free >= 20 * 1024**3,
                    "Storage",
                )
                if not path.exists():
                    subprocess.run(
                        [
                            str(HERE.parent / ".venv/bin/hf"),
                            "download",
                            item["repo"],
                            ref["name"],
                            "--repo-type",
                            "dataset",
                            "--revision",
                            item["revision"],
                            "--local-dir",
                            str(folder),
                            "--max-workers",
                            "1",
                            "--quiet",
                        ],
                        check=True,
                        stdout=subprocess.DEVNULL,
                        timeout=600,
                        env={
                            **os.environ,
                            "HF_HOME": str(DEST / "cache"),
                            "HF_HUB_DISABLE_IMPLICIT_TOKEN": "1",
                            "HF_HUB_DISABLE_TELEMETRY": "1",
                        },
                    )
                require(
                    path.stat().st_size == ref["bytes"]
                    and digest(path) == ref["sha256"],
                    "Checksum",
                )
            print(tag, flush=True)


if __name__ == "__main__":
    require(sys.argv[1:] in (["inventory"], ["fetch"]), "Mode")
    if sys.argv[1] == "inventory":
        print(json.dumps(inventory(), indent=2, sort_keys=True))
    else:
        fetch()
