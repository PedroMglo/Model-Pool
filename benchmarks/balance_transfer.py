"""Use the original primary while reconstructing controls, then select fixed-local."""

import json
import sys
from contextlib import contextmanager
from unittest.mock import patch

import balance_repeat as repeat
from check import HERE, digest, require
from horizon_trial import save
from squad_context import read

REPORT = repeat.REPORT
score = repeat.score


def design():
    first = read(repeat.FIRST)
    with patch.object(repeat.trial, "PRIMARY", first["primary"]):
        spec = repeat.design()
    require(
        spec["arms"][repeat.PRIMARY] == first["arms"][repeat.PRIMARY],
        "Changed transfer rule",
    )
    spec["primary"] = repeat.PRIMARY
    spec["programs"]["balance_transfer.py"] = digest(HERE / "balance_transfer.py")
    return spec


@contextmanager
def study():
    with repeat.study(), patch.object(repeat.trial, "design", design):
        yield


if __name__ == "__main__":
    with study():
        (action,) = sys.argv[1:]
        if action == "design":
            save(repeat.PLAN, design())
        elif action == "predict":
            repeat.trial.predict()
        elif action == "score":
            print(json.dumps(score.score(), sort_keys=True, indent=2, allow_nan=False))
        else:
            raise SystemExit(2)
