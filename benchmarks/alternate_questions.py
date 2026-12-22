"""Reverse question roles within the same subjects. Test the frozen rescue rule."""

import json
import sys
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from unittest.mock import patch

import field_rescue as replay
from check import HERE, LOCK, digest, require

t, b = replay.t, replay.b
ROOT = b.BASE / "alternate"
PLAN = HERE / "alternate-plan.json"
CONTROL = HERE / "results/field-rescue.json"
TASKS = [(k, arm, 0) for k in ("question", "fields") for arm in (t.BASE, t.PEER)]
JOBS = 3


def reverse(groups, alternate):
    results = []
    for group in groups:
        source, dest = group["partial"]
        old, missing = group["disjoint"]
        require(
            set(source) == set(old)
            and {alternate[k] for k in old} == set(missing)
            and all(alternate[k] != k and alternate[alternate[k]] == k for k in old),
            "Sibling mapping",
        )
        current = {}
        for view, right in (("partial", dest), ("disjoint", missing)):
            current[view] = [
                sorted(
                    (alternate[k] for k in side),
                    key=lambda x: b.seal(["alternate", j, x]),
                )
                for j, side in enumerate((source, right))
            ]
            left, right_new = map(set, current[view])
            require(
                not left.intersection(source)
                and len(left & right_new) == len(set(source) & set(right))
                and len(left) == len(right_new) == len(source),
                "Reversed population",
            )
        results.append(current)
    return results


def inventory():
    groups, fields = t.f.inventory()
    ids = defaultdict(list)
    for line in (b.BASE / "eng.raw").read_text().splitlines():
        item = json.loads(line)
        g = b.seal(item["link"])
        ids[g].append(b.seal([g, item["question_number"]]))
    alternate = {
        k: pair[1 - i]
        for pair in ids.values()
        if len(pair) == 2
        for i, k in enumerate(pair)
    }
    return reverse(groups, alternate), fields


def pin():
    pin = b.freeze()
    groups, fields = inventory()
    return {
        "protocol": LOCK,
        "engine": pin["engine"],
        "hardware": pin["hardware"],
        "isolation": pin["isolation"],
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "alternate_questions.py",
                "field_rescue.py",
                "field-rescue-design.json",
                "whole_trial.py",
                "whole_score.py",
                "option_fields.py",
                "belebele.py",
                "belebele_score.py",
                "check.py",
                "paired.py",
                "bitext.py",
                "record_probe.py",
            )
        },
        "reference": digest(CONTROL),
        "groups": b.seal(groups),
        "fields": b.seal(fields),
        "jobs": JOBS,
        "arms": {a: b.config(a) for a in (t.BASE, t.PEER)},
        "rule": t.r.RULE,
        "tasks": [list(x) for x in TASKS],
        "max_steps_per_method": t.LIMIT,
        "seconds_per_block": t.SECONDS,
        "design": "Same 412 topics, other English question from each topic. Replace both sides by the companion question and sort each side independently. No overlap of English questions with the original partial list. Same balanced omissions, disjoint control, unordered fields and full competition. Known dataset and related topics, no independent release claim.",
        "decision": b.read(replay.DESIGN),
        "primary": replay.PRIMARY,
    }


def batch(part):
    data = inventory()
    with (
        patch.multiple(t, ROOT=ROOT, PLAN=PLAN, TASKS=TASKS, JOBS=JOBS),
        patch.object(t.f, "inventory", return_value=data),
    ):
        t.batch(part)


def receipt():
    with patch.multiple(t, ROOT=ROOT, PLAN=PLAN):
        return t.receipt()


def measure(i, view, keys, rows):
    require(set(rows) == {t.name(*x) for x in TASKS}, "Arms")
    links = {}
    controls = {}
    for mode, arm, k in TASKS:
        row = rows[t.name(mode, arm, k)]
        field = mode == "fields"
        lengths = [len(x) * (4 if field else 1) for x in keys]
        require(
            not row.get("error")
            and 0 < row["peak"] <= b.bitext.POLICY["max_mib"] * 1024
            and 0 < row["seconds"] <= b.config(arm)["policy"]["max_seconds"]
            and row["steps"] == 1 + sum((n + 15) // 16 for n in lengths)
            and row["loads"] == sum((n + 127) // 128 for n in lengths)
            and row["controls"] == 1 + int(field)
            and row.get("parity", 0)
            == (3 if field and arm == t.BASE and i == 0 and view == "partial" else 0),
            "Resources",
        )
        if field:
            links[mode, arm] = replay.original.undo(i, view, keys, k, row)[0]
        else:
            links[mode, arm] = set(map(tuple, row["links"]))
            require(len(links[mode, arm]) == len(row["links"]), "Duplicate question")
            replay.classify(*keys, links[mode, arm])
    for a in t.f.METHODS:
        for z in t.f.METHODS:
            match = links["question", a].intersection(links["fields", z])
            item = replay.classify(*keys, match)[0]
            item.update(
                {
                    k: rows[t.name("question", a, 0)][k]
                    + rows[t.name("fields", z, 0)][k]
                    for k in ("steps", "seconds", "loads")
                }
            )
            controls[a + "/" + z] = item
    return replay.measure(keys, rows, controls)


def score():
    require(
        b.read(PLAN) == pin() and b.read(ROOT / "seal") == receipt(), "Sealed inputs"
    )
    blocks = {v: [] for v in t.VIEWS}
    groups, _ = inventory()
    for i, group in enumerate(groups):
        raw = b.read(ROOT / str(i))
        require(
            0 < raw["elapsed"] < t.SECONDS and set(raw["cases"]) == set(t.VIEWS), "Case"
        )
        for v in t.VIEWS:
            blocks[v].append(measure(i, v, group[v], raw["cases"][v]))
    results = {v: replay.summarize(rows) for v, rows in blocks.items()}
    return {
        "plan": digest(PLAN),
        "seal": digest(ROOT / "seal"),
        "blocks": blocks,
        "results": results,
        "gates": replay.gates(results),
    }


if __name__ == "__main__":
    if sys.argv[1:] == ["plan"]:
        require(replay.score() == b.read(CONTROL), "Reference")
        t.f.save(PLAN, pin())
    elif sys.argv[1:] == ["run"]:
        require(b.read(PLAN) == pin(), "Plan")
        ROOT.mkdir()
        with ProcessPoolExecutor(JOBS) as pool:
            list(pool.map(batch, range(JOBS)))
        require(b.read(PLAN) == pin(), "Drift")
        t.f.save(ROOT / "seal", receipt())
    elif sys.argv[1:] == ["score"]:
        print(json.dumps(score(), indent=2, allow_nan=False))
    else:
        raise ValueError("Action")
