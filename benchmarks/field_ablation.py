"""Audit whether the question was useful after observing the two transfer strata."""

import json
from collections import Counter
from pathlib import Path

import alternate_questions as alt
import history_long as long_rows
import history_score as s
import history_trial as short
from check import HERE, digest, require

t, b = s.t, s.b


def inputs(name):
    report = HERE / f"results/{name}.json"
    prior = b.read(report)
    if name in ("alternate", "field-rescue"):
        if name == "alternate":
            groups, _ = alt.inventory()
            root = alt.ROOT
            sealed = alt.receipt()
            require(prior["seal"] == digest(root / "seal"), "Alternate")
        else:
            groups, _ = t.f.inventory()
            root = t.ROOT
            sealed = t.receipt()
            require(
                prior["reference"] == digest(s.replay.REFERENCE)
                and b.read(s.replay.REFERENCE)["seal"] == digest(root / "seal"),
                "Whole",
            )
        require(b.read(root / "seal") == sealed, "Seal")
    else:
        mod = long_rows if name == "history-long" else short
        groups, _, _ = mod.inventory(b.read(mod.DESIGN), b.read(short.LOCAL)["data"])
        root = mod.WORK
        receipt = prior["receipt"]
        require(
            receipt == b.read(root / "seal")
            and receipt["plan"] == digest(mod.PLAN)
            and receipt["blocks"] == [digest(root / str(i)) for i in range(len(groups))]
            and b.seal(groups) == b.read(mod.PLAN)["partition"],
            "Subject seal",
        )
        groups = [g["cases"] for g in groups]
    return root, groups, prior, digest(report)


def unopposed(a, z):
    pairs = a | z
    left = Counter(i for i, _ in pairs)
    right = Counter(j for _, j in pairs)
    return {(i, j) for i, j in pairs if left[i] == right[j] == 1}


def measure(keys, rows, baseline):
    a, z, q = [
        rows[t.name(k, arm, 0)]
        for k, arm in (("fields", s.BASE), ("fields", s.PEER), ("question", s.BASE))
    ]
    first, second, questions = [set(map(tuple, row["links"])) for row in (a, z, q)]
    joined = unopposed(first, second)
    team = questions & (first | second)
    methods = {}
    for name, pairs, charged in (
        ("e5", first, [a]),
        ("minilm", second, [z]),
        ("both", first & second, [a, z]),
        ("union", joined, [a, z]),
        ("rescue", team, [q, a, z] if questions - first else [q, a]),
    ):
        values, good, bad = s.replay.classify(*keys, pairs)
        values.update(
            {k: sum(r[k] for r in charged) for k in ("steps", "seconds", "loads")}
        )
        require(values["steps"] <= 64, "Budget")
        methods[name] = values, good, bad
    require(methods["rescue"][0] == baseline, "Rescue mismatch")
    return {
        "methods": {k: x[0] for k, x in methods.items()},
        "deltas": {
            k: s.replay.original.difference(methods, k, "rescue")
            for k in methods
            if k != "rescue"
        },
        "conflicting_edges": len((first | second) - joined),
    }


def score():
    require(
        unopposed({(0, 0), (1, 1), (3, 3)}, {(0, 2), (2, 1), (3, 3), (4, 4)})
        == {(3, 3), (4, 4)},
        "Conflict",
    )
    results = {}
    for name in ("field-rescue", "alternate", "history", "history-long"):
        root, groups, prior, source = inputs(name)
        views = {}
        for view in t.VIEWS:
            rows = [
                measure(
                    group[view],
                    b.read(root / str(i))["cases"][view],
                    prior["blocks"][view][i]["methods"][s.PRIMARY],
                )
                for i, group in enumerate(groups)
            ]
            summary = s.replay.summarize(rows)
            # Subjects, not question blocks, would be necessary for subject inference.
            for delta in summary["changes"].values():
                delta.pop("interval")
            views[view] = {
                **summary,
                "conflicting_edges": sum(r["conflicting_edges"] for r in rows),
            }
        results[name] = {"source": source, "views": views}
    return {
        "adapter": digest(Path(__file__)),
        "results": results,
        "scope": "Post hoc evaluator composition. Same competitors and saved MCP responses. Union keeps all field links except those sharing an endpoint with another link. No tuning or promotion. Timings are sums of input calls. Compare views separately.",
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2, allow_nan=False))
