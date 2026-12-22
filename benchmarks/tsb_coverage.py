"""Reconcile series counts against the two published archive indices offline."""

import json
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, digest, require

# Widths are catalogue metadata only. Never infer that the individual files
# have been inspected or that crossing the width gate confers usage rights.
OVER_WIDTH = {"OPPORTUNITY": 248, "SMD": 38, "MSL": 55, "SWaT": 59}
PENDING = {
    "YAHOO": "provider_terms",
    "SWaT": "registration",
    "SMAP": "telemetry_terms",
    "MSL": "telemetry_terms",
    "TAO": "origin_and_terms",
    "CreditCard": "origin_and_terms",
}
MANIFESTS = {
    "mgab": "",
    "transfer": "-transfer",
    "channels": "-channel",
    **{key: "-" + key for key in ("motion", "ltdb", "mitdb", "svdb")},
}


def coverage():
    path = HERE / "tsb-files.json"
    index = json.loads(path.read_text())
    require(index["lock"] == LOCK, "TSB protocol")
    rows = {
        kind + "." + name: {
            "total": n,
            "acquired": 0,
            "scored": 0,
            "interrupted": 0,
        }
        for kind in ("U", "M")
        for name, n in index[kind]["sources"].items()
    }
    observed = set()
    hashes = {}
    for trial, suffix in MANIFESTS.items():
        inventory = HERE / f"tsb{suffix}-files.json"
        hashes[inventory.name] = digest(inventory)
        doc = json.loads(inventory.read_text())
        if suffix:
            require(
                doc["base"] == digest(path) and doc["protocol"] == LOCK, "TSB source"
            )
        files = doc["files"] if suffix else index["acquired"]["MGAB"]["files"]
        result = HERE / "results" / f"q03-{trial}.json"
        scored = set()
        failed = None
        if result.exists():
            hashes[result.name] = digest(result)
            data = json.loads(result.read_text())
            scored = set(data["series"])
            failed = data.get("recovery", {}).get("failure")
            require(
                failed not in scored
                and scored | ({failed} if failed else set()) == files.keys(),
                "Series mismatch",
            )
        for filename, entry in files.items():
            kind = entry.get("kind", "U")
            source = Path(filename).name.split("_")[1]
            key = (kind, Path(filename).name)
            require(
                key not in observed and entry.get("source", source) == source,
                "Repeated or misattributed series",
            )
            observed.add(key)
            require(1 <= entry.get("channels", 1) <= 32, "Width")
            group = rows[kind + "." + source]
            group["acquired"] += 1
            group["scored"] += int(filename in scored)
            group["interrupted"] += int(filename == failed)
    totals = Counter()
    for key, group in rows.items():
        kind, source = key.split(".")
        require(group["acquired"] in (0, group["total"]), "Incomplete source stratum")
        totals.update(group)
        if not group["acquired"]:
            if kind == "M" and source in OVER_WIDTH:
                group["reason"] = "catalogue_width"
                group["catalogue_channels"] = OVER_WIDTH[source]
                totals["catalogue_width"] += group["total"]
            else:
                group["reason"] = PENDING.get(source, "terms_unconfirmed")
                totals["terms_pending"] += group["total"]
    totals["awaiting_score"] = (
        totals["acquired"] - totals["scored"] - totals["interrupted"]
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "reference": "https://thedatumorg.github.io/TSB-AD/",
        "hashes": hashes,
        "totals": dict(totals),
        "strata": rows,
        "scope": "Series not independent sources. Catalogue-only width exclusions require confirmation if original files become available. NAB is replication. Rights are not inferred from public availability.",
    }


if __name__ == "__main__":
    print(json.dumps(coverage(), indent=2, sort_keys=True))
