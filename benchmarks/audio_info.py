"""Read-only, bilingual media information over installed public sound packages."""

import asyncio
import json
import os
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from horizon_trial import save
from isolation_probe import connect
from squad_context import read

from model_pool_mcp.policy import fingerprint
from model_pool_mcp.qualification import seal
from model_pool_mcp.references import grant, revoke

SOUNDS = Path("/usr/share/sounds")
ROOT = HERE.parent / "artifacts/benchmarks/v1/audioinfo"
PLAN = HERE / "audio-info-plan.json"
REPORT = HERE / "results/audio-info.json"
POLICY = {
    "max_mib": 1024,
    "max_steps": 1,
    "max_seconds": 20,
    "max_threads": 1,
    "exclude": ["transcribe"],
}
VERSIONS = {"before": "transfergate", "after": "audioinfo"}
PROMPTS = {
    "pt": [
        "Qual a duração e os metadados? Sem transcrever.",
        "Indica a frequência de amostragem e o número de canais.",
        "Quanto tempo dura? Qual é o codec, a taxa de amostragem e quantos canais de áudio tem?",
    ],
    "en": [
        "Give the duration and metadata without transcription.",
        "What is the sample rate and how many audio channels are there?",
        "How long is this recording? Report the codec, sampling frequency and channel count.",
    ],
}
VOLUMES = {
    "alsa-utils": 9,
    "speech-dispatcher": 34,
    "sound-theme-freedesktop": 27,
    "yaru-sound-theme": 19,
    "gnome-clocks": 21,
    "gnome-control-center": 4,
}


def inventory():
    files = sorted(
        p
        for p in SOUNDS.rglob("*")
        if not p.is_symlink() and p.is_file() and p.suffix in (".wav", ".ogg", ".oga")
    )
    require(
        len(files) == sum(VOLUMES.values())
        and all(
            p.resolve() == p and 0 < p.stat().st_size <= 4 * 1024**2 for p in files
        ),
        "Public sound inventory",
    )
    metadata = subprocess.check_output(
        [
            "rpm",
            "-q",
            "--qf",
            "[%{FILENAMES}\t%{FILEDIGESTS}\t%{FILEUSERNAME}\t%{=NAME}\t%{=VERSION}-%{=RELEASE}\t%{=LICENSE}\n]",
            *VOLUMES,
        ],
        text=True,
        timeout=10,
    )
    packages = {}
    inputs = {}
    manifest = dict(line.split("\t", 1) for line in metadata.splitlines())
    for path in files:
        expected, owner, name, version, license = manifest[str(path)].split("\t")
        require(owner == "root" and digest(path) == expected, "Unverified package data")
        info = {"release": version, "license": license}
        require(packages.setdefault(name, info) == info, "Package drift")
        inputs[path] = (name, digest(path))
    require(
        Counter(k for k, _ in inputs.values()) == VOLUMES
        and len({h for _, h in inputs.values()}) == 109,
        "Sources",
    )
    items = sorted(inputs, key=lambda p: seal([inputs[p], p.name]))
    return items, inputs, packages


def plan():
    verify()
    items, inputs, packages = inventory()
    return {
        "protocol": LOCK,
        "network": network(),
        "packages": packages,
        "counts": VOLUMES,
        "distinct": 109,
        "ordered_inputs": seal([[inputs[p], p.suffix] for p in items]),
        "groups": {
            k: seal([inputs[p][1] for p in items if inputs[p][0] == k])
            for k in packages
        },
        "wheels": {
            k: read(HERE / f"results/offline-{v}.json")["installation"]["candidate"][
                "wheel"
            ]
            for k, v in VERSIONS.items()
        },
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "audio_info.py",
                "audio_info_score.py",
                "context_migration.py",
                "check.py",
                "disconnected_trial.py",
                "horizon_trial.py",
                "squad_context.py",
                "isolation_probe.py",
                "observation/sitecustomize.py",
            )
        },
        "policy": POLICY,
        "prompts": PROMPTS,
        "seconds": 600,
        "hardware": seal(
            [
                next(
                    s
                    for s in Path("/proc/cpuinfo").read_text().splitlines()
                    if s.startswith("model name")
                ),
                Path("/proc/meminfo").read_text().splitlines()[0],
                sorted(os.sched_getaffinity(0)),
            ]
        ),
        "design": "114 packaged audio files including repeated contents, every file in both languages through MCP ask on both wheels. Preview then execute with the same one-step policy. First per package also via diagnostic CLI ask. Structured MCP controls on the new wheel. Revoke each grant then require refusal. Deny media_info on one file per package. Seal outputs before the independent WAV and Ogg Vorbis recount.",
        "criterion": "Exact codec, channels and sample rate and duration within 1 microsecond of sample count divided by rate. Count missing fields, errors and clarifications as unsuccessful. Require correct language and goal selection, one traced media_info step, no loads, generation, downloads or paths. Diagnostic only. One example of each of two formats examined during development.",
    }


def extract(out, lang, goals):
    usage = out["execution"]
    require(
        usage["models_loaded"] == usage["generative_calls"] == 0
        and usage["steps"] in ([], ["media_info"])
        and usage["steps_used"] == len(usage["steps"]),
        "Forbidden work",
    )
    if out["status"] != "ok":
        require(not out.get("result"), "Partial result")
        return {"error": out.get("error", {}).get("code", out["status"])}
    result = out["result"]
    data = result["metadata"] if len(goals) > 1 else result
    if len(goals) > 1:
        require(
            result["duration"]["duration_seconds"] == data["duration_seconds"],
            "Duration conflict",
        )
    (e,) = out["evidence"]
    (op,) = out["operations"]
    require(
        e["id"] == op["evidence_id"]
        and op["capability"] == e["capability"] == "media_info"
        and e["source"] == 0
        and not e["depends_on"]
        and e["provenance"]["engine"] == "pyav"
        and e["provenance"]["packages"]["av"] == "18.1.1"
        and out["result_evidence"] == {k: [e["id"]] for k in goals}
        and usage["steps"] == ["media_info"]
        and 0 < usage["peak_tree_rss_kib"] <= 1024 * POLICY["max_mib"],
        "Trace",
    )
    if lang:
        require(
            out["plan"]["language"] == lang and out["plan"]["steps"] == goals, "Route"
        )
    return {"streams": data["streams"], "duration_seconds": data["duration_seconds"]}


def cli(path, prompt):
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "model_pool_mcp.cli",
            "ask",
            prompt,
            "--file",
            path,
            "--diagnostic",
            "--policy",
            json.dumps(POLICY),
        ],
        check=False,
        capture_output=True,
        timeout=30,
    )
    require(not proc.stderr and str(path).encode() not in proc.stdout, "CLI disclosure")
    return json.loads(proc.stdout)


async def probe(client, path, i, edge, after):
    token = grant(path)["file_ref"]
    args = {"file_ref": token, "policy": POLICY}
    rows = {}
    j = i % 3
    goals = ["metadata"] if j == 1 else ["duration", "metadata"]
    try:
        for lang in ["en", "pt"] if i % 2 else ["pt", "en"]:
            prompt = PROMPTS[lang][j]
            req = {**args, "instruction": prompt, "presentation": "diagnostic"}
            preview = await client.tool("ask", **req, preview=True)
            require(
                preview["execution"]["steps_used"]
                == preview["execution"]["models_loaded"]
                == 0,
                "Preview",
            )
            t = time.monotonic()
            out = await client.tool("ask", **req)
            elapsed = time.monotonic() - t
            require(
                elapsed <= POLICY["max_seconds"]
                and token not in json.dumps([preview, out]),
                "Deadline or grant disclosure",
            )
            answer = extract(out, lang, goals)
            if "error" not in answer:
                require(
                    preview["status"] == "preview"
                    and preview["plan"]["steps"] == goals,
                    "Preview mismatch",
                )
            if edge:
                alt = await asyncio.to_thread(cli, path, prompt)
                require(
                    extract(alt, lang, goals) == answer
                    and alt["answer"] == out["answer"],
                    "CLI parity",
                )
            rows[lang] = {
                "seconds": elapsed,
                "peak": out["execution"].get("peak_tree_rss_kib", 0),
                "answer": answer,
                "preview": preview["status"],
                "display": out.get("answer", "") if "error" not in answer else None,
            }
        if after:
            control = await client.tool(
                "analyze",
                request={**args, "capabilities": ["media_info"], "inputs": {}},
            )
            rows["structured"] = extract(control, None, ["metadata"])
        if edge:
            denied = await client.tool(
                "ask",
                **{
                    **req,
                    "policy": {**POLICY, "exclude": ["transcribe", "media_info"]},
                },
            )
            require(
                denied["status"] != "ok"
                and not denied.get("result")
                and not denied["execution"]["steps"],
                "Denied operation",
            )
    finally:
        revoke(token)
    stale = await client.tool("ask", **req)
    require(
        stale["error"]["code"] == "invalid_reference"
        and not stale["execution"]["steps"],
        "Revocation",
    )
    return rows


async def run(arm):
    start = time.monotonic()
    pin = read(PLAN)
    require(pin == plan(), "Study drift")
    wheel = (
        ROOT.parent / f"rebuilt-{VERSIONS[arm]}/model_pool_mcp-0.5.1-py3-none-any.whl"
    )
    check_install(wheel, pin["wheels"][arm])
    items, inputs, _ = inventory()
    events = ROOT / (arm + ".events")
    require(not events.exists(), "Repeated arm")
    private = [str(SOUNDS), str(HERE.parent), *(p.name for p in items)]
    seen = set()
    rows = []
    settings = {
        "MODEL_POOL_TEST_EVENTS": str(events),
        "PYTHONPATH": str(HERE / "observation"),
    }
    async with connect(settings, private) as client:
        for i, path in enumerate(items):
            owner, _ = inputs[path]
            rows.append(await probe(client, path, i, owner not in seen, arm == "after"))
            seen.add(owner)
    counts = Counter(events.read_text().splitlines())
    elapsed = time.monotonic() - start
    require(
        set(counts) == {"server", "started", "worker"}
        and counts["server"] == 1
        and counts["started"] == 1 + counts["worker"]
        and elapsed <= pin["seconds"]
        and plan() == pin,
        "Process audit",
    )
    raw = ROOT / (arm + ".json")
    save(
        raw,
        {
            "plan": digest(PLAN),
            "engine": fingerprint(),
            "arm": arm,
            "events": dict(counts),
            "seconds": elapsed,
            "rows": rows,
        },
    )
    save(ROOT / (arm + ".seal"), {"sha256": digest(raw), "events": digest(events)})


if __name__ == "__main__":
    action = sys.argv[1:]
    if action == ["pin"]:
        save(PLAN, plan())
    elif len(action) == 1 and action[0] in VERSIONS:
        asyncio.run(run(action[0]))
    else:
        raise SystemExit("Expected pin, before or after")
