"""CLI refusal and privacy checks on temporary copies of the assignment aggregates."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import stress_choice as study
from check import LOCK, digest, require
from context_migration import check_install
from disconnected_trial import network

from model_pool_mcp.qualification import read_record, seal


def invoke(change, primary, diagnostics, limits):
    rows = [
        read_record(study.path(k)).model_dump(mode="json")
        for k in primary + diagnostics
    ]
    item = rows[len(primary)]
    if change == "missing":
        rows.pop()
    elif change == "duplicate":
        rows.append(rows[-1])
    elif change == "wrong_split":
        item["scope"]["split"] = "replay"
    elif change == "engine":
        for row in rows[len(primary) :]:
            row["engine"] = seal("other")
    elif change == "shared_evidence":
        item["evidence"] = rows[0]["evidence"]
    elif change == "shared_partition":
        for row in rows[len(primary) :]:
            if row["scope"]["origin"] == item["scope"]["origin"]:
                row["scope"]["partition"] = rows[0]["scope"]["partition"]
    elif change == "leak":
        item["decisions"]["leaks"] = 1
    elif change == "untraced":
        item["decisions"]["traced"] -= 1
    elif change == "missing_cost":
        item["resources"] = None
    elif change == "no_audit":
        item["decisions"] = None
    with tempfile.TemporaryDirectory() as home:
        paths = []
        for i, row in enumerate(rows):
            path = Path(home) / (seal(row) + ".json")
            if change == "altered" and not i:
                row["score"] = 0.0
            path.write_text(json.dumps(row))
            paths.append(path)
        proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "model_pool_mcp.cli",
                "qualification",
                "--stress",
                json.dumps(limits),
                *reversed(paths),
            ],
            check=False,
            capture_output=True,
            timeout=60,
            env={**os.environ, "MODEL_POOL_HOME": home},
        )
        require(os.fsencode(home) not in proc.stdout + proc.stderr, "Disclosure")
    if proc.returncode:
        require(
            proc.returncode == 1
            and not proc.stdout
            and json.loads(proc.stderr)
            == {"error": "invalid_request", "message": "Invalid request"},
            "Unsafe failure",
        )
        return {"error": "invalid_request"}
    doc = json.loads(proc.stdout)["selection"]
    require(not proc.stderr and doc["promotion"] is False, "Unexpected output")
    return {
        "choice": doc["choice"],
        "reason": doc["reason"],
        "issues": doc["options"]["assignment"]["rejected"],
        "receipt": seal(doc),
    }


def run(wheel):
    pin = study.fitcost.read(study.PLAN)
    check_install(wheel, pin["wheel"])
    groups = pin["records"]["assignment"]
    primary, diagnostics = zip(
        *(
            methods[name]
            for methods in groups.values()
            for name in ("assignment", "cascade")
        ),
        strict=True,
    )
    limits = {**pin["profiles"]["base"], "score_limit": pin["scores"]["link_f1"]}
    invalid = [
        "missing",
        "duplicate",
        "altered",
        "wrong_split",
        "engine",
        "shared_evidence",
        "shared_partition",
    ]
    veto = {
        "leak": "leaks",
        "untraced": "trace",
        "missing_cost": "missing_cost",
        "no_audit": "missing_audit",
    }
    results = {
        name: invoke(name, primary, diagnostics, limits)
        for name in ["original", *invalid, *veto]
    }
    require(
        results["original"]["choice"] == "assignment"
        and not results["original"]["issues"],
        "Expected original",
    )
    for k in invalid:
        require(
            results[k] == {"error": "invalid_request"}, "Unpaired evidence accepted"
        )
    for k, issue in veto.items():
        row = results[k]
        require(
            row["reason"] == "stress_veto"
            and row["choice"] is None
            and "stress." + issue in row["issues"][next(iter(groups))],
            "Missed veto",
        )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "study": digest(study.PLAN),
        "wheel": digest(wheel),
        "network": network(),
        "controls": results,
        "promotion": False,
    }


if __name__ == "__main__":
    print(json.dumps(run(Path(sys.argv[1])), indent=2, sort_keys=True))
