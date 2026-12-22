"""Repeat only the four generated parity checks after aligning abstention responses."""

import asyncio
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import modality_controls as base
from check import HERE, digest, require, server
from modality_transfer import NEW


async def run():
    source = HERE / "results/modality-new.json"
    initial = json.loads(source.read_text())
    folder = base.DEST.with_name("modality-new")
    files = [folder / k for k in initial["receipt"]["files"]]
    require(
        digest(HERE / "modality_transfer.py") == initial["adapter"], "Prior adapter"
    )
    receipt = base.pin(files)
    for k in (
        "helpers",
        "files",
        "adapter",
        "models",
        "policy",
        "prompts",
        "case_seconds",
    ):
        require(receipt[k] == initial["receipt"][k], "Control drift")
    rows = []
    with patch.object(base, "FIXTURES", NEW):
        async with server() as (session, _):
            await base.call(session, "capabilities", {})
            for i in range(len(NEW)):
                row = await base.case(session, files, i, 0, 1)
                rows.append(row)
    require(base.pin(files) == receipt, "Provider drift")
    return {
        "source": digest(source),
        "receipt": receipt,
        "adapter": digest(Path(__file__)),
        "cases": rows,
        "scope": "Generated replay for transport diagnostics only. Same four mixed-source conflicts, original controls retained. No additional quality evidence.",
    }


if __name__ == "__main__":
    models = base.root() / "models"
    with (
        tempfile.TemporaryDirectory() as td,
        patch.dict(os.environ, MODEL_POOL_HOME=td),
    ):
        local = Path(td) / "models"
        local.mkdir()
        for name in base.MODELS:
            (local / name).symlink_to((models / name).resolve(strict=True))
        print(json.dumps(asyncio.run(run()), indent=2, allow_nan=False))
