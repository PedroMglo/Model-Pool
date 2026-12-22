"""Replay the private MP3 plan using decoder compatibility and public format names."""

import asyncio
import sys
import time
from collections import Counter
from pathlib import Path

import sound_schedule as study
from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from sound_schedule_score import reference
from squad_context import read

from examples.bounded_client import LocalPool
from examples.sound_review import LIMITS, Review
from model_pool_mcp.references import grant, revoke

ROOT = study.WORK / "codecname"
REPORT = HERE / "results/codec-replay.json"
PROMPTS = {"pt": "Qual é o codec?", "en": "What is the codec?"}


class FormatClient(LocalPool):
    def __init__(self, events):
        super().__init__()
        self._env.update(
            PYTHONPATH=str(HERE / "observation"), MODEL_POOL_TEST_EVENTS=str(events)
        )
        self.verified = 0

    async def call(self, name, **args):
        out = await super().call(name, **args)
        if name != "analyze" or args["request"]["capabilities"] != ["media_info"]:
            return out
        (stream,) = out["result"]["streams"]
        require(
            stream["codec"] == "mp3float" and stream["canonical_codec"] == "mp3",
            "Decoder or canonical name",
        )
        for lang, text in PROMPTS.items():
            reply = await super().call(
                "ask",
                instruction=text,
                presentation="diagnostic",
                policy=args["request"]["policy"],
                file_ref=args["request"]["file_ref"],
            )
            usage = reply["execution"]
            require(
                reply["status"] == "ok"
                and reply["result"] == out["result"]
                and reply["plan"]["language"] == lang
                and reply["plan"]["steps"] == ["metadata"]
                and usage["models_loaded"] == usage["generative_calls"] == 0
                and usage["steps"] == ["media_info"]
                and reply["result_evidence"]
                == {"metadata": [reply["evidence"][0]["id"]]}
                and " · mp3 · " in reply["answer"]
                and "mp3float" not in reply["answer"],
                "Presentation",
            )
        self.verified += 1
        return out


async def run():
    verify()
    isolation = network()
    wheel = study.WORK / "rebuilt-codecname/model_pool_mcp-0.5.1-py3-none-any.whl"
    record = read(HERE / "results/offline-codecname.json")
    check_install(wheel, record["installation"]["candidate"]["wheel"])
    pin = read(study.PLAN)
    source = study.ROOT / "predictions.json"
    previous = read(study.REPORT)
    require(
        previous["plan"] == digest(study.PLAN)
        and previous["predictions"] == digest(source)
        and all(digest(HERE.parent / k) == v for k, v in pin["helpers"].items())
        and pin["policy"] == LIMITS,
        "Base evidence",
    )
    old = read(source)["groups"]
    output = {}
    events = ROOT / "codec.events"
    require(not events.exists(), "Repeated launch")
    start = time.monotonic()
    async with asyncio.timeout(pin["seconds"]), FormatClient(events) as pool:
        for name, paths in study.inventory().items():
            review = Review(pool, grant, revoke)
            require(
                study.seal([digest(p) for p in paths])
                == pin["groups"][name]["manifest"],
                "Inputs",
            )
            clips = await review.measure(paths)
            require(clips == old[name]["clips"], "Raw metadata changed")
            jobs = [
                await review.choose(clips, study.priorities(paths), percent, slots)
                for percent, slots in pin["scenarios"]
            ]
            require(jobs == old[name]["jobs"], "Selection changed")
            diffs = []
            for clip, (hz, channels, seconds) in zip(
                clips, reference(paths), strict=True
            ):
                require(
                    clip["channels"] == channels and clip["rate"] == hz, "Audio header"
                )
                diffs.append(abs(clip["seconds"] - seconds))
            require(max(diffs) <= 0.1, "Duration")
            output[name] = {
                "headers": len(diffs),
                "max_difference_ms": max(diffs) * 1000,
                "same_plans": len(jobs),
            }
    labels = Counter(events.read_text().splitlines())
    require(
        pool.sessions == 1
        and pool.verified == 44
        and pool.last_cleanup == "exited"
        and not pool.revocation_failed
        and labels == {"started": 158, "worker": 157, "server": 1},
        "Events",
    )
    return {
        "protocol": LOCK,
        "adapter": digest(Path(__file__)),
        "previous": digest(study.REPORT),
        "wheel": digest(wheel),
        "network": isolation,
        "seconds": time.monotonic() - start,
        "prompts": PROMPTS,
        "groups": output,
        "events": labels,
        "raw_codec": "mp3float",
        "canonical_codec": "mp3",
        "scope": "Post-fix replay of the same files. Original codec retained. One structured and two natural language header calls per clip. No independent quality estimate.",
    }


if __name__ == "__main__":
    if sys.argv[1:] != ["run"]:
        raise SystemExit("Expected run")
    save(REPORT, asyncio.run(run()))
