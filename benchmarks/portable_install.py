"""Linux offline trial. Execute the staged runner with a trusted, external manifest digest."""

import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from contextlib import ExitStack
from pathlib import Path
from zipfile import ZipFile

KIT = Path(__file__).resolve().parent
JOB = Path("/job")
BUNDLE = Path("/packages")
MODELS = Path("/weights")


def need(value, message):
    if not value:
        raise ValueError(message)


def sha(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def checked(root, key):
    need(
        not Path(key).is_absolute() and ".." not in Path(key).parts,
        "Invalid input path",
    )
    p = root / key
    need(
        p.is_file() and p.resolve() == p and p.is_relative_to(root),
        "Invalid input path",
    )
    return p


def check_kit(kit, identity):
    lock = checked(kit, "manifest.json")
    need(sha(lock) == identity, "Manifest mismatch")
    spec = json.loads(lock.read_bytes())
    need(
        spec["format"] == 1 and spec["tests"] > 0 and spec["model_files"], "Kit schema"
    )
    entries = list(kit.rglob("*"))
    need(
        all(not p.is_symlink() and (p.is_dir() or p.is_file()) for p in entries),
        "Unsupported kit entry",
    )
    need(
        {str(p.relative_to(kit)) for p in entries if p.is_file()}
        == set(spec["files"]) | {"manifest.json"},
        "Kit inventory",
    )
    for key, expected in spec["files"].items():
        need(sha(checked(kit, key)) == expected, "Kit file mismatch")
    return spec


def dependencies(folder):
    packages = list(folder.iterdir())
    pins = (KIT / "requirements.txt").read_text().splitlines()
    need(
        len(packages) == len(pins) == 130
        and all(
            p.suffix == ".whl" and not p.is_symlink() and p.is_file() for p in packages
        ),
        "Dependency inventory",
    )
    need(
        sorted(sha(p) for p in packages) == sorted(p.split("sha256:")[1] for p in pins),
        "Dependency hash",
    )
    return [p.split()[0] for p in pins]


def check_inputs(spec):
    pins = dependencies(BUNDLE)
    for key, expected in spec["model_files"].items():
        need(sha(checked(MODELS, key)) == expected, "Model hash")
    return pins


def isolated(parent):
    need(
        Path("/proc/self/ns/net").stat().st_ino != parent
        and sorted(
            os.listdir("/sys/class/net")
            if Path("/sys/class/net").exists()
            else [
                r.split(":")[0].strip()
                for r in Path("/proc/net/dev").read_text().splitlines()[2:]
            ]
        )
        == ["lo"],
        "Network namespace",
    )
    need(
        len(Path("/proc/net/route").read_text().splitlines()) <= 1
        and all(
            r.split()[-1] == "lo"
            for r in Path("/proc/net/ipv6_route").read_text().splitlines()
        ),
        "External routes",
    )
    need(
        all(os.statvfs(path).f_flag & os.ST_RDONLY for path in (KIT, BUNDLE)),
        "Writable package inputs",
    )
    need(
        sys.prefix == "/opt/python"
        and sys.version_info[:2] == (3, 12)
        and "PYTHONPATH" not in os.environ,
        "Interpreter",
    )
    need(
        not any(
            Path(path).exists()
            for path in ("/root/.config", "/home", "/src", "/job/.git", "/run/user")
        ),
        "Unexpected host surface",
    )


class SimulatedFailure(Exception):
    """Deliberate interruption between upgrade and validation."""


def execute(identity, parent, stop):
    isolated(parent)
    spec = check_kit(KIT, identity)
    need(
        all(os.statvfs(MODELS / k).f_flag & os.ST_RDONLY for k in spec["model_files"]),
        "Writable weights",
    )
    dependencies = check_inputs(spec)
    venv = JOB / "env"
    py = venv / "bin/python"
    logs = JOB / "logs"
    logs.mkdir()
    for d in ("empty", "live", "tmp", "runtime", "home"):
        (JOB / d).mkdir(mode=0o700, exist_ok=True)
    (JOB / "live/models").symlink_to(MODELS, target_is_directory=True)

    def run(name, *args, cwd=JOB, live=False, timeout=240):
        env = os.environ.copy()
        env["MODEL_POOL_HOME"] = str(JOB / ("live" if live else "empty"))
        if live:
            env["MODEL_POOL_LIVE"] = "1"
        with (logs / (name + ".log")).open("x") as err:
            result = subprocess.run(
                args,
                cwd=cwd,
                env=env,
                stderr=err,
                stdout=subprocess.PIPE,
                text=True,
                timeout=timeout,
                check=False,
            )
        need(result.returncode == 0, "Failed stage " + name)
        return result.stdout

    run("venv", "uv", "venv", "--python", sys.executable, venv)
    install = [
        "uv",
        "pip",
        "install",
        "--python",
        py,
        "--no-index",
        "--find-links",
        BUNDLE,
        "--only-binary=:all:",
    ]
    run(
        "dependencies",
        *install,
        "--require-hashes",
        "-r",
        KIT / "requirements.txt",
        timeout=600,
    )

    def switch(name, stage):
        run(
            name + "-install",
            *install,
            "--reinstall-package",
            "model-pool-mcp",
            str(KIT / stage / spec["wheel"]) + "[full]",
        )
        run(name + "-check", "uv", "pip", "check", "--python", py)
        freeze = run(
            name + "-freeze", "uv", "pip", "freeze", "--python", py
        ).splitlines()
        need(
            [s for s in freeze if not s.startswith("model-pool-mcp ")] == dependencies,
            "Dependency drift",
        )
        return json.loads(run(name, py, "-B", KIT / "probe.py", stage))

    suite = JOB / "suite"
    shutil.copytree(KIT / "suite", suite)
    # Three data fixtures for file operations, taken only from the candidate wheel.
    dest = suite / "src/model_pool_mcp"
    dest.mkdir(parents=True)
    with ZipFile(KIT / "candidate" / spec["wheel"]) as wheel:
        for name in ("service.py", "provision.py", "catalog.json"):
            (dest / name).write_bytes(wheel.read("model_pool_mcp/" + name))
    before = switch("baseline", "baseline")
    try:
        candidate = switch("candidate", "candidate")
        if stop:
            raise SimulatedFailure("Candidate rejected during drill")
        else:
            run(
                "live",
                py,
                "-B",
                "-m",
                "unittest",
                "discover",
                "-s",
                "tests",
                "-v",
                cwd=suite,
                live=True,
                timeout=1800,
            )
            log = (logs / "live.log").read_text()
            need(
                re.search(
                    r"Ran " + str(spec["tests"]) + r" tests in [\d.]+s\s+OK\s*$", log
                ),
                "Test count or skips",
            )
    except SimulatedFailure:
        need(stop, "Unplanned interruption")
        (logs / "drill.log").write_text("Simulated rejection before live tests.\n")
    finally:
        after = switch("rollback", "baseline")
        need(before == after, "Rollback mismatch")
        (logs / "rollback.json").write_text(json.dumps(after, sort_keys=True))
    isolated(parent)
    need(
        check_kit(KIT, identity) == spec and check_inputs(spec) == dependencies,
        "Inputs changed",
    )
    return {
        "manifest": identity,
        "baseline": before,
        "candidate": candidate,
        "rollback": after,
        "mode": "rollback-drill" if stop else "full",
        "tests": 0 if stop else spec["tests"],
        "network": "new namespace, loopback only",
        "isolation": {
            "home_visible": False,
            "read_only_packages": True,
            "read_only_weights": True,
            "source_fixtures_from_wheel": 3,
        },
        "interrupted": stop,
        "dependencies": len(dependencies),
        "weights": sum(k.endswith("/manifest.json") for k in spec["model_files"]),
        "python": sys.version.split()[0],
        "uv": run("uv", "uv", "--version").strip(),
        "scope": "Relocated local Linux root, shared system tools and kernel. No checkout or host home. Empty and live stores. No claim of independent host validation.",
    }


def launch(args):
    spec = check_kit(KIT, args.digest)
    need(
        sys.version_info[:2] == (3, 12) and sys.platform == "linux",
        "Linux CPython 3.12 required",
    )
    base = Path(sys.base_prefix).resolve()
    need((base / "bin/python3.12").is_file() and base != Path("/"), "Python runtime")
    packages = args.packages.resolve(strict=True)
    models = args.models.resolve(strict=True)
    output = args.output.resolve()
    need(
        not output.exists()
        and output.parent.is_dir()
        and not any(output.is_relative_to(r) for r in (KIT, packages, models, base)),
        "Use a new private work directory",
    )
    need(shutil.disk_usage(output.parent).free >= 8 * 1024**3, "Storage reserve")
    output.mkdir(mode=0o700)
    uv = shutil.which("uv")
    need(uv, "Missing uv")
    with ExitStack() as stack:
        for folder in (KIT, packages, models, output):
            fd = os.open(folder, os.O_RDONLY | os.O_DIRECTORY)
            stack.callback(os.close, fd)
            fcntl.flock(
                fd,
                (fcntl.LOCK_EX if folder == output else fcntl.LOCK_SH) | fcntl.LOCK_NB,
            )
        dependencies(packages)
        work = Path(stack.enter_context(tempfile.TemporaryDirectory(dir=output)))
        for d in ("home", "tmp", "runtime"):
            (work / d).mkdir(mode=0o700)
        env = {
            "PATH": "/tools:/opt/python/bin:/usr/bin",
            "LANG": "C.UTF-8",
            "HOME": "/job/home",
            "TMPDIR": "/job/tmp",
            "XDG_RUNTIME_DIR": "/job/runtime",
            "XDG_CACHE_HOME": "/job/cache",
            "UV_CACHE_DIR": "/job/uv-cache",
            "UV_LINK_MODE": "clone",
            "UV_PYTHON_DOWNLOADS": "never",
            "UV_NO_CONFIG": "1",
            "UV_OFFLINE": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
            "PYTHONNOUSERSITE": "1",
            "OMP_THREAD_LIMIT": "1",
            "OPENBLAS_NUM_THREADS": "1",
            "OMP_NUM_THREADS": "1",
            "HF_HUB_OFFLINE": "1",
            "TRANSFORMERS_OFFLINE": "1",
            "HF_HUB_DISABLE_TELEMETRY": "1",
        }
        cmd = [
            "bwrap",
            "--die-with-parent",
            "--new-session",
            "--unshare-all",
            "--clearenv",
        ]
        for k, v in env.items():
            cmd += ["--setenv", k, v]
        cmd += [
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
            "--tmpfs",
            "/run",
        ]
        for item in (
            "/etc/ld.so.cache",
            "/etc/fonts",
            "/etc/alternatives",
            "/sys/devices/system/cpu",
        ):
            cmd += ["--ro-bind-try", item, item]
        for src, target in [
            (uv, "/tools/uv"),
            (base, "/opt/python"),
            (KIT, "/kit"),
            (packages, BUNDLE),
        ]:
            cmd += ["--ro-bind", src, target]
        for key in spec["model_files"]:
            cmd += ["--ro-bind", checked(models, key), MODELS / key]
        cmd += [
            "--bind",
            work,
            JOB,
            "--chdir",
            JOB,
            "/opt/python/bin/python3.12",
            "-IB",
            "/kit/runner.py",
            "inside",
            args.digest,
            str(Path("/proc/self/ns/net").stat().st_ino),
            "drill" if args.drill else "full",
        ]
        with (output / "trial.log").open("x") as log:
            try:
                trial = subprocess.run(
                    cmd,
                    stdout=subprocess.PIPE,
                    stderr=log,
                    text=True,
                    check=True,
                    timeout=3600,
                )
            finally:
                if (work / "logs").is_dir():
                    shutil.copytree(work / "logs", output / "logs")
        result = json.loads(trial.stdout)
        need(
            result["manifest"] == args.digest
            and result["rollback"] == result["baseline"]
            and result["interrupted"] is args.drill
            and result["tests"] == (0 if args.drill else spec["tests"]),
            "Returned receipt",
        )
        with (output / "result.json").open("x") as stream:
            print(json.dumps(result, sort_keys=True, indent=2), file=stream)
        print(result["mode"], result["tests"], "rollback verified")


if __name__ == "__main__":
    os.umask(0o077)
    if sys.argv[1:2] == ["inside"]:
        print(
            json.dumps(execute(sys.argv[2], int(sys.argv[3]), sys.argv[4] == "drill"))
        )
    else:
        parser = argparse.ArgumentParser(description=__doc__)
        parser.add_argument("--packages", type=Path, required=True)
        parser.add_argument("--models", type=Path, required=True)
        parser.add_argument("--output", type=Path, required=True)
        parser.add_argument("--digest", required=True)
        parser.add_argument("--drill", action="store_true")
        launch(parser.parse_args())
