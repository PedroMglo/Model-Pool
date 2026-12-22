"""Score sealed development responses and audit strict answer fidelity."""

import json
import runpy
from collections import Counter
from decimal import Decimal
from pathlib import Path

from check import digest, require, verify
from compound_inventory import C02, INDEX

SCORER = "229c04ecaa249ccc5b555dee11c85fe93d073d41eee61b6c3584065ae33c9df3"
SOURCE = "https://huggingface.co/spaces/adyen/DABstep/blob/f0189a616c81f8ea47ac1231d71f4d189588cef2/dabstep_benchmark/evaluation/scorer.py"


def strict(key, answer, target):
    if key in {"1681", "1753", "1464"}:

        def parts(text):
            return sorted(int(x.strip()) for x in text.split(",") if x.strip())

        return parts(answer) == parts(target)
    if key in {"1273", "1305", "1871"}:
        precision = 14 if key == "1871" else 6
        return answer == format(Decimal(target.strip()), f".{precision}f")
    if key == "2697":
        letter, _, amount = target.partition(":")
        return (
            bool(amount) and answer == f"{letter.strip()}:{Decimal(amount.strip()):.2f}"
        )
    return answer.strip().lower() == target.strip().lower()


def main():
    verify()
    run = json.loads((C02 / "development.json").read_text())
    pin = run["receipt"]
    folder = C02 / run.pop("folder")
    preds = folder / "predictions.json"
    require(
        run["sealed"] == digest(preds)
        and digest(INDEX) == pin["inventory"]
        and pin["dependencies"]["dab_score.py"] == digest(Path(__file__))
        and pin == json.loads((folder / "receipt.json").read_text()),
        "Seal",
    )
    report = json.loads(preds.read_text())
    answers = report.pop("answers")
    scorer = C02 / "scorer.txt"
    require(digest(scorer) == SCORER, "Reviewed evaluator only")
    judge = runpy.run_path(str(scorer))["question_scorer"]
    tasks = C02 / "raw/data/tasks/dev.jsonl"
    require(
        digest(tasks)
        == json.loads(INDEX.read_text())["C02"]["files"]["data/tasks/dev.jsonl"],
        "Source",
    )
    summary = {"easy": Counter(), "hard": Counter()}
    outcomes = {}
    for line in tasks.read_text().splitlines():
        task = json.loads(line)
        key = str(task["task_id"])
        level = task["level"]
        answer = answers[key]
        target = str(task["answer"])
        official = judge(answer, target)
        exact = strict(key, answer, target)
        summary[level].update(n=1, official=int(official), strict=int(exact))
        outcomes[key] = {"level": level, "official": official, "strict": exact}
    require(len(outcomes) == len(answers) == 10, "Coverage")
    print(
        json.dumps(
            {
                **run,
                **report,
                "evaluator": SOURCE,
                "sha256": SCORER,
                "summary": summary,
                "tasks": outcomes,
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
