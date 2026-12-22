"""Resume the interrupted univariate pass without replaying any in-flight series."""

import asyncio
import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from check import call, digest, require, server
from tsb_transfer import DATA, TRANSFER, pin, ranges, score, solve

FIRST = DATA / "transfer-gim1cftg"
WORK = DATA / "transfer-continuation"


def ordered(files):
    return sorted(files.items(), key=lambda x: (x[1]["source"] != "TODS", x[0]))


def recovery(files, receipt):
    manifest = FIRST / "receipt.json"
    require(
        json.loads(manifest.read_text()) == receipt
        and not (FIRST / "sealed.json").exists(),
        "Original",
    )
    items = ordered(files)
    require(len(items) == 85, "Population")
    prefix = items[:73]
    scheduled = {entry["local"] + ".json" for _, entry in prefix}
    require({p.name for p in FIRST.glob("*.part.json")} == scheduled, "Prefix")
    lost, entry = items[73]
    log = DATA / "transfer.log"
    calls = log.read_text().count("CallToolRequest")
    known = 1 + sum(4 * ((e["rows"] + 1023) // 1024) + 4 for _, e in prefix)
    require(
        known == 7801 and calls == 7827 and entry["local"] == "U-830.part",
        "In-flight series",
    )
    return {
        "original": digest(manifest),
        "adapter": digest(Path(__file__)),
        "saved": {k: digest(FIRST / (e["local"] + ".json")) for k, e in prefix},
        "log": digest(log),
        "calls": calls,
        "accounted": known,
        "failure": lost,
        "observations": entry["rows"],
        "reason": "SIGTERM before saving the in-flight series. No retries. Report coverage over all 85 series and scores on the 84 completed series.",
    }


async def run():
    with (
        tempfile.TemporaryDirectory() as td,
        patch.dict(os.environ, MODEL_POOL_HOME=td),
    ):
        receipt = pin()
        files = json.loads(TRANSFER.read_text())["files"]
        members = {m.filename: m for m, _ in ranges()}
        resume = recovery(files, receipt)
        WORK.mkdir()
        (WORK / "receipt.json").write_text(json.dumps(receipt, sort_keys=True))
        (WORK / "recovery.json").write_text(json.dumps(resume, sort_keys=True))
        hashes = dict(resume["saved"])
        for k, sha in hashes.items():
            name = files[k]["local"] + ".json"
            (WORK / name).symlink_to(FIRST / name)
            require(digest(WORK / name) == sha, "Saved file drift")
        async with server() as (session, _):
            require(
                "detect_anomalies"
                in (await call(session, "capabilities", {}))["contracts"],
                "Discovery",
            )
            for key, entry in ordered(files)[74:]:
                row = await solve(session, members[key], entry, receipt["case_seconds"])
                path = WORK / (entry["local"] + ".json")
                with path.open("x") as stream:
                    json.dump(row, stream, allow_nan=False)
                hashes[key] = digest(path)
        require(receipt == pin() and resume == recovery(files, receipt), "Drift")
        measured = {k: v for k, v in files.items() if k != resume["failure"]}
        require(measured.keys() == hashes.keys(), "Coverage")
        with (WORK / "sealed.json").open("x") as stream:
            json.dump(hashes, stream, sort_keys=True)
        results = score(WORK, measured, members, receipt)
        results["recovery"] = {k: v for k, v in resume.items() if k != "saved"}
        results["recovery"]["manifest"] = digest(WORK / "recovery.json")
        results["recovery"]["preserved"] = len(resume["saved"])
        return results


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run()), allow_nan=False, indent=2))
