"""Resume the GDP capture after a lost response. Never reissue a page request."""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import bulletin
import yearbook as study
from check import HERE, LOCK, digest, require
from isolation_probe import connect

from model_pool_mcp.catalog import root

DATA = study.DATA
FOLDER = DATA / "gdp"
RESTART = HERE / "yearbook-resume.json"
# Lower bound from the creation second of the original acquisition log.
START = 1797699637
LAST = 8
LOST = 8


def pin():
    require(study.pin() == json.loads(study.PLAN.read_text()), "Changed environment")
    log = DATA / "gdp.log"
    require(
        "KeyError: 'peak_tree_rss_kib'" in log.read_text()
        and log.stat().st_mtime > START,
        "Unexpected interruption",
    )
    return {
        "protocol": LOCK,
        "plan": digest(study.PLAN),
        "adapter": digest(Path(__file__)),
        "elapsed_from": START,
        "log": digest(log),
        "prior": {
            f"{n}.json": digest(FOLDER / f"{n}.json") for n in range(1, LAST + 1)
        },
        "other_capture": digest(DATA / "income/decisions"),
        "lost": LOST,
        "previous": digest(HERE / "yearbook-recovery.json"),
        "prior_helper": digest(HERE / "archive/yearbook_recovery.py.txt"),
        "prior_log": digest(DATA / "resume.log"),
        "second_loss": "The recovery helper checked page 9 against 64 rather than 17 pages. Drop its native response; raster was not attempted yet. No request repeated.",
        "next": LOST + 1,
        "scope": "No retries. The original loop wrote both readings only after OCR. No recoverable native or raster result for page 8. Error path lacked peak_tree_rss_kib. Page count succeeded but its timing was not saved. Keep all cells in scope; no resource claims for the lost page. Interrupted wall clock including idle time starts at the creation second of the acquisition log. Both original decision rules and budgets unchanged.",
    }


class Client:
    def __init__(self, client):
        self.client = client

    async def tool(self, *args, **kwargs):
        reply = await self.client.tool(*args, **kwargs)
        if reply["status"] != "ok":
            reply["execution"].setdefault("peak_tree_rss_kib", None)
        return reply


def missing():
    record = {
        "status": "lost",
        "error": "unrecorded_response",
        "text": "",
        "traced": False,
        "seconds": None,
        "checks": {},
        "models": None,
        "peak_kib": None,
    }
    return {
        "page": LOST,
        "native": record,
        "raster": record,
        "render": None,
        "image": None,
        "total": None,
    }


def save(path, record):
    with path.open("x") as f:
        json.dump(record, f, allow_nan=False)


def elapsed():
    value = time.time() - START
    require(0 < value < bulletin.LIMIT, "Budget exhausted")
    return value


async def run():
    import pypdfium2 as pdf

    receipt = pin()
    require(
        receipt == json.loads(RESTART.read_text())
        and set(receipt["prior"]) == {f.name for f in FOLDER.iterdir()},
        "Unexpected prior pages",
    )
    elapsed()
    require(json.loads((FOLDER / "8.json").read_text()) == missing(), "Page 8")
    path = DATA / "gdp.pdf"
    store = root()
    n = study.SOURCES["gdp"]["pages"]
    with (
        tempfile.TemporaryDirectory() as home,
        patch.dict(os.environ, MODEL_POOL_HOME=home, XDG_RUNTIME_DIR=home),
        patch.object(bulletin, "N", n),
        pdf.PdfDocument(path) as doc,
    ):
        require(len(doc) == n, "Changed file")
        (Path(home) / "models").symlink_to((store / "models").resolve())
        async with connect({}, [str(DATA), home]) as server:
            client = Client(server)
            for i in range(LOST + 1, n + 1):
                started = time.monotonic()
                native = (
                    missing()["native"]
                    if i == 9
                    else await bulletin.request(client, path, "native", i, i == n)
                )
                begin = time.monotonic()
                png = Path(home) / f"page-{i}.png"
                doc[i - 1].render(scale=3).to_pil().save(png, format="PNG")
                render = time.monotonic() - begin
                raster = await bulletin.request(client, png, "raster", i, i == n)
                row = {
                    "page": i,
                    "native": native,
                    "raster": raster,
                    "render": render,
                    "image": digest(png),
                    "total": None if i == 9 else time.monotonic() - started,
                }
                save(FOLDER / f"{i}.json", row)
                print(
                    i,
                    native["status"],
                    raster["status"],
                    round(elapsed(), 2),
                    file=sys.stderr,
                    flush=True,
                )
    require(receipt == pin(), "Drift")
    save(
        FOLDER / "seal",
        {
            "plan": digest(study.PLAN),
            "recovery": digest(RESTART),
            "files": {
                f"{i}.json": digest(FOLDER / f"{i}.json") for i in range(1, n + 1)
            },
            "count": None,
            "seconds": elapsed(),
        },
    )
    save(FOLDER / "decisions", study.seal_predictions("gdp"))


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        print(json.dumps(pin(), indent=2))
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    else:
        raise SystemExit("plan | run")
