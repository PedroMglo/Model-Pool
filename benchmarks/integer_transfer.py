"""Audit the fixed integer veto on earlier EAC matches without rerunning inference."""

import sys
from pathlib import Path
from unittest.mock import patch

import eac_alignment as eac
import line_pair
from av_refs import read
from bitext_score import summary
from check import HERE, LOCK, digest, require, verify
from disconnected_trial import network
from horizon_trial import save

from examples.integer_review import review
from model_pool_mcp.qualification import seal

PLAN = HERE / "integer-transfer-plan.json"
SOURCE = HERE / "results/eac.json"
OUTPUT = HERE / "results/integer-transfer.json"


def pin():
    verify()
    meta = read(SOURCE)
    spec = meta["receipt"]
    helper = "../examples/integer_review.py"
    require(
        spec["lock"] == LOCK
        and spec == read(eac.WORK / "receipt.json")
        and spec["adapter"] == digest(Path(eac.__file__))
        and all(digest(HERE / k) == h for k, h in spec["helpers"].items())
        and digest(eac.ARCHIVE) == spec["sha256"]
        and digest(eac.WORK / "sealed.json") == meta["sealed"]
        and digest(HERE / helper) == read(line_pair.PLAN)["files"][helper],
        "Inputs",
    )
    return {
        "protocol": LOCK,
        "network": network(),
        "baseline": digest(SOURCE),
        "first_plan": digest(line_pair.PLAN),
        "helper": digest(HERE / helper),
        "adapter": digest(Path(__file__)),
        "design": "Unmodified earlier EAC proposals, original EN to PT sources, no change to the single integer filter. Reconstruct the entire evaluation on both forms and reference, with and without the veto. Report explicit comparisons, wrong avoided and valid lost on all arms. Stop if any correct match is removed or no errors are prevented. No promotion or independent inference claim.",
    }


def evaluate():
    require(pin() == read(PLAN), "Plan")
    meta = read(SOURCE)
    hashes = read(eac.WORK / "sealed.json")
    original = eac.prior.read

    def load(name):
        return (
            line_pair.read(line_pair.FLORES)["columns"]
            if name == "flores"
            else original(name)
        )

    with patch.object(eac.prior, "read", load):
        line_pair.population("flores")
        audit, items = eac.inventory()
    require(audit == meta["receipt"]["inventory"], "Population")
    groups = {}
    used = set()
    for d, rows in items.items():
        groups[d] = {}
        for arm in eac.ARMS:
            records = []
            filtered = []
            checked = 0
            for tag, a, b in eac.groups(d, rows):
                require(seal([a, b]) == meta["receipt"]["partitions"][tag], "Grouping")
                name = f"{arm}-{tag}.json"
                path = eac.WORK / name
                require(digest(path) == hashes[name], "Predictions")
                used.add(name)
                job = read(path)
                check = review(
                    [rows[i][0] for i in a], [rows[i][1] for i in b], job["links"]
                )
                checked += check["checked"]
                records.append((a, b, job))
                filtered.append((a, b, {**job, "links": check["kept"]}))
            before, hit, errors = summary(records, arm != "lexical")
            after, kept, wrong = summary(filtered, arm != "lexical")
            expected = meta["trials"][d]["methods"][arm]
            require(
                all(expected[k] == v for k, v in before.items())
                and kept <= hit
                and wrong <= errors,
                "Reconstruction",
            )
            fields = (
                "accepted",
                "correct",
                "false_links",
                "false_on_missing",
                "precision",
                "coverage",
                "f1",
            )
            groups[d][arm] = {
                "checked": checked,
                "avoided": len(errors - wrong),
                "lost": len(hit - kept),
                "before": {k: before[k] for k in fields},
                "after": {k: after[k] for k in fields},
            }
    require(used == set(hashes), "Incomplete replay")
    save(OUTPUT, {"plan": digest(PLAN), "groups": groups, "promotion": False})
    for d, g in groups.items():
        for arm, r in g.items():
            print(
                d,
                arm,
                r["checked"],
                r["avoided"],
                r["lost"],
                r["before"]["false_links"],
                r["after"]["false_links"],
            )


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, pin())
    else:
        require(sys.argv[1:] == ["score"], "Action")
        evaluate()
