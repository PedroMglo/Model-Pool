"""New generated scenarios and separate replay of the failed development checks."""

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import modality_controls as base
from check import HERE, digest, require

NEW = [
    (
        "en",
        "The harbour gate is {} this morning.",
        "This morning the harbour gate is {}.",
        "open",
        "closed",
    ),
    (
        "en",
        "The building proposal was {} yesterday.",
        "Yesterday the building proposal was {}.",
        "approved",
        "rejected",
    ),
    (
        "pt",
        "O portão principal está {} agora.",
        "Agora o portão principal está {}.",
        "aberto",
        "fechado",
    ),
    (
        "pt",
        "A proposta de transporte foi {} ontem.",
        "Ontem a proposta de transporte foi {}.",
        "aprovada",
        "rejeitada",
    ),
]


async def trial(mode):
    source = HERE / "results/modality-controls.json"
    baseline = json.loads(source.read_text())
    require(
        digest(HERE / "modality_controls.py") == baseline["receipt"]["adapter"],
        "Harness drift",
    )
    scenarios = NEW if mode == "new" else base.FIXTURES
    with (
        patch.object(base, "DEST", base.DEST.with_name("modality-" + mode)),
        patch.object(base, "FIXTURES", scenarios),
    ):
        report = await base.run()
    if mode == "replay":
        require(
            report["receipt"]["files"] == baseline["receipt"]["files"], "Fixture drift"
        )
    return {
        "adapter": digest(Path(__file__)),
        "initial": digest(source),
        "mode": mode,
        **report,
    }


if __name__ == "__main__":
    require(sys.argv[1:] in (["new"], ["replay"]), "Mode")
    models = base.root() / "models"
    with (
        tempfile.TemporaryDirectory() as td,
        patch.dict(os.environ, MODEL_POOL_HOME=td),
    ):
        local = Path(td) / "models"
        local.mkdir()
        for name in base.MODELS:
            (local / name).symlink_to((models / name).resolve(strict=True))
        print(json.dumps(asyncio.run(trial(sys.argv[1])), indent=2, allow_nan=False))
