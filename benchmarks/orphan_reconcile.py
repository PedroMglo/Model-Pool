"""Close the original run after an off-by-one in the total process count."""

from collections import Counter

import orphan_trial as trial
from check import HERE, digest, require
from horizon_trial import save

PRE_SCORE = "0a58102d989cf5b8374f701d6fe0f81151e245fbf7e7d74e4d275e4ede794368"


def reconcile():
    home = trial.ROOT
    require(
        not trial.REPORT.exists() and not (home / "commit.json").exists(),
        "Already evaluated",
    )
    manifest = home / "before-score.sha256"
    require(digest(manifest) == PRE_SCORE, "Different campaign")
    frozen = {
        name: sha
        for sha, name in (r.split() for r in manifest.read_text().splitlines())
    }
    labels = [name + "-" + track for name in trial.PACKAGES for track in trial.TRACKS]
    require(
        set(frozen)
        == {"events", "run.out", "run.log", *(label + ".json" for label in labels)}
        and all(digest(home / k) == v for k, v in frozen.items())
        and (home / "run.out").read_text().splitlines() == labels
        and (home / "run.log").read_text().strip().endswith("ValueError: Observer"),
        "Original outputs",
    )
    events = Counter((home / "events").read_text().splitlines())
    expected = {"cli": 12, "server": 1, "worker": 300}
    require(
        events == {**expected, "started": sum(expected.values())},
        "Unexpected observer event",
    )
    inventory, _, key = trial.inventory()
    require(trial.plan(inventory, key) == trial.read(trial.PLAN), "Drift")
    save(
        home / "commit.json",
        {
            "plan": digest(trial.PLAN),
            "files": {label: frozen[label + ".json"] for label in labels},
            "events": dict(events),
            "correction": {
                "adapter": digest(HERE / "orphan_reconcile.py"),
                "before_scoring": PRE_SCORE,
                "expected_original": 314,
                "expected_corrected": sum(expected.values()),
                "reason": "Total starts are one per CLI, server or worker. No rerun or changes to predictions, population, costs, selection or scoring.",
            },
        },
    )


if __name__ == "__main__":
    reconcile()
