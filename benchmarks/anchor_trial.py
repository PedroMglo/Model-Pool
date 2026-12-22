"""Precommit consumer choices, compute and seal links before scoring."""

import sys
import time

import anchor_coverage as calibration
import anchor_dev as dev
import anchor_vectors as index
import reciprocal_trial as prior
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read

from examples import anchor_pairs
from model_pool_mcp.qualification import seal

PLAN = HERE / "anchor-plan.json"
PRED = index.ROOT / "predictions.json"
SEAL = index.ROOT / "pairs.seal"
RESULT = HERE / "results/anchor-pairs.json"
PRIMARY = "coverage-team-context"
CONTROLS = ["defer", "lexical", "raw-e5", "raw-mini", "consensus", "cascade", "margin"]
NATIVE = "e5-supported"


def design():
    require(index.pin() == read(index.PLAN), "Index drift")
    _, rows = index.build.inventory()
    entries = read(dev.DEV)
    final = read(calibration.OUTPUT)
    require(
        entries["archive"] == digest(dev.ARCHIVE)
        and all(digest(HERE / k) == v for k, v in entries["helpers"].items())
        and final["adapter"] == digest(HERE / "anchor_coverage.py")
        and final["previous"] == digest(dev.DEV)
        and not set(entries["sources"]).intersection(rows),
        "Calibration",
    )
    arms = {
        f"{kind}-{label}-{mode}": {
            "models": models,
            "params": source["choices"][label][mode],
        }
        for kind, source in (("coverage", final), ("sparse", entries))
        for label, models in dev.GROUPS.items()
        for mode in ("plain", "context")
    }
    arms[NATIVE] = {
        "models": [dev.A],
        "params": {"weight": 0, "floor": 0.05, "bonus": 1.5, "threshold": 1.05},
    }
    require(len(arms) == 13 and arms[PRIMARY]["params"]["weight"] == 0.25, "Choices")
    return {
        "index": digest(index.PLAN),
        "vectors": digest(index.build.WORK / "seal"),
        "development": digest(calibration.OUTPUT),
        "partition": seal(list(prior.groups(rows))),
        "arms": arms,
        "controls": CONTROLS,
        "primary": PRIMARY,
        "views": prior.VIEWS,
        "programs": {
            k: digest(HERE / k)
            for k in (
                "anchor_trial.py",
                "anchor_score.py",
                "anchor_vectors.py",
                "reciprocal_trial.py",
                "reciprocal_score.py",
                "center_audit.py",
                "../examples/anchor_pairs.py",
                "../examples/centered_pairs.py",
            )
        },
        "design": "Same two 80x80 blocks per application. Replace 0, 16, 64 or 80 targets with other messages. No pair labels or original ordering given to consumer. The contextual team uses only common reciprocal pairs with normalized separation >=0.25, at least eight anchors. Remove each tested endpoint from its own profile comparison. Compare each single alone, simple score averaging, both calibration criteria, conventional pair rules, lexical and defer. e5-supported approximates the current centered selector with its 60% support floor. Same MCP passage vectors for all applicable consumers. No scoring before seal.",
        "decision": "Primary coverage-team-context. For each of three applications require precision >=98%, source coverage >=50%, loss <=0.50 per source and strictly fewer loss units than every other method on both complete and partial. Require zero disjoint proposals. Report sparse as a separate diagnostic. Price ten per wrong link, one per skipped available source. No double charge on a wrong source. No promotion or tuning on these applications.",
        "budget": "At most 20 MCP batches of 16 for 80+80 passages per arm per block and view, each one step, 60s, 3500MiB, one worker thread. Use a shared private index, built once in at most 1200s wall time. Consumer matching under ten seconds per arm per block. Report shared costs separately from matching, no inference savings attributed to diagnostics.",
    }


def apply(spaces, arm, label):
    links, anchors = anchor_pairs.propose(
        [spaces[k] for k in arm["models"]], **arm["params"]
    )
    if label == NATIVE and len(links) < 48:
        links = []
    return {"links": links, "anchors": anchors}


def predict():
    pin = design()
    require(
        pin == read(PLAN) and not PRED.exists() and not SEAL.exists(), "Freeze first"
    )
    _, rows = index.build.inventory()
    values, meta = prior.index(rows)
    require(0 < meta["elapsed"] <= 1200, "Index budget")
    outputs = {}
    for app, block, view, x, y in prior.groups(rows):
        space = dev.old.space(values, app, x, y)
        matrices = {}
        for name, (left, right) in space.items():
            matrices[name] = [prior._cosines(v, right) for v in left]
        left_text = [rows[app][k][0] for k in x]
        right_text = [rows[app][k][1] for k in y]
        start = time.monotonic()
        controls = prior.proposals(matrices, left_text, right_text, {})
        elapsed = time.monotonic() - start
        require(set(controls) == set(CONTROLS) and 0 < elapsed <= 10, "Controls")
        chosen = {}
        for label, arm in pin["arms"].items():
            start = time.monotonic()
            result = apply(space, arm, label)
            elapsed_arm = time.monotonic() - start
            require(0 < elapsed_arm <= 10, "Matching deadline")
            chosen[label] = result | {"seconds": elapsed_arm}
        outputs[f"{app}/{block}/{view}"] = {
            "controls": {k: sorted(v) for k, v in controls.items()},
            "control_seconds": elapsed,
            "arms": chosen,
        }
    require(pin == design() and len(outputs) == 24, "Case drift")
    save(PRED, {"outputs": outputs, "index": meta})
    save(SEAL, {"plan": digest(PLAN), "output": digest(PRED)})


if __name__ == "__main__":
    with index.study():
        if sys.argv[1:] == ["pin"]:
            save(PLAN, design())
        elif sys.argv[1:] == ["predict"]:
            predict()
        else:
            raise SystemExit(2)
