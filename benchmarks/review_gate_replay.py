"""Decision parity on historical ballots with the installed selective-review wheel."""

import json
import sys
from collections import Counter
from pathlib import Path

import passage_trial
import sciq_trial
from check import HERE, LOCK, digest, require, verify
from delivery import tree
from disconnected_trial import network
from passage_score import reconcile
from sciq_support_replay import decide
from squad_context import read

import model_pool_mcp


def exercise(trial, study, source=None):
    stamp = read(trial.WORK / "seal")
    report = read(HERE / "results" / study)
    require(
        digest(trial.WORK / "seal") == report["seal" if source else "receipts"]
        and stamp["plan"] == digest(trial.PLAN) == report["plan"],
        "Population",
    )
    counts = Counter()
    for i in range(trial.PAIRS if source else read(trial.PLAN)["n"]):
        path = trial.WORK / (f"{source}-{i:02}.json" if source else f"{i:04}.json")
        require(digest(path) == stamp["files"][path.name], "Ballot")
        row = read(path)
        _, tops = reconcile(row["replies"])
        lexical, semantic = tops["native"], tops[passage_trial.A]
        expected = lexical[0] if lexical == semantic and len(lexical) == 1 else None
        choice, reason = decide(row["replies"]["primary"]["votes"])
        require(
            choice == expected and type(choice) is type(expected), "Different choice"
        )
        if not source:
            require(choice == row["suggestions"]["local"], "Previous choice")
        counts[reason] += 1
    return counts


def run():
    verify()
    network()
    delivery = HERE / "results/delivery-reviewgate.json"
    package = Path(model_pool_mcp.__file__).parent
    require(
        package.is_relative_to(Path(sys.prefix))
        and tree(package) == read(delivery)["package"],
        "Installed package",
    )
    expected = read(HERE / "results/selective-review.json")
    rows = {"sciq": exercise(sciq_trial, "sciq.json")}
    for source, lang in passage_trial.LANG.items():
        rows[lang] = exercise(passage_trial, "passage.json", source)
        require(
            rows[lang]["bm25"]
            == expected["bilingual"][lang]["primary"]["separate_votes"]["accepted"],
            "Language coverage",
        )
    science = expected["science"]["arms"]["e5-small"]
    require(
        rows["sciq"]["bm25"]
        == science["cli"]["require_agreement"]["accepted"]
        + science["unlabelled_proposals"]["require_agreement"],
        "All questions",
    )
    network()
    return {
        "protocol": LOCK,
        "delivery": digest(delivery),
        "report": digest(HERE / "results/selective-review.json"),
        "adapter": digest(Path(__file__)),
        "decision": digest(HERE / "sciq_support_replay.py"),
        "rows": rows,
        "scope": "Decision-only checks on prior lexical and E5 votes with support limit one. No inference, latency or new qualification.",
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))
