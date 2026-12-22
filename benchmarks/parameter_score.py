"""Join the protected answer key after verifying all predictions and controls."""

from collections import Counter

import parameter_trial as t
from check import digest, require
from horizon_trial import save
from link_score import evaluate
from orphan_score import difference, sign_test, totals
from orphan_trial import read
from parameter_inventory import ROOT, TRACKS, inventory

from examples.parameter_review import support


def score_one(data, task, targets, track):
    rows = {k: evaluate(targets, 48, v) for k, v in data["links"].items()}
    require(set(rows) == set(t.ARMS), "Arms")
    possible, unique = support(task["names"], task["codes"][track])
    first, second = rows["embed_code"][0], rows["embed"][0]
    agree = {i: j for i, j in first.items() if second.get(i) == j}
    veto = {i for i, j in first.items() if j not in possible[i]}
    direct = {i for i, j in first.items() if unique.get(i) == j}
    pending = set(first) - veto - direct
    keep = direct | (pending & set(agree))
    require(
        rows["signature"][0] == unique
        and rows["consensus"][0] == agree
        and rows["checked"][0] == {i: first[i] for i in keep}
        and data["audit"]
        == {
            "veto": sorted(veto),
            "structural": sorted(direct),
            "escalated": sorted(pending),
            "confirmed": sorted(keep - direct),
            "review": sorted(set(range(48)) - keep),
        }
        and bool(pending) == ("embed" in data["runs"]["checked"]["encoders"]),
        "Branch",
    )
    breakdown = {}
    for name, ids in (
        ("structural", direct),
        ("veto", veto),
        ("escalated", pending),
        ("confirmed", keep - direct),
    ):
        breakdown[name] = {
            "n": len(ids),
            "correct": len(ids & rows["embed_code"][1]),
            "wrong": len(ids & rows["embed_code"][2]),
        }
    ablations = {}
    for arm, indices in (
        ("without_e5", set(first) - veto),
        ("without_bypass", set(agree) - veto),
        ("strict", direct),
    ):
        ablations[arm] = evaluate(targets, 48, [(i, first[i]) for i in indices])[3]
    return {
        "runs": data["runs"],
        "elapsed": data["elapsed"],
        "first": data["first"],
        "quality": {k: r[3] for k, r in rows.items()},
        "against": {
            k: difference(rows["checked"], v) for k, v in rows.items() if k != "checked"
        },
        "branches": breakdown,
        "ablations": ablations,
    }


def aggregate(groups):
    rows = list(groups.values())
    sums = {k: totals([g["quality"][k] for g in rows]) for k in t.ARMS}
    for k, s in sums.items():
        s["wall"] = sum(r["runs"][k]["wall"] for r in rows)
        s["calls"] = sum(
            v["calls"] for r in rows for v in r["runs"][k]["encoders"].values()
        )
    comparisons = {}
    for k in t.ARMS[:-1]:
        count = Counter()
        for g in rows:
            count.update(g["against"][k])
        comparisons[k] = {
            **count,
            **sign_test(
                [
                    g["quality"]["checked"]["utility"] - g["quality"][k]["utility"]
                    for g in rows
                ]
            ),
        }
    return {
        "groups": groups,
        "quality": sums,
        "comparisons": comparisons,
        "ablations": {
            k: totals([g["ablations"][k] for g in rows]) for k in rows[0]["ablations"]
        },
    }


def main():
    lock = read(ROOT / "commit.json")
    spec = read(t.PLAN)
    require(
        spec == t.pin()
        and lock["plan"] == digest(t.PLAN)
        and set(lock["files"])
        == {p + "-" + k for p in spec["packages"] for k in TRACKS}
        and all(digest(ROOT / (n + ".json")) == h for n, h in lock["files"].items()),
        "Seal",
    )
    manifest, tasks, key = inventory()
    require(
        manifest == spec["dataset"]
        and tasks == read(ROOT / "tasks.json")
        and key == read(ROOT / "key.json"),
        "Input regeneration",
    )
    tracks = {}
    for track in TRACKS:
        groups = {
            pkg: score_one(
                read(ROOT / (pkg + "-" + track + ".json")),
                tasks[pkg],
                key[pkg][track],
                track,
            )
            for pkg in spec["packages"]
        }
        tracks[track] = aggregate(groups)
    save(t.REPORT, {"lock": lock, "tracks": tracks, "promotion": False})
    print(digest(t.REPORT))


if __name__ == "__main__":
    main()
