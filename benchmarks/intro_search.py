"""Recheck the original compound suite, varying order, exclusions and quoting."""

import asyncio
import json
import sys
from pathlib import Path
from unittest.mock import patch

import compound_trial as trial
from check import HERE, digest
from horizon_trial import save

ROOT = trial.ROOT.parent / "introsearch"
PLAN = HERE / "introsearch-plan.json"
RELEASES = {"before": "compound", "after": "introsearch"}
CASES = {
    **trial.CASES,
    "intro": [
        "Sem classificar 'ignored operand', procura 'return' e conta as palavras.",
        "Without classifying 'ignored operand', search for 'return' and show the word count.",
    ],
    "intro_curly": [
        "Sem classificar ‘ignored operand’, pesquisa ‘return’ e conta as palavras.",
        "Without classifying ‘ignored operand’, look for ‘return’ and show the word count.",
    ],
    "list": [
        "Sem OCR, pesquisa ou classificação, conta as palavras.",
        "Without OCR, search for 'return' or classification, count words.",
    ],
    "curly_data": [
        "Procura ‘não classifiques’ e conta as palavras.",
        "Find ‘do not classify’ and count words.",
    ],
}
original_plan = trial.plan
original_goals = trial.expected_goals
original_check = trial.correct


def plan():
    receipt = original_plan()
    receipt["helpers"]["intro_search.py"] = digest(Path(__file__))
    return receipt


def expected_goals(name):
    return original_goals("no_search" if name == "list" else name)


def correct(out, name, text, lang):
    return original_check(out, "data" if name == "curly_data" else name, text, lang)


def settings():
    return patch.multiple(
        trial,
        ROOT=ROOT,
        PLAN=PLAN,
        RELEASES=RELEASES,
        CASES=CASES,
        plan=plan,
        expected_goals=expected_goals,
        correct=correct,
    )


if __name__ == "__main__":
    with settings():
        if sys.argv[1:] == ["--pin"]:
            save(PLAN, plan())
        elif sys.argv[1:] in (["before"], ["after"]):
            asyncio.run(trial.run(sys.argv[1]))
        elif not sys.argv[1:]:
            print(json.dumps(trial.report(), indent=2, sort_keys=True, allow_nan=False))
        else:
            raise SystemExit(2)
