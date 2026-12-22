"""Paired MCP trials inside a root with no account database. No user names in receipts."""

import asyncio
import fcntl
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path
from zipfile import ZipFile

from check import HERE, call, digest, require, server

BASE = HERE.parent / "artifacts/benchmarks/v1"
SAMPLES = {
    "en": "Ana works at Acme in Lisbon.",
    "pt": "Ana trabalha na Acme em Lisboa.",
}


def launch(tag, configured):
    from offline_trial import WHEEL

    require(tag in ("linproof", "workeruid"), "Unknown version")
    env = BASE / tag / "full/env"
    runtime = Path(os.readlink(env / "bin/python3.12")).parent.parent
    weights = HERE.parent / "artifacts/store/models"
    packages = BASE / "naturalview/full/lib/python3.12/site-packages"
    wheel = BASE / tag / "1/dist" / WHEEL
    with tempfile.TemporaryDirectory(dir=BASE) as folder:
        cmd = [
            "bwrap",
            "--unshare-all",
            "--new-session",
            "--die-with-parent",
            "--clearenv",
            "--ro-bind",
            "/usr",
            "/usr",
            "--symlink",
            "usr/bin",
            "/bin",
            "--symlink",
            "usr/lib",
            "/lib",
            "--symlink",
            "usr/lib64",
            "/lib64",
            "--dev",
            "/dev",
            "--proc",
            "/proc",
            "--tmpfs",
            "/tmp",
            "--bind",
            folder,
            "/job",
            "--chdir",
            "/job",
        ]
        for src, target in [
            (runtime.resolve(strict=True), runtime),
            (packages, packages),
            (env, "/env"),
            (wheel, "/package.whl"),
            (Path(__file__).resolve(), "/trial.py"),
            (HERE / "check.py", "/check.py"),
        ]:
            cmd += ["--ro-bind", src, target]
        for name in ("gliner-multi", "gliner-backbone"):
            cmd += [
                "--ro-bind",
                (weights / name).resolve(strict=True),
                "/job/live/models/" + name,
            ]
        variables = {
            "PATH": "/env/bin:/usr/bin",
            "LANG": "C.UTF-8",
            "HOME": "/job",
            "TMPDIR": "/job",
            "MODEL_POOL_HOME": "/job/live",
            "OMP_THREAD_LIMIT": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
        }
        if configured:
            variables["USER"] = str(os.getuid())
        for key, value in variables.items():
            cmd += ["--setenv", key, value]
        cmd += ["/env/bin/python", "-B", "/trial.py", "inside", str(int(configured))]
        out = json.loads(subprocess.check_output(cmd, text=True, timeout=420))
        require(
            out["wheel"] == digest(wheel) and out["numeric"] is configured,
            "Worker identity",
        )
        return out


async def run(configured):
    import model_pool_mcp
    from model_pool_mcp.qualification import seal

    require(
        not Path("/etc/passwd").exists()
        and not any(os.getenv(k) for k in ("USERNAME", "LOGNAME", "LNAME"))
        and os.getenv("USER") == (str(os.getuid()) if configured else None),
        "Environment",
    )
    require(
        [
            line.partition(":")[0].strip()
            for line in Path("/proc/net/dev").read_text().splitlines()[2:]
        ]
        == ["lo"],
        "Network",
    )
    package = Path(model_pool_mcp.__file__).parent
    wheel = Path("/package.whl")
    with ZipFile(wheel) as archive:
        files = {
            p.split("/", 1)[1]
            for p in archive.namelist()
            if p.startswith("model_pool_mcp/") and p.endswith((".py", ".json"))
        }
        require(
            len(files) == 56
            and files
            == {p.name for p in package.iterdir() if p.suffix in (".py", ".json")}
            and all(
                (package / f).read_bytes() == archive.read("model_pool_mcp/" + f)
                for f in files
            ),
            "Package",
        )
    outcomes = {}
    async with server() as (session, version):
        for lang, text in SAMPLES.items():
            q = {
                "capabilities": ["extract_entities"],
                "language": lang,
                "inputs": {
                    "text": text,
                    "labels": ["person", "organization", "location"],
                },
                "policy": {
                    "max_steps": 1,
                    "max_threads": 1,
                    "max_seconds": 90,
                    "max_mib": 16384,
                    "include_intermediate": True,
                },
            }
            out = await call(session, "analyze", {"request": q})
            ex = out["execution"]
            require(
                ex["steps_used"] == 1
                and ex["generative_calls"] == 0
                and ex["elapsed_ms"] <= 91000,
                "Budget",
            )
            if out["status"] == "ok":
                result = out["result"]
                source, proof = out["evidence"]
                require(
                    source["capability"] == "text"
                    and source["depends_on"] == []
                    and source["id"] != proof["id"]
                    and proof["depends_on"] == [source["id"]]
                    and out["result_evidence"]["entities"]
                    == [source["id"], proof["id"]],
                    "Entity evidence chain",
                )
                require(
                    proof["capability"] == "extract_entities"
                    and proof["value"] == result
                    and ex["models_loaded"] == 1
                    and proof["provenance"]["model"] == "gliner-multi"
                    and 0 < ex["peak_tree_rss_kib"] <= 16384 * 1024,
                    "Evidence",
                )
                entities = result["entities"]
                require(
                    any(e["text"] == "Ana" and e["label"] == "person" for e in entities)
                    and all(text[e["start"] : e["end"]] == e["text"] for e in entities),
                    "Entity positions",
                )
                outcomes[lang] = {
                    "status": "ok",
                    "count": len(entities),
                    "digest": seal(entities),
                    "revision": proof["provenance"]["revision"],
                }
            else:
                require(
                    out["status"] == "error"
                    and out["error"]["code"] == "inference_failure"
                    and out["error"]["message"] == "KeyError"
                    and not any(
                        out.get(k) for k in ("operations", "evidence", "result")
                    ),
                    f"Unexpected failure {out.get('error')} {out.get('status')}",
                )
                outcomes[lang] = {"status": "error", "code": "inference_failure"}
    require(
        os.getenv("USER") == (str(os.getuid()) if configured else None),
        "Caller identity changed",
    )
    return {
        "wheel": digest(wheel),
        "protocol": version,
        "numeric": configured,
        "outcomes": outcomes,
    }


if __name__ == "__main__":
    if sys.argv[1:2] == ["inside"]:
        print(json.dumps(asyncio.run(run(bool(int(sys.argv[2]))))))
    else:
        with (BASE / "portable-linproof/.uid-lease").open("a") as lease:
            fcntl.flock(lease, fcntl.LOCK_EX | fcntl.LOCK_NB)
            reports = {}
            for tag, configured in [
                ("linproof", False),
                ("workeruid", False),
                ("workeruid", True),
                ("linproof", True),
            ]:
                reports[tag + ("-numeric" if configured else "-anonymous")] = launch(
                    tag, configured
                )
            print(
                json.dumps(
                    {"adapter": digest(Path(__file__)), "results": reports},
                    sort_keys=True,
                    indent=2,
                )
            )
