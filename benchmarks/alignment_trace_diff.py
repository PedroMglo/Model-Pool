"""Post-hoc reconciliation. Run both pinned numeric screens on identical proposals."""

import json
import subprocess
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from check import HERE, digest, require
from delivery import read


def screen():
    # A fresh isolated interpreter imports only the checked package for this arm.
    wheel = Path(sys.argv[2])
    version = wheel.parent.name.removeprefix("rebuilt-")
    require(version in ("units", "evidencecheck"), "Version")
    require(
        digest(wheel) == read(HERE / f"results/rebuilt-{version}.json")["tested"],
        "Wheel",
    )
    sys.path.insert(0, str(wheel))
    from model_pool_mcp import quantities

    require(Path(quantities.__file__).is_relative_to(wheel), "Import")
    rows = []
    for pairs in json.load(sys.stdin):
        hits = [
            {"source": {"text": a, "line": i + 1}, "target": {"text": b, "line": j + 1}}
            for i, j, a, b in pairs
        ]
        kept, detail = quantities.screen(hits, lambda: None)
        seen = [
            sorted(quantities._values(a).keys() & quantities._values(b).keys())
            for _, _, a, b in pairs
        ]
        rows.append(
            {
                "audit": detail,
                "dimensions": seen,
                "links": [
                    [h["source"]["line"] - 1, h["target"]["line"] - 1] for h in kept
                ],
            }
        )
    print(json.dumps(rows, allow_nan=False))


def compare(a, b):
    keys = a.keys() | b.keys()
    return sorted(k for k in keys if a.get(k) != b.get(k))


def totals():
    import alignment_trace as t
    import alignment_trace_score as scorer

    report = HERE / "results/alignment-trace.json"
    d = read(report)
    require(scorer.report() == d, "Trace drift")
    calls = Counter()
    diffs = Counter()
    scope = Counter()
    comparisons = []
    expected = {"units": [], "evidencecheck": []}
    for j, item in enumerate(t.groups()):
        new = read(t.ROOT / f"block-{j}.json")["cases"]
        old = read(t.prior.WORK / str(j))["cases"]
        for view, cols, arms in t.order(item, j):
            for arm in arms:
                key = item["name"]
                a = old[view][arm]
                b = new[view]["rows"][arm]["main"]["row"]
                calls["calls"] += 1
                delta = compare(scorer.comparable(a), scorer.comparable(b))
                if delta:
                    calls["different"] += 1
                    scope[key] += 1
                    for field in delta:
                        if field == "audit" and "audit" in a and "audit" in b:
                            diffs.update(
                                "audit." + k for k in compare(a["audit"], b["audit"])
                            )
                        else:
                            diffs[field] += 1
                if key == "accounting" or not arm.endswith(".guard"):
                    continue
                single = arm.split(".")[0]
                pairs = old[view][single]["links"]
                require(
                    pairs == new[view]["rows"][single]["main"]["row"]["links"],
                    "Different input proposals",
                )
                comparisons.append([[i, k, cols[0][i], cols[1][k]] for i, k in pairs])
                expected["units"].append(a)
                expected["evidencecheck"].append(b)
    require(
        calls["different"] == d["total"]["changed"] and len(comparisons) == 30,
        "Population",
    )
    counts = {}
    for version, refs in expected.items():
        wheel = (
            t.ROOT.parent
            / f"rebuilt-{version}"
            / "model_pool_mcp-0.5.1-py3-none-any.whl"
        )
        child = subprocess.run(
            [sys.executable, "-I", __file__, "screen", str(wheel)],
            input=json.dumps(comparisons),
            text=True,
            capture_output=True,
            check=True,
            timeout=60,
        )
        rows = json.loads(child.stdout)
        values = Counter()
        for row, ref in zip(rows, refs, strict=True):
            require(row["links"] == ref["links"], "Replayed links")
            for obj in [row, ref]:
                obj["audit"]["conflicts"].sort(
                    key=lambda c: (c["source_line"], c["target_line"])
                )
            require(
                row["audit"] == ref["audit"]
                and sum(bool(x) for x in row["dimensions"]) == row["audit"]["compared"],
                "Replayed counts",
            )
            values.update(k for dims in row["dimensions"] for k in dims)
        counts[version] = {
            "wheel": digest(wheel),
            "compared": sum(r["audit"]["compared"] for r in rows),
            "proposals": sum(len(r["dimensions"]) for r in rows),
            "dimensions": dict(values),
        }
    return {
        "adapter": digest(Path(__file__)),
        "reference": digest(report),
        "calls": dict(calls),
        "differences": dict(diffs),
        "by_origin": dict(scope),
        "reconstructed": counts,
        "scope": "Post-hoc. All calls compared. Reconstruct both numeric checks for 30 guarded line alignments from fixed unguarded proposals. Counts can repeat a pair across views or methods. No change to the original outcome.",
    }


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "screen":
        screen()
    elif len(sys.argv) == 1:
        print(json.dumps(totals(), indent=2, sort_keys=True, allow_nan=False))
    else:
        raise SystemExit("Unexpected arguments")
