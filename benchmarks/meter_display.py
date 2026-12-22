"""Audit answers as presented over stdio on the existing bilingual replay."""

import asyncio
import json
import re
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

import meter_records as records
import meter_replay as previous
import meter_trial as trial
from check import HERE, digest, require
from horizon_trial import save

from model_pool_mcp.qualification import seal

ROOT = trial.ROOT.parent / "metertext"
WHEEL = ROOT.parent / "rebuilt-metertext" / trial.WHEEL.name
PLAN = ROOT / "display-plan.json"
REPORT = HERE / "results/meter-display.json"


def check_text(cap, pt, out):
    text = out["answer"]
    r = out["result"]
    require(
        text.strip()
        and not any(
            k in text
            for k in (
                "column =",
                "None",
                "headroom =",
                "interval_95",
                "exceeded_steps",
                "'record'",
                "'value'",
            )
        ),
        "Internal fields",
    )

    def numbers(line):
        return [float(s) for s in re.findall(r"-?\d+(?:\.\d+)?(?:e[+-]?\d+)?", line)]

    def matches(values, line, skip=0):
        return numbers(line)[skip:] == [float(f"{n:.8g}") for n in values]

    lines = text.splitlines()
    if cap == "forecast":
        return (
            len(lines) == 1
            and text.startswith("Previsão " if pt else "Forecast ")
            and matches(r["forecast"], text)
        )
    if cap == "estimate_rate":
        return (
            len(lines) == 3
            and text.startswith("Média posterior " if pt else "Posterior mean ")
            and matches([r["mean"]], lines[0])
            and lines[1].startswith(
                "Intervalo de credibilidade de 95%" if pt else "95% credible interval"
            )
            and matches(r["interval_95"], lines[1], 1)
            and numbers(lines[2]) == [r["alpha"], r["beta"]]
        )
    if cap == "capacity_plan":
        return (
            len(lines) == 4
            and text.startswith("Capacidade " if pt else "Capacity ")
            and matches([r["capacity"]], lines[0])
            and matches(r["headroom"], lines[1])
            and all(
                numbers(line) == r[k]
                and (bool(r[k]) or line.endswith("nenhum" if pt else "none"))
                for k, line in zip(
                    ("exceeded_steps", "possible_excess_steps"), lines[2:], strict=True
                )
            )
        )
    flags = r["anomalies"]
    if not flags:
        return text == (
            "Nenhuma anomalia assinalada." if pt else "No outliers flagged."
        )
    if cap == "detect_anomalies":
        return ("a partir de zero" if pt else "zero-based") in text and numbers(
            text
        ) == flags
    return ("a partir de 1" if pt else "one-based") in text and numbers(
        text.split("—")[-1]
    ) == [v for h in flags for v in (h["record"], h["value"])]


def audit():
    lock = json.loads((ROOT / "commit.json").read_text())
    require(lock["plan"] == digest(PLAN), "Plan")
    report = json.loads(previous.REPORT.read_text())
    summary = {}
    for lang in ("pt", "en"):
        path = ROOT / (lang + ".json")
        require(
            digest(path) == lock["files"][lang]["hash"]
            and lock["files"][lang]["events"]
            == report["lock"]["files"][lang]["events"],
            "Changed rows or calls",
        )
        counts = dict.fromkeys(trial.PROMPTS, 0)
        outcomes = []
        for row, (key, data) in zip(
            json.loads(path.read_text()), trial.tasks(trial.energy.load()), strict=True
        ):
            org, i, cap, fault = key
            out = row["out"]
            ref = report["groups"][lang][org][cap]["items"][
                i * 2 + int(fault) if cap in records.DETECTORS else i
            ]
            require(
                row["key"] == key
                and row["input"] == seal(data)
                and out["status"] == "ok"
                and all(
                    r["plan"]["language"] == lang
                    and r["plan"]["steps"] == [trial.GOALS.get(cap, cap)]
                    for r in (row["preview"], out)
                )
                and out["execution"]["steps"] == trial.steps(cap)
                and seal(out["result"]) == ref["result"]
                and seal(out["evidence"]) == ref["trace"]
                and check_text(cap, lang == "pt", out),
                "Display or evidence",
            )
            counts[cap] += 1
            outcomes.append([key, seal(out["answer"])])
        summary[lang] = {"verified": counts, "answers": seal(outcomes)}
    save(
        REPORT,
        {
            "lock": lock,
            "scope": json.loads(PLAN.read_text()),
            "summary": summary,
            "promotion": False,
        },
    )
    print(summary)


async def main():
    require(
        digest(previous.PLAN) == records.PIN
        and digest(previous.REPORT) == records.SECOND,
        "Reference",
    )
    prior = json.loads(previous.PLAN.read_text())
    sha = json.loads((HERE / "results/offline-metertext.json").read_text())[
        "installation"
    ]["candidate"]["wheel"]
    require(
        digest(previous.WHEEL) == prior["worker_wheel"] and digest(WHEEL) == sha,
        "Wheel",
    )
    with ZipFile(previous.WHEEL) as old, ZipFile(WHEEL) as new:
        files = {k for k in old.namelist() if k.startswith("model_pool_mcp/")}
        require(
            files == {k for k in new.namelist() if k.startswith("model_pool_mcp/")}
            and {k for k in files if old.read(k) != new.read(k)}
            == {"model_pool_mcp/presentation.py"},
            "Unexpected change",
        )
    original = trial.pin

    def pin(grid):
        spec = original(grid)
        require(
            previous.plan(
                json.loads(records.PLAN.read_text()),
                {
                    **spec,
                    "engine": prior["engine"],
                    "worker_wheel": prior["worker_wheel"],
                },
            )
            == prior,
            "Population drift",
        )
        return {
            **spec,
            "previous": records.SECOND,
            "audit": digest(Path(__file__)),
            "records": digest(HERE / "meter_records.py"),
        }

    with (
        patch.object(trial, "ROOT", ROOT),
        patch.object(trial, "WHEEL", WHEEL),
        patch.object(trial, "SHA", sha),
        patch.object(trial, "PLAN", PLAN),
        patch.object(trial, "pin", pin),
    ):
        grid = trial.energy.load()
        spec = pin(grid)
        save(PLAN, spec)
        await trial.run(grid, spec)
    audit()


if __name__ == "__main__":
    asyncio.run(main())
