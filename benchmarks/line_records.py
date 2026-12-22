"""Audit the XKB diagnostic. A retry or a second language is not a new source."""

import hashlib
import json
import re
from collections import Counter
from statistics import median

from additional_records import case_budget
from check import HERE, LOCK, digest, require

from model_pool_mcp.qualification import Decisions, Experiment, Resources, Scope, seal

PLAN = HERE / "line-lookup-audit.json"
REPORT = HERE / "results/line-lookup.json"
ARMS = ("analyze", "pt", "en", "pair")
CERT = seal(
    [
        {
            "goal": "literal",
            "capability": "literal",
            "method": "unique_line_recount",
            "verified": True,
            "proposal_id": "e0",
            "verification_id": "e1",
        }
    ]
)


def read(path):
    return json.loads(path.read_bytes())


def audit(pin, data):
    parent = HERE / "line-lookup-plan.json"
    retry = HERE / "line-lookup-retry.json"
    initial = read(parent)
    second = read(retry)
    original = (
        (HERE / "line_trial.py")
        .read_bytes()
        .replace(
            b'"started": 7, "server": 1, "cli": 6',
            b'"started": 8, "server": 1, "cli": 6',
        )
    )
    require(
        pin["protocol"] == LOCK
        and pin["parent"] == second["parent"] == digest(parent)
        and pin["retry"] == digest(retry)
        and all(second[k] == v for k, v in initial.items())
        and {k: pin[k] for k in initial if k != "helpers"}
        == {k: v for k, v in initial.items() if k != "helpers"}
        and initial["helpers"]
        == {**pin["helpers"], "line_trial.py": hashlib.sha256(original).hexdigest()}
        and all(digest(HERE / k) == v for k, v in pin["helpers"].items())
        and pin["amendment"] == digest(HERE / "line_retry.py")
        and pin["wheel"]
        == read(HERE / "results/offline-linelookup.json")["installation"]["candidate"][
            "wheel"
        ]
        and pin["isolation"]
        == {"interfaces": ["lo"], "ipv4_routes": 0, "external_ipv6_routes": 0}
        and data["plan"] == digest(PLAN),
        "Study drift",
    )
    rows = data["rows"]
    require(
        data["events"] == {"started": 7, "server": 1, "cli": 6}
        and data["previews"]
        == data["exclusions"]
        == len(rows)
        == len(pin["cases"])
        == len({r["key"] for r in rows})
        == 60
        and data["revocations"] == 1
        and Counter(c["group"] for c in pin["cases"])
        == {"present": 24, "missing": 24, "ambiguous": 12},
        "Coverage",
    )
    for i, (r, c) in enumerate(zip(rows, pin["cases"], strict=True)):
        times = r["times"]
        require(
            r["key"] == c["key"]
            and r["cli"] is (i in (0, 1, 24, 25, 48, 49))
            and set(times) == set(ARMS)
            and 0
            < min(times.values())
            <= max(times.values())
            < pin["policy"]["max_seconds"]
            and sum(times.values()) <= r["elapsed"] < pin["case_seconds"]
            and 0 < r["rss"] <= pin["policy"]["max_mib"] * 1024,
            "Resource receipt",
        )
        expected = {
            "present": "accept",
            "missing": "no_matching_line",
            "ambiguous": "ambiguous_line",
        }[c["group"]]
        for field in ("choice", "control"):
            x = r[field]
            decision = x["decision"]
            require(
                decision in ("accept", "no_matching_line", "ambiguous_line")
                or field == "control"
                and decision == "truncated",
                "Decision",
            )
            if field == "choice" and decision == "accept":
                require(
                    x["certificate"] == CERT
                    and re.fullmatch("[0-9a-f]{64}", x["result"]),
                    "Certificate",
                )
            else:
                require(set(x) == {"decision", "correct"}, "Unexpected proof")
            if decision != "accept" or expected != "accept":
                require(x["correct"] is (decision == expected), "Outcome")
            else:
                require(type(x["correct"]) is bool, "Reference check")


def records():
    pin, data = read(PLAN), read(REPORT)
    audit(pin, data)
    rows = data["rows"]
    n = len(rows)
    for arm in ARMS:
        control = arm == "pair"
        verdicts = [r["control" if control else "choice"] for r in rows]
        choices = [v for v in verdicts if v["decision"] == "accept"]
        times = [r["times"][arm] * 1000 for r in rows]
        policy = pin["policy"]
        yield Experiment(
            scope=Scope(
                protocol=LOCK,
                dataset=pin["dataset"],
                partition=pin["partition"],
                origin="xkeyboard-config",
                split="diagnostic",
                capability="literal",
                language={"pt": "pt-PT", "en": "en"}.get(arm, "und"),
                domain="keyboard-layouts",
                difficulty="2",
                risk="standard" if control else "critical",
                hardware=pin["hardware"],
                budget=case_budget(policy, pin["case_seconds"]),
                channel="joint"
                if control
                else "analyze"
                if arm == "analyze"
                else "ask",
                universe=n,
                eligible=n,
            ),
            engine=pin["engine"],
            evaluator=pin["helpers"]["line_trial.py"]
            if not control
            else pin["amendment"],
            evidence=digest(REPORT),
            configuration="substring_intersection"
            if control
            else "unique_line_recount",
            configuration_sha256=seal(
                [pin["wheel"], arm, pin["per_control_call"] if control else policy]
            ),
            metric="exact_result",
            direction="max",
            score=sum(v["correct"] for v in verdicts) / n,
            cases=n,
            decisions=Decisions(
                accepted=len(choices),
                correct=sum(v["correct"] for v in choices),
                verified=None if control else len(choices),
                failures=sum(v["decision"] == "truncated" for v in verdicts),
                unambiguous=n if not control else None,
                selected_correctly=n if not control else None,
                traced=n,
                forbidden_operations=0,
                deterministic_model_calls=0,
                exact_generation=0,
                downloads=0,
                leaks=0,
                empty_successes=0,
                budget_violations=0,
            ),
            resources=Resources(
                p50_ms=median(times),
                p95_ms=sorted(times)[(95 * n - 1) // 100],
                total_ms=sum(times),
                max_rss_kib=max(r["rss"] for r in rows),
            ),
            preregistration=digest(PLAN),
        )
