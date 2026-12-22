"""Independently count errors on missing options and compare paired timing residuals."""

import json
import statistics
from collections import Counter

from check import HERE, digest, require

data = json.loads((HERE / "results/shortlist-observations.json").read_bytes())["cases"]
report = json.loads((HERE / "results/shortlist.json").read_bytes())
medians = {
    (k, lang): statistics.median(
        r["run"]["arms"][k]["elapsed_ms"]
        for r in data
        if r["app"] == "make" and r["lang"] == lang
    )
    for lang in ["pt", "en"]
    for k in ["duo", "cross", "e5", "mini"]
}
out = {}
for app in ("gparted", "gnome-shell", "all"):
    errors = []
    timing = []
    counts = Counter()
    for r in data:
        if r["app"] == "make" or (app != "all" and r["app"] != app):
            continue
        a = r["run"]["arms"]
        good = [
            i
            for i in range(8)
            if all(v[i] == 1 for v in a["duo"]["ranks"].values())
            and i == a["cross"]["top"]
        ]
        state = "missing" if r["gold"] is None else "present"
        verdict = ("correct" if good == [r["gold"]] else "wrong") if good else "defer"
        counts[state + "_" + verdict] += 1
        counts[r["lang"] + "_" + verdict] += 1
        for k, v in a.items():
            local = abs(v["elapsed_ms"] - medians[k, r["lang"]])
            timing.append(local)
            if not v["missing"]:
                errors.append((abs(v["elapsed_ms"] - v["timing"]), local))
    p = report["evaluation" if app == "all" else "applications"]
    if app != "all":
        p = p[app]
    m = p["methods"]["triple"]
    require(
        m["wrong_on_missing"] == counts["missing_wrong"]
        and m["correct"] == counts["present_correct"]
        and m["withheld_available"] == counts["present_defer"]
        and not counts["present_wrong"],
        "Unanimity recount",
    )
    d = {
        "cases": dict(counts),
        "timed": len(timing),
        "paired": len(errors),
        "mean_absolute_error": {
            "local_all": statistics.mean(timing),
            "local_paired": statistics.mean(y for x, y in errors),
            "pilot_paired": statistics.mean(x for x, y in errors),
        },
        "lower_absolute_error": sum(y < x for x, y in errors),
    }
    out[app] = d
out["report"] = digest(HERE / "results/shortlist.json")
out["observations"] = digest(HERE / "results/shortlist-observations.json")
print(json.dumps(out, indent=2, sort_keys=True, allow_nan=False))
