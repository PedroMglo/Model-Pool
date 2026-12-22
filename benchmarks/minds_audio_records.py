"""Audit aggregate MInDS audio and identity links without accessing private inputs."""

import math
from statistics import median

from additional_records import RESULTS, case_budget, read, trial
from check import HERE, LOCK, digest, require
from transcript_records import NEURAL, SPARSE

from model_pool_mcp.qualification import Decisions, Resources, Scope, seal

AUDIO = HERE / "minds-audio-plan.json"
MATCH = HERE / "minds-match-plan.json"
REPORT = RESULTS / "minds-audio.json"
LOCALES = {"pt": "pt-PT", "en": "en-US"}
MIXES = {"full": 56, "partial": 28, "none": 0}
TARGETS = ("phrase", "review")


def check_speech(r):
    n = r["clips"]
    require(
        n == 112 == sum(r["statuses"].values())
        and r["words"] > 0
        and r["edits"] == r["substitutions"] + r["insertions"] + r["deletions"]
        and min(r["substitutions"], r["insertions"], r["deletions"]) >= 0
        and r["edits"] / r["words"] == r["word_error_rate"]
        and 0 < r["median_seconds"] <= r["p95_seconds"] <= 90
        and r["p95_seconds"] <= r["seconds"] <= 90 * n
        and 0 < r["audio_seconds"] <= 300 * n
        and 0 < r["peak_kib"] <= 3072 * 1024
        and 0 < r["peaks_measured"] <= n
        and all(r["statuses"].get("ok", 0) <= r[k] <= n for k in ("steps", "loads")),
        "Speech metrics",
    )


def check_batch(b, mix, methods):
    n, p = b["usable"], b["present"]
    require(
        0 < n <= 56
        and p == MIXES[mix]
        and set(b["calls"]) == NEURAL
        and set(b["counts"]) == methods,
        "Match batch",
    )
    calls = b["calls"].values()
    require(
        min(b["phrase_seconds"], b["lexical_and_review_seconds"]) > 0
        and sum(c["seconds"] for c in calls)
        + b["phrase_seconds"]
        + b["lexical_and_review_seconds"]
        <= 120
        and sum(c["steps"] for c in calls) <= 36,
        "Combined cost",
    )
    for c in calls:
        require(
            c["steps"] == 5 + math.ceil(n / 16)
            and c["loads"] == 2
            and 0 < c["peak"] <= 3500 * 1024
            and c["seconds"] > 0
            and len(c["evidence"]) == 64,
            "Matching cost",
        )
    for t, w, u in b["counts"].values():
        require(
            all(type(x) is int for x in (t, w, u))
            and 0 <= t <= p
            and 0 <= u <= 56 - p
            and 0 <= w - u <= p - t
            and t + w <= n,
            "Link counts",
        )


def seconds(key, b):
    if key == "phrase":
        return b["phrase_seconds"]
    cost = 0 if key in NEURAL | {"agreement"} else b["lexical_and_review_seconds"]
    for name in NEURAL:
        if key.endswith((name, "agreement")) or key == "review":
            cost += b["calls"][name]["seconds"]
    return cost


def check_cell(part, rows, speech, methods):
    require(
        sum(b["usable"] for b in rows) == speech["statuses"].get("ok", 0)
        and set(part["arms"]) == methods
        and set(part["passes"]) == set(TARGETS),
        "Usable transcripts",
    )
    p = sum(b["present"] for b in rows)
    for k, r in part["arms"].items():
        t, w, u = map(sum, zip(*(b["counts"][k] for b in rows), strict=True))
        cost = sum(seconds(k, b) for b in rows)
        require(
            r
            == {
                "present": p,
                "queries": 112,
                "correct": t,
                "wrong": w,
                "unsupported": u,
                "omitted": 112 - t - w,
                "precision": t / (t + w) if t + w else None,
                "coverage": (t + w) / 112,
                "recall": t / p if p else None,
                "unsupported_rate": u / (112 - p) if p != 112 else None,
                "utility": t - 49 * w,
            }
            and math.isclose(cost, part["matching_seconds"][k], rel_tol=1e-12)
            and math.isclose(
                cost + speech["seconds"], part["pipeline_seconds"][k], rel_tol=1e-12
            ),
            "Totals",
        )
    base = part["arms"]["strong"]
    for key in TARGETS:
        # Phrase is a strict subset and review a superset of strong.
        r = part["arms"][key]
        d = part["changes_from_strong"][key]
        delta = r["correct"] - base["correct"]
        wrong = r["wrong"] - base["wrong"]
        require(
            d
            == {
                "introduced": max(0, wrong),
                "prevented": max(0, -wrong),
                "recovered": max(0, delta),
                "lost": max(0, -delta),
            }
            and (max(delta, wrong) <= 0 if key == "phrase" else min(delta, wrong) >= 0),
            "Marginal count",
        )
        expected = (
            r["wrong"] == 0
            if p == 0
            else r["correct"] >= 49 * r["wrong"]
            and 5 * r["correct"] >= 4 * p
            and all(
                r["utility"] > a["utility"] for k, a in part["arms"].items() if k != key
            )
        )
        require(part["passes"][key] == expected, "Decision rule")


def audit(data):
    a, m = read(AUDIO), read(MATCH)
    require(
        a["protocol"] == m["protocol"] == data["protocol"] == LOCK
        and digest(AUDIO)
        == data["plans"]["speech"]
        == m["audio"]
        == "d5f67413e8899da4a0f036be1825e6ad7ba643537c8f618bb532eaaf794fd43d"
        and digest(MATCH)
        == data["plans"]["match"]
        == "c00fa42b8d2a95f2d98e6c32c08627076c3d0387b5750ff9680b73dff5426117"
        and digest(HERE / "transcript-plan.json") == m["prior"]
        and digest(HERE / "minds-vectors-plan.json") == a["input"]
        and a["delivery"] == digest(RESULTS / "delivery-grantwatch.json")
        and data["scorer"] == digest(HERE / "minds_match_score.py")
        and all(
            digest(HERE / k) == v
            for plan in (a, m, read(HERE / "transcript-plan.json"))
            for k, v in plan["programs"].items()
        )
        and all(len(data["seals"][k]) == 64 for k in ("match", "speech"))
        and data["columns"] == ["correct", "wrong", "unsupported"]
        and data["mcp_calls"] == {"analyze": 248, "preview": 248},
        "Spoken request receipt",
    )
    require(
        len(data["batches"]) == 12
        and len(data["cells"]) == 6
        and set(data["audio"]) == set(LOCALES),
        "Population",
    )
    methods = set(m["arms"])
    for lang in LOCALES:
        speech = data["audio"][lang]
        check_speech(speech)
        for mix in MIXES:
            rows = [data["batches"][f"{lang}-{fold}-{mix}"] for fold in (0, 1)]
            for row in rows:
                check_batch(row, mix, methods)
            check_cell(data["cells"][lang + "-" + mix], rows, speech, methods)
    require(
        data["all_conditions"]
        == {
            k: all(part["passes"][k] for part in data["cells"].values())
            for k in TARGETS
        },
        "Conclusion",
    )


def records():
    require(
        digest(REPORT)
        == "2a470084314b958d5782d06db7c3f2dbe6c7eb7ffca81edeec4dba80e186a57d",
        "Changed MInDS audio receipt",
    )
    data = read(REPORT)
    audit(data)
    a, m = read(AUDIO), read(MATCH)
    common = {"lock": LOCK, "plans": data["plans"], "scorer": data["scorer"]}
    for lang, locale in LOCALES.items():
        row = data["audio"][lang]
        population = {
            "protocol": LOCK,
            "dataset": seal([locale, a["files"]]),
            "origin": "minds14",
            "split": "diagnostic",
            "language": lang,
            "difficulty": "3-5",
            "risk": "standard",
            "hardware": None,
            "universe": a["population"][locale],
            "eligible": 112,
        }
        scope = Scope(
            **population,
            domain="spoken-requests",
            capability="transcribe",
            channel="analyze",
            partition=a["selection"][locale],
            budget=case_budget(a["policy"], 90),
        )
        resource = (
            Resources(
                p50_ms=row["median_seconds"] * 1000,
                p95_ms=row["p95_seconds"] * 1000,
                total_ms=row["seconds"] * 1000,
                max_rss_kib=row["peak_kib"],
            )
            if row["peaks_measured"] == 112
            else None
        )
        yield trial(
            REPORT,
            dict(common, engine=a["engine"]),
            scope,
            "minds.whisper-base",
            "word_error_rate",
            row["word_error_rate"],
            direction="min",
            resources=resource,
        )
        for mix in MIXES:
            cell = lang + "-" + mix
            for key, counts in data["cells"][cell]["arms"].items():
                channel = (
                    "reference"
                    if key in SPARSE | {"phrase"}
                    else "analyze"
                    if key in NEURAL
                    else "joint"
                )
                scope = Scope(
                    **population,
                    domain="transcript-" + mix,
                    capability="align",
                    channel=channel,
                    partition=seal([data["plans"], cell]),
                    budget=case_budget(m["policy"], 120),
                )
                resource = None
                if channel == "analyze":
                    calls = [
                        data["batches"][f"{lang}-{i}-{mix}"]["calls"][key]
                        for i in (0, 1)
                    ]
                    times = [c["seconds"] * 1000 for c in calls]
                    resource = Resources(
                        p50_ms=median(times),
                        p95_ms=max(times),
                        total_ms=sum(times),
                        max_rss_kib=max(c["peak"] for c in calls),
                    )
                decisions = Decisions(
                    accepted=counts["correct"] + counts["wrong"],
                    correct=counts["correct"],
                    failures=112 - row["statuses"].get("ok", 0),
                )
                yield trial(
                    REPORT,
                    dict(common, engine=m["engine"]),
                    scope,
                    "transcript." + key,
                    "utility_per_query",
                    counts["utility"] / 112,
                    resources=resource,
                    decisions=decisions,
                )
