"""Repeat the exact bilingual requests after presentation and language fixes."""

import asyncio
import sys
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import isolation_probe
import line_pair
import natural_score
import ner_pair
import ner_resume
from av_refs import read
from check import HERE, digest, require
from horizon_trial import save

FIRST = {
    "ner": (
        "c1290925549edb9deab314e90833eb6feb2f612a4564d24cd770e561eca39de6",
        "e93bdf4741ddee91af7e637329141253101c67e40bdf36d6809cda59ed37b8f1",
    ),
    "line": (
        "4d3a405082d37ab76fcbf84d6eee342186d258c24cdab472b247a9298318c533",
        "d4a21343ab987ad76b3b73029adede420f7476fb1c77fe01811c05ff0515a18a",
    ),
}
WORK = ner_pair.BASE / "naturalview"
WHEEL = ner_pair.BASE / "rebuilt-naturalview" / ner_pair.WHEEL.name


def main(kind, action):
    trial = {"ner": ner_pair, "line": line_pair}[kind]
    plan = HERE / (kind + "-replay-plan.json")
    first = HERE / "results" / (kind + "-pair.json")
    original = read(trial.PLAN)
    source = read(first)
    sha = read(HERE / "results/offline-naturalview.json")["installation"]["candidate"][
        "wheel"
    ]
    require(
        (digest(trial.PLAN), digest(first)) == FIRST[kind]
        and digest(trial.WHEEL) == original["wheel"]
        and digest(WHEEL) == sha
        and digest(Path(natural_score.__file__)) == source["scorer"]
        and digest(ner_resume.RECOVERY)
        == read(HERE / "results/ner-pair.json")["lock"]["recovery"]
        and read(ner_resume.RECOVERY)["script"] == digest(Path(ner_resume.__file__)),
        "Reference",
    )
    with ZipFile(trial.WHEEL) as old, ZipFile(WHEEL) as new:
        files = {k for k in old.namelist() if k.startswith("model_pool_mcp/")}
        require(
            files == {k for k in new.namelist() if k.startswith("model_pool_mcp/")}
            and {k for k in files if old.read(k) != new.read(k)}
            == {"model_pool_mcp/decisions.py", "model_pool_mcp/presentation.py"},
            "Engine delta",
        )

    base = trial.pin

    def pin():
        spec = base()
        key = "engine" if kind == "ner" else "engines"
        require(
            spec == {**original, "wheel": sha, key: spec[key]}
            and spec[key] != original[key],
            "Conditions",
        )
        return {
            **spec,
            "first_plan": FIRST[kind][0],
            "baseline": FIRST[kind][1],
            "adapter": digest(Path(__file__)),
            "scorer": source["scorer"],
            "transport": digest(Path(ner_resume.__file__)),
        }

    with (
        patch.multiple(trial, WORK=WORK, WHEEL=WHEEL, SHA=sha, PLAN=plan, pin=pin),
        patch.object(isolation_probe, "Client", ner_resume.Client),
    ):
        if action == "pin":
            save(plan, pin())
        elif action == "run":
            asyncio.run(trial.run())
        else:
            require(action == "score", "Action")
            natural_score.score(kind, "replay")


if __name__ == "__main__":
    main(*sys.argv[1:])
