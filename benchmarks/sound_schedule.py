"""An offline, resource-bounded review consumer on locally installed MP3 assets."""

import asyncio
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from squad_context import read

from examples.bounded_client import LocalPool
from examples.sound_review import LIMITS, PADDING, Review
from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

WORK = HERE.parent / "artifacts/benchmarks/v1"
ROOT = WORK / "review-audio"
PLAN = HERE / "sound-schedule-plan.json"
REPORT = HERE / "results/sound-schedule.json"
HOME = Path("/usr/share/code/resources/app/out/vs")
GROUPS = {
    "signals": ("platform/accessibilitySignal/browser/media", 32, 8),
    "voices": ("workbench/contrib/agentsVoice/browser/media", 12, 12),
}
SCENARIOS = [[1, 1], [25, 2], [40, 4], [60, 4], [75, 6]]
VERSION = "stdio-start"


def inventory():
    raw = subprocess.check_output(
        [
            "rpm",
            "-q",
            "--qf",
            "[%{FILENAMES}\t%{FILEDIGESTS}\t%{FILEUSERNAME}\n]",
            "code",
        ],
        text=True,
        timeout=10,
    )
    manifest = dict(row.split("\t", 1) for row in raw.splitlines())
    batches = {}
    for group, (directory, n, width) in GROUPS.items():
        paths = sorted((HOME / directory).glob("*.mp3"))
        require(len(paths) == n, "Source count")
        for p in paths:
            require(
                p.resolve(strict=True) == p
                and p.is_file()
                and 0 < p.stat().st_size <= 1024**2
                and manifest[str(p)] == digest(p) + "\troot",
                "RPM source",
            )
        paths.sort(key=lambda p: seal([digest(p), p.name]))
        for i in range(0, n, width):
            batches[f"{group}-{i // width}"] = paths[i : i + width]
    return batches


def priorities(files):
    return [1 + int(seal(["priority", digest(p)])[:8], 16) % 10 for p in files]


def plan():
    verify()
    builds = read(HERE / f"results/offline-{VERSION}.json")
    package = builds["installation"]["candidate"]["wheel"]
    count = check_install(
        WORK / f"rebuilt-{VERSION}/model_pool_mcp-0.5.1-py3-none-any.whl", package
    )
    batches = inventory()
    return {
        "protocol": LOCK,
        "network": network(),
        "wheel": package,
        "files": count,
        "engine": fingerprint(),
        "delivery": digest(HERE / f"results/delivery-{VERSION}.json"),
        "sources": subprocess.check_output(
            [
                "rpm",
                "-q",
                "--qf",
                "%{NAME} %{VERSION}-%{RELEASE} %{LICENSE}\n",
                "code",
                "python3-mutagen",
            ],
            timeout=10,
            text=True,
        ).splitlines(),
        "helpers": {
            k: digest(HERE.parent / k)
            for k in [
                "examples/bounded_client.py",
                "examples/sound_review.py",
                "examples/review_budget.py",
                "benchmarks/sound_schedule.py",
                "benchmarks/sound_schedule_score.py",
                "benchmarks/context_migration.py",
                "benchmarks/observation/sitecustomize.py",
                "benchmarks/check.py",
                "benchmarks/disconnected_trial.py",
                "benchmarks/horizon_trial.py",
                "benchmarks/squad_context.py",
            ]
        },
        "groups": {
            k: {
                "items": len(v),
                "manifest": seal([digest(p) for p in v]),
                "priorities": priorities(v),
            }
            for k, v in batches.items()
        },
        "distinct": len({digest(p) for files in batches.values() for p in files}),
        "scenarios": SCENARIOS,
        "policy": LIMITS,
        "padding": PADDING,
        "seconds": 240,
        "design": "All 44 local MP3 resources in two directories, no playback, download, redistribution, or transcription. Fixed simulated priorities 1 to 10 from file fingerprints. Four batches of eight signals and one of twelve voice samples. Measure once, reuse across five scenarios. Earlier rehearsal only on WAV files from another package.",
        "target": "Each time cost is the duration rounded up to 100 ms plus one tick. Budget is the specified whole percent of total cost rounded down. Enforce the item limit. Abstain on no feasible nonempty set. Verify critical integer sum and selection via the MCP and exhaustively recount all subsets. Compare fixed priority and priority per tick under identical constraints. Separately compare MP3 rate and channels exactly and estimated duration within 100 ms with Mutagen. Check selected total independent duration against the actual budget. Do not rank correctness on repeated variants as independent evidence.",
    }


class Observed(LocalPool):
    def __init__(self):
        super().__init__()
        self._env["MODEL_POOL_TEST_EVENTS"] = str(ROOT / "events")
        self._env["PYTHONPATH"] = str(HERE / "observation")
        self.times = []

    async def call(self, name, **args):
        start = time.monotonic()
        out = await super().call(name, **args)
        self.times.append(time.monotonic() - start)
        return out


async def run():
    pin = read(PLAN)
    require(pin == plan() and not (ROOT / "events").exists(), "Plan or repeated run")
    start = time.monotonic()
    issued = set()

    def issue(path, ttl):
        lease = grant(path, ttl)
        issued.add(lease["file_ref"])
        return lease

    def release(token):
        require(revoke(token)["status"] == "revoked", "Revocation")
        issued.remove(token)

    rows = {}
    async with asyncio.timeout(pin["seconds"]), Observed() as pool:
        for name, paths in inventory().items():
            review = Review(pool, issue, release)
            clips = await review.measure(paths)
            jobs = [
                await review.choose(clips, priorities(paths), percent, slots)
                for percent, slots in SCENARIOS
            ]
            rows[name] = {"clips": clips, "jobs": jobs, "trace": review.trace}
            require(not issued, "Pending grants")
    labels = Counter((ROOT / "events").read_text().splitlines())
    require(
        pool.sessions == 1
        and pool.last_cleanup == "exited"
        and not pool.revocation_failed
        and set(labels) == {"started", "worker", "server"}
        and labels["server"] == 1
        and labels["started"] == labels["worker"] + 1
        and len(pool.times) == 188
        and plan() == pin,
        "Process audit",
    )
    save(
        ROOT / "predictions.json",
        {
            "plan": digest(PLAN),
            "groups": rows,
            "times": pool.times,
            "events": labels,
            "seconds": time.monotonic() - start,
        },
    )
    save(
        ROOT / "predictions.seal",
        {
            "predictions": digest(ROOT / "predictions.json"),
            "events": digest(ROOT / "events"),
        },
    )


if __name__ == "__main__":
    if sys.argv[1:] == ["pin"]:
        save(PLAN, plan())
    elif sys.argv[1:] == ["run"]:
        asyncio.run(run())
    else:
        raise SystemExit("Expected pin or run")
