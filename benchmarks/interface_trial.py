"""Transfer the offline pack consumer to real interface definitions without system changes."""

import asyncio
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import catalog_trial as trial
from check import HERE, digest, require
from disconnected_trial import network

from model_pool_mcp.policy import fingerprint

PLAN = HERE / "interface-pack-plan.json"
WORK = trial.WORK.parent / "interfacepack"
ROOT = Path("/usr/share/wayland-protocols")
VERSION = "naturalview"
BUDGETS = (32, 64, 96, 128, 256, 384, 512, 768)
BASE_PIN = trial.pin


def inventory():
    files = []
    for f in sorted(ROOT.rglob("*.xml")):
        raw = f.read_bytes()
        require(
            b"<!DOCTYPE" not in raw and b"<!ENTITY" not in raw, "External declaration"
        )
        root = ET.fromstring(raw)
        value = sum(
            len(root.findall("./interface/" + tag)) for tag in ("request", "event")
        )
        require(root.tag == "protocol" and value > 0, "Invalid source")
        files.append([f.relative_to(ROOT).as_posix(), digest(f), len(raw), value])
    require(len(files) == 58, "Population")
    return files


def alternatives(records, limit):
    # At index v, each set bit w denotes a reachable total weight at exactly v messages.
    weights = [(f[2] + 1023) // 1024 for f in records]
    values = [f[3] for f in records]
    reach = [1] + [0] * sum(values)
    mask = (1 << (limit + 1)) - 1
    for w, v in zip(weights, values, strict=True):
        for j in range(len(reach) - 1, v - 1, -1):
            reach[j] |= (reach[j - v] << w) & mask
    remaining = limit
    greedy = 0
    for k in sorted(range(len(records)), key=lambda i: -values[i] / weights[i]):
        if weights[k] <= remaining:
            greedy += values[k]
            remaining -= weights[k]
    return max(i for i, row in enumerate(reach) if row), greedy


def pin():
    spec = BASE_PIN()
    require(
        spec["wheels"][VERSION]
        == "af2c60c4d45c02012bc9a27592b5fa49df712066688eff406d395fbaf92bfa67",
        "Wrong installation",
    )
    return {
        **spec,
        "helpers": {**spec["helpers"], "interface_trial.py": digest(Path(__file__))},
        "source": "Local wayland-protocols-devel-1.50-1.fc44, MIT, all 58 XML files under /usr/share/wayland-protocols.",
        "notice": digest(WORK / "COPYING"),
        "engine": fingerprint(),
        "network": network(),
        "rules": "One origin. Each file independently rounded up in KiB. Value is count of declared request and event elements in that file. No dependency or compatibility claim. Eight fixed capacities. Hide consecutive pairs (i,i+1) for i=0..7 in path order, with true lengths and derived sum and signed difference. Recover lengths, choose an optimum, admit it and reject same pack at one KiB below its actual cost. Compare against greedy density and exact bitset reachability. No file deployment.",
        "scope": "Evaluate all 8 scenarios via analyze and autonomous PT/EN with the unchanged catalog_pack client and server-enforced critical risk. Require all routes to agree, 96 independently verified decisions and all negative cases to refuse without work. Same policy per request. No model or generation. No tuning or promotion.",
    }


def main(action):
    with patch.multiple(
        trial,
        WORK=WORK,
        PLAN=PLAN,
        pin=pin,
        inventory=inventory,
        alternatives=alternatives,
        BUDGETS=BUDGETS,
        VERSIONS=(VERSION,),
    ):
        if action == "pin":
            data = pin()
            path = PLAN
        else:
            require(action == "run", "Action")
            data = asyncio.run(trial.run(VERSION))
            path = HERE / "results/interface-pack.json"
        with path.open("x") as f:
            print(json.dumps(data, sort_keys=True, indent=2, allow_nan=False), file=f)
        print(digest(path))


if __name__ == "__main__":
    main(sys.argv[1])
