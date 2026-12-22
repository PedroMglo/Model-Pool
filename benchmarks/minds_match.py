"""Identify the source transcript of a spoken request with missing distractors."""

import asyncio
import fcntl
import hashlib
import os
import sys
import time
from contextlib import asynccontextmanager
from unittest.mock import patch

import bitext
import minds_audio as speech
from check import HERE, LOCK, digest, require, server
from context_migration import seal
from horizon_trial import save
from minds_audio import SIZES, WORK, read
from transcript_trial import BUDGET, COUNTER, predict
from transcript_trial import PLAN as PRIOR

from examples.phrase_check import phrase_check

PLAN = HERE / "minds-match-plan.json"
FOLDER = WORK / "matching"
STAMP = WORK / "match-seal.json"


def pin():
    require(
        digest(speech.PLAN)
        == "d5f67413e8899da4a0f036be1825e6ad7ba643537c8f618bb532eaaf794fd43d"
        and speech.pin() == read(speech.PLAN),
        "Audio drift",
    )
    prior = read(PRIOR)
    require(
        digest(PRIOR)
        == "731374ff73174cbef6128261398f18e49da64036e21ea80a437e3c687de54778"
        and all(digest(HERE / k) == v for k, v in prior["programs"].items()),
        "Prior methods",
    )
    with bitext.store(bitext.ENCODERS):
        for name in bitext.ENCODERS:
            provider = bitext.verify_artifacts(name)
            require(
                provider["status"] == "ok"
                and provider["revision"] == bitext.PINS[name],
                "Encoder",
            )
        engine = bitext.fingerprint()
        # Consumer identity contributes to the fingerprint. Compare the old
        # configuration in memory only, before creating any server or grant.
        with patch.dict(os.environ, MODEL_POOL_CONSUMER="transcript-review"):
            require(bitext.fingerprint() == prior["engine"], "Encoder environment")
    return {
        "protocol": LOCK,
        "audio": digest(speech.PLAN),
        "prior": digest(PRIOR),
        "engine": engine,
        "wheel": prior["wheel"],
        "policy": BUDGET,
        "arms": prior["arms"] + ["phrase"],
        "programs": {
            k: digest(HERE / k)
            for k in (
                "minds_match.py",
                "../examples/phrase_check.py",
                "transcript_score.py",
            )
        },
        "candidate": "phrase",
        "team": "review",
        "scope": "Diagnostic transfer on previously used locales, new spoken input. Two query folds per locale. Every comparison uses the same archived speech calls and lists. Count missing speech as withheld, preserving denominators. No speaker independence or official v1 score. No promotion.",
        "cases": read(speech.PLAN)["transfer"],
        "cost": "Shared speech cost per language charged once per complete replay of one condition. Incremental matching sums serial analyze times and applicable native work. No preview, server startup, grant, file, storage or audit costs. Max 120 seconds and 36 steps per matching batch, including both encoders and native checks. Independent phrase timing includes extraction.",
    }


def speech_rows():
    stamp = read(speech.STAMP)
    require(
        stamp["plan"] == digest(speech.PLAN) and len(stamp["predictions"]) == 224,
        "Speech seal",
    )
    rows = {}
    for key, raw in speech.recordings().items():
        path = speech.location(*key)
        require(digest(path) == stamp["predictions"][path.name], "Transcript changed")
        row = read(path)
        require(
            row["identity"]
            == {
                "audio": hashlib.sha256(raw).hexdigest(),
                "plan": digest(speech.PLAN),
                "key": path.stem,
            },
            "Wave mismatch",
        )
        rows[key] = row
    return rows


def layout(locale, groups):
    require(
        len(groups) == 14
        and all(len(g) == 8 for g in groups)
        and len({i for g in groups for i in g}) == 112,
        "Sample",
    )
    for fold in (0, 1):
        a, b = 4 * fold, 4 * (1 - fold)
        left = sorted(
            (i for g in groups for i in g[a : a + 4]),
            key=lambda i: seal(["queries", locale, i]),
        )
        for mix, count in zip(COUNTER, (4, 2, 0), strict=True):
            right = sorted(
                (i for g in groups for i in g[a : a + count] + g[b + count : b + 4]),
                key=lambda i: seal(["references", locale, i]),
            )
            truth = {
                (i, j)
                for i, x in enumerate(left)
                for j, y in enumerate(right)
                if x == y
            }
            require(
                len(truth) == count * 14 and len(left) == len(right) == 56, "Pairing"
            )
            yield f"{locale[:2]}-{fold}-{mix}", left, right, truth


def cases(rows):
    for locale in SIZES:
        refs = speech.column(locale, "transcription")
        for name, query, target, truth in layout(locale, speech.sample(locale)):
            texts = [
                " ".join(
                    " ".join(s[2] for s in rows[locale, i].get("segments", [])).split()
                )
                for i in query
            ]
            kept = [k for k, t in enumerate(texts) if t]
            left = [texts[k] for k in kept]
            right = [" ".join(refs[j].split()) for j in target]
            require(
                left and all(0 < len(t) <= 4096 for col in (left, right) for t in col),
                "Bad transcript",
            )
            yield name, left, right, kept, truth


def identity(left, right, kept):
    return {
        "inputs": seal([left, right, kept]),
        "audio": digest(speech.STAMP),
        "plan": digest(PLAN),
    }


@asynccontextmanager
async def server_for_matching():
    with bitext.store(bitext.ENCODERS) as home:
        async with server() as (client, version):
            yield client, home, version


async def run():
    require(not STAMP.exists() and pin() == read(PLAN), "Match plan")
    rows = speech_rows()
    FOLDER.mkdir(exist_ok=True)
    hashes = {}
    async with server_for_matching() as (client, home, version):
        for n, (name, left, right, kept, _) in enumerate(cases(rows)):
            path = FOLDER / (name + ".json")
            if not path.exists():
                result = await predict(client, home, left, right, n % 2)
                start = time.monotonic()
                links = phrase_check(left, right)
                elapsed = time.monotonic() - start
                result["decisions"]["phrase"] = sorted(links)
                save(
                    path,
                    dict(
                        result,
                        phrase_seconds=elapsed,
                        identity=identity(left, right, kept),
                    ),
                )
            require(
                read(path)["identity"] == identity(left, right, kept), "Stale match"
            )
            hashes[name] = digest(path)
            print(n + 1, name, flush=True)
    require(len(hashes) == 12 and pin() == read(PLAN), "Inventory")
    save(
        STAMP,
        {
            "predictions": hashes,
            "plan": digest(PLAN),
            "audio": digest(speech.STAMP),
            "protocol": version,
        },
    )


if __name__ == "__main__":
    with (WORK / ".match-lease").open("a") as lease:
        fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if sys.argv[1:] == ["plan"]:
            save(PLAN, pin())
        elif sys.argv[1:] == ["run"]:
            asyncio.run(asyncio.wait_for(run(), 2400))
        else:
            raise SystemExit(2)
