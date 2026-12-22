"""Reconstruct catalogue flags with separate parsers and replay evidence mutations."""

import json
import re
import sys
from copy import deepcopy
from pathlib import Path

from check import digest, require
from registry_reference import grade
from registry_score import score
from registry_trial import HERE, PLAN, SOURCES, WORK, inventory, read, seal


def parse():
    # Match the PCI hierarchy as blocks, independently of the line-by-line state machine.
    text = SOURCES["pci-ids"].read_text().partition("\nC ")[0]
    vendors = re.split(r"^([0-9a-f]{4}) +", text, flags=re.MULTILINE)
    devices = {}
    for vendor, block in zip(vendors[1::2], vendors[2::2], strict=True):
        entries = re.split(r"^\t([0-9a-f]{4}) +", block, flags=re.MULTILINE)
        for key, description in zip(entries[1::2], entries[2::2], strict=True):
            devices[vendor + ":" + key] = int(
                bool(
                    re.search(
                        r"^\t\t[0-9a-f]{4} [0-9a-f]{4} +", description, re.MULTILINE
                    )
                )
            )
    # Flat ISO records have one code and one type field. Reject unknown or duplicate IDs.
    source = SOURCES["iso-codes"].read_text()
    codes = re.findall(r'"alpha_3"\s*:\s*"([a-z]{3})"', source)
    types = re.findall(r'"type"\s*:\s*"([A-Z])"', source)
    require(
        len(set(codes)) == len(codes) == 7923 and len(devices) == 21930,
        "Source populations",
    )
    return {
        "pci-ids": devices,
        "iso-codes": {k: int(t == "L") for k, t in zip(codes, types, strict=True)},
    }


def controls(row, group, lang):
    changed = 0
    for target, value in (
        (["result", "mean"], 0.0),
        (["result", "verification", "verified"], False),
        (["evidence", 1, "depends_on"], []),
        (["execution", "critical_checks"], []),
        (["execution", "generative_calls"], 1),
        (["execution", "models_loaded"], 1),
        (["plan", "language"], "pt" if lang == "en" else "en"),
        (["answer"], "No estimate"),
        (["result", "interval_95", 1], 0.5),
    ):
        out = deepcopy(row["answer"])
        node = out
        for key in target[:-1]:
            node = node[key]
        node[target[-1]] = value
        try:
            status = grade(row["preview"], out, group, lang)
        except ValueError:
            status = "rejected"
        require(status != "correct", "Undetected alteration")
        changed += 1
    return changed


def audit(folder):
    report = HERE / "results/registry-rate.json"
    repeated = score(folder)
    require(repeated == read(report), "Replay changed")
    results = {}
    refs = parse()
    for source, groups in inventory().items():
        reference = refs[source]
        all_rows = [item for group in groups for item in group]
        require(
            len(all_rows) == len(reference) and dict(all_rows) == reference,
            "Duplicated or missing source record",
        )
        lines = (folder / (source + ".jsonl")).read_text().splitlines()
        vectors = set()
        pairs = set()
        rejected = 0
        for i, group in enumerate(groups):
            values = [reference[k] for k, _ in group]
            vectors.add(seal(values))
            pairs.add((len(values), sum(values)))
            a, b = (json.loads(line) for line in lines[2 * i : 2 * i + 2])
            require(a["answer"]["result"] == b["answer"]["result"], "Language parity")
            if i in (0, len(groups) - 1):
                for row in (a, b):
                    rejected += controls(row, group, row["lang"])
        require(
            len(vectors) == read(PLAN)["distinct_vectors"][source], "Distinct requests"
        )
        results[source] = {
            "flags": len(reference),
            "positive": sum(reference.values()),
            "groups": len(groups),
            "distinct_vectors": len(vectors),
            "distinct_parameter_pairs": len(pairs),
            "rejected": rejected,
        }
    return {
        "adapter": digest(Path(__file__)),
        "report": digest(report),
        "results": results,
        "scope": "Post-run audit of input membership, paired responses and rejection of nine mutations on first and last group per language and source. No additional qualification records.",
    }


if __name__ == "__main__":
    require(re.fullmatch(r"run-[0-9]+", sys.argv[1]), "Run name")
    print(json.dumps(audit(WORK / sys.argv[1]), indent=2))
