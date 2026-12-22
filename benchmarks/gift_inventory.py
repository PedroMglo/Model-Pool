"""Q05. Map the official configuration list to immutable Arrow objects."""

import csv
import json
import re
from pathlib import Path

from check import HERE, LOCK, digest, require, verify

DATA = HERE.parent / "artifacts/benchmarks/v1/Q05"
REPO = "ba660bb5c2a51e4a823b1fce8ac4b413224f4c55"
REVISION = "30841734ac5cfddbd0c3bad6d09d2b6b32becbb0"
CONFIG = "f76c589a64440e7c9f4ea2a9083aaa409dc61a38a3e2eef37795d26a2f011f70"
READER = "5a3ddfd9701418a43a8a8a15090b6e654645888cdd36912e65fd4a48608da35c"
ALIASES = {
    "car_parts": "car_parts_with_missing",
    "saugeen": "saugeenday",
    "temperature_rain": "temperature_rain_with_missing",
    "kdd_cup_2018": "kdd_cup_2018_with_missing",
}
M4 = {"A": 6, "Q": 8, "M": 18, "W": 13, "D": 14, "H": 48}
OTHER = {"M": 12, "W": 8, "D": 30, "H": 48, "T": 48, "S": 60}
MULTIPLIER = {"short": 1, "medium": 10, "long": 15}


def inventory():
    verify()
    meta = json.loads((DATA / "metadata.json").read_text())
    require(
        meta["sha"] == REVISION and meta["cardData"]["license"] == "apache-2.0",
        "dataset",
    )
    files = {
        f["rfilename"].split("/data-")[0].lower(): f
        for f in meta["siblings"]
        if f["rfilename"].endswith("/data-00000-of-00001.arrow")
    }
    config = DATA / "configurations.csv"
    code = DATA / "data.py.txt"
    require(
        digest(config) == CONFIG and digest(code) == READER, "Official files changed"
    )
    rows = {}
    with config.open() as stream:
        for record in csv.DictReader(stream):
            key = record["dataset"]
            name, freq, term = key.split("/")
            count = int(record["num_variates"])
            horizon = (M4 if name.startswith("m4_") else OTHER)[
                re.sub(r"^\d+", "", freq)
            ] * MULTIPLIER[term]
            reasons = []
            if count != 1:
                reasons.append("multivariate")
            if horizon > 30:
                reasons.append("horizon")
            require(key not in rows, "duplicate")
            row = {
                "domain": record["domain"],
                "variates": count,
                "horizon": horizon,
                "excluded": reasons,
            }
            rows[key] = row
            if reasons:
                continue
            folder = ALIASES.get(name, name)
            item = files.get(f"{folder}/{freq.lower()}", files.get(folder))
            require(item and item["lfs"]["size"] == item["size"], key)
            row.update(
                file=item["rfilename"],
                sha256=item["lfs"]["sha256"],
                size=item["size"],
                overlap="Q04"
                if name.startswith("m4_")
                else "Q01"
                if name == "electricity"
                else None,
            )
    require(len(rows) == 97, "configuration count")
    return {
        "protocol": LOCK,
        "repository": f"https://github.com/SalesforceAIResearch/gift-eval/tree/{REPO}",
        "dataset": f"https://huggingface.co/datasets/Salesforce/GiftEval/tree/{REVISION}",
        "license_card": "Apache-2.0",
        "configurations": CONFIG,
        "reader": READER,
        "adapter": digest(Path(__file__)),
        "windows": "M4: 1. Others: ceil(0.1 * minimum length / horizon) clipped to 1..20. Gap equals horizon.",
        "entries": rows,
    }


if __name__ == "__main__":
    print(json.dumps(inventory(), indent=2))
