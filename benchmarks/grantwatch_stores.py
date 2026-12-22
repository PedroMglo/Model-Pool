"""Probe the two local stores from the installed candidate during its live suite."""

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

from model_pool_mcp import policy


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--revision",
        choices=(
            "grantwatch",
            "textscan",
            "roworder",
            "claimpath",
            "pairnli",
            "pairlimit",
            "linproof",
            "workeruid",
            "rateproof",
            "traceaudit",
        ),
        default="grantwatch",
    )
    args = parser.parse_args()
    folder = args.folder.resolve(strict=True)
    here = Path(__file__).resolve().parent
    if not (
        folder.is_relative_to(here.parent / "artifacts/benchmarks")
        and Path(policy.__file__).is_relative_to(folder / "env")
        and Path(sys.prefix) == folder / "env"
        and os.environ.get("OMP_THREAD_LIMIT") == "1"
        and (folder / "live.log").exists()
        and not (folder / "rollback-install.log").exists()
    ):
        raise ValueError("Expected the clean installation during its live suite")
    matrix = (here / f"results/reuse-{args.revision}.json").read_bytes()
    target = json.loads(matrix)["profiles"]["full"]
    empty = json.loads((folder / "candidate.json").read_text())
    result = {}
    for name, expected in (("empty", empty), ("live", target)):
        os.environ["MODEL_POOL_HOME"] = str(folder / name)
        value = policy.fingerprint()
        if value != expected["engine"] or expected["wheel"] != target["wheel"]:
            raise ValueError("Store or wheel differs")
        result[name] = value
    result.update(
        wheel=target["wheel"],
        thread_limit=1,
        matrix=hashlib.sha256(matrix).hexdigest(),
        scope="Same installed CPython 3.12 package during the clean trial, varying only the local store. Empty store matches the installation probe. Live store matches the full regression profile.",
    )
    with (folder / "store-probes.json").open("x") as out:
        print(json.dumps(result, indent=2), file=out)


if __name__ == "__main__":
    run()
