"""Extract only the selected FalAR reference transcripts after prediction sealing."""

import json
from pathlib import Path

from check import HERE, digest, require
from falar_audio import prepare

ROOT = HERE.parent / "artifacts/benchmarks/v1/avask"
PLAN = HERE / "av-pair-plan.json"


def read(path):
    return json.loads(path.read_text())


def verify_seal(work, plan):
    lock = read(work / "commit.json")
    require(
        digest(plan) == lock["plan"]
        and len(lock["files"]) == 64
        and all(
            Path(name).name == name and digest(work / name) == h
            for name, h in lock["files"].items()
        ),
        "Incomplete predictions",
    )
    return lock


def main():
    lock = verify_seal(ROOT, PLAN)
    pin = read(PLAN)
    require(
        all(digest(HERE / k) == h for k, h in pin["files"].items()), "Changed reader"
    )
    targets = prepare(True)
    chosen = {k["id"]: targets[k["id"]] for k in pin["sample"]["falar"]}
    with (ROOT / "references.json").open("x") as stream:
        json.dump(
            {
                "plan": lock["plan"],
                "adapter": digest(Path(__file__)),
                "targets": chosen,
            },
            stream,
            sort_keys=True,
        )


if __name__ == "__main__":
    main()
