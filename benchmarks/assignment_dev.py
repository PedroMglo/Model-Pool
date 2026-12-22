"""Private development replay of the three previously evaluated catalogues."""

import json
import os
from pathlib import Path
from unittest.mock import patch

import cascade_trial as main
from check import digest, require
from disconnected_trial import network

from model_pool_mcp import search
from model_pool_mcp.contracts import Request
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.references import grant, revoke
from model_pool_mcp.service import execute

ROOT = main.ROOT.parent / "assignment-dev"


def capture(home, left, right, expected):
    refs, matrices = [], {}
    original = search._alignment_scores

    def trace(run, sources, items, name, batches):
        signature, matrix = original(run, sources, items, name, batches)
        matrices[name] = matrix
        return signature, matrix

    try:
        for i, col in enumerate((left, right)):
            path = home / f"{i}.txt"
            path.write_text("\n".join(col))
            refs.append(grant(path)["file_ref"])
        req = Request(
            capabilities=["align"],
            file_refs=refs,
            policy=main.prior.POLICY,
            inputs={"alignment_mode": "cascade", "alignment_overflow": "pool"},
        )
        with patch.object(search, "_alignment_scores", trace):
            out = execute(req)
        actual = main.validate(out, left, right, "cascade")
        require(
            actual["links"] == expected["links"]
            and actual["review"] == expected["review"],
            "Replay mismatch",
        )
        require(list(matrices) == main.prior.ENCODERS, "Incomplete models")
        return matrices
    finally:
        for token in refs:
            revoke(token)


def run(home):
    network()
    pin = json.loads(main.PLAN.read_text())
    require(main.freeze() == pin, "Archived environment required")
    sealed = json.loads((main.WORK / "seal").read_text())
    require(sealed["plan"] == digest(main.PLAN), "Plan moved")
    _, items = main.inventory()
    ROOT.mkdir()
    files = {}
    for name, rows in items.items():
        for idx, a, b in main.base.groups(rows):
            old = main.WORK / f"{name}-{idx}-cascade.json"
            require(digest(old) == sealed["files"][old.name], "Old result moved")
            matrices = capture(
                home,
                [rows[k][0] for k in a],
                [rows[k][1] for k in b],
                json.loads(old.read_text()),
            )
            path = ROOT / f"{name}-{idx}.json"
            with path.open("x") as stream:
                json.dump(
                    {"matrices": matrices, "answers": [b.index(k) for k in a]},
                    stream,
                    allow_nan=False,
                )
            files[path.name] = digest(path)
            print(path.name, flush=True)
    require(fingerprint() == pin["engines"]["cascade"], "Engine changed")
    network()
    with (ROOT / "seal").open("x") as stream:
        json.dump(
            {
                "adapter": digest(Path(__file__)),
                "original": digest(main.WORK / "seal"),
                "files": files,
            },
            stream,
            sort_keys=True,
        )


if __name__ == "__main__":
    with (
        main.prior.store(main.prior.ENCODERS) as home,
        patch.dict(os.environ, XDG_RUNTIME_DIR=str(home)),
    ):
        run(home)
