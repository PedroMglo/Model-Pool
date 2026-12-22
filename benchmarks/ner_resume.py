"""Preserve the eight completed cases. Reconcile a shorter client timeout."""

import asyncio
import json
import sys
from collections import Counter
from pathlib import Path
from unittest.mock import patch

import isolation_probe
import ner_pair as t
from av_refs import read
from check import HERE, digest, require
from horizon_trial import save

from model_pool_mcp.qualification import seal

RECOVERY = HERE / "ner-resume-plan.json"


class Client(isolation_probe.Client):
    async def receive(self):
        async with asyncio.timeout(t.LIMIT):
            while True:
                data = await self.process.stdout.readline()
                require(
                    data and all(s.encode() not in data for s in self.private),
                    "Missing response or disclosed private marker",
                )
                row = json.loads(data)
                if "id" in row:
                    require(row["id"] == self.seq, "Late or mismatched response")
                    return row


def recovery():
    require(
        digest(t.PLAN)
        == "c1290925549edb9deab314e90833eb6feb2f612a4564d24cd770e561eca39de6"
        and digest(t.WORK / "ner.log")
        == "a56fb89d8cbb57ae8ebdedfec532c8bee450caa683675f5fc576548fe7787fc6"
        and digest(t.WORK / "ner.out")
        == "5748f8ea3251f627c077c7e1bbbcb7d968432ad7158b607682ef23050c2a724d"
        and digest(t.WORK / "ner.events")
        == "8f4179969443261441a419d9d8c863e2e3fb6305ed307f78e54feeb7f7ba2927",
        "First run",
    )
    names = (t.WORK / "ner.out").read_text().splitlines()
    require(
        len(names) == 8 and all(Path(name).name == name for name in names),
        "Completed files",
    )
    return {
        "script": digest(Path(__file__)),
        "plan": digest(t.PLAN),
        "prefix": names,
        "files": {name: digest(t.WORK / name) for name in names},
        "first_events": Counter((t.WORK / "ner.events").read_text().splitlines()),
        "timeout": "The first science batch had no saved response when the client stopped waiting after 60s. Keep eight locked predictions. Start with that missing batch using a fresh client aligned with the original 240s case timeout and original 180s MCP policy. Record the extra attempt separately.",
    }


async def run():
    record = recovery()
    spec = t.pin()
    _, inputs = t.population()
    jobs = list(t.jobs(spec, inputs))
    require(
        record == read(RECOVERY)
        and spec == read(t.PLAN)
        and [t.label(k) for k, _, _ in jobs[:8]] == record["prefix"]
        and len(jobs) == 18,
        "Population",
    )
    files = dict(record["files"])
    events = t.WORK / "ner.resume.events"
    require(
        not events.exists()
        and all(not (t.WORK / t.label(k)).exists() for k, _, _ in jobs[8:]),
        "No overwrite",
    )
    with t.observe(events), patch.object(isolation_probe, "Client", Client):
        async with t.connect({}, [str(HERE.parent), "private_ner_marker"]) as client:
            for key, prompt, args in jobs[8:]:
                async with asyncio.timeout(t.LIMIT):
                    row = await t.query(client, prompt, None, args, t.POLICY, t.LIMIT)
                path = t.WORK / t.label(key)
                save(path, {"key": key, "input": seal([args, prompt]), **row})
                files[path.name] = digest(path)
                print(path.name, flush=True)
    require(spec == t.pin() and recovery() == record, "Drift")
    counts = Counter((t.WORK / "ner.events").read_text().splitlines()) + Counter(
        events.read_text().splitlines()
    )
    save(
        t.WORK / "ner.commit.json",
        {
            "plan": digest(t.PLAN),
            "recovery": digest(RECOVERY),
            "events": counts,
            "files": files,
        },
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(RECOVERY, recovery())
    else:
        require(sys.argv[1:] == ["run"], "Action")
        asyncio.run(run())
