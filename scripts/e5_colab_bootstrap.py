"""Temporary, wheel-only bootstrap for the reviewed Colab E5 fixture."""

import json
import platform
import subprocess
import sys
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

# Public PyPI wheel records. The native vehicle is the hosted CUDA 13 runtime.
PYPI_FILES = "https://files.pythonhosted.org/packages/"
PINNED_WHEELS = {
    (3, 12): (
        (
            "ce/8b/c48e90baf9b9389c4c709dae202938e03a01c7ffc792888bafcf60e9a6b6/onnxruntime_gpu-1.32.0-cp312-cp312-manylinux_2_28_x86_64.whl",
            "09637f3e38a1addc308dec5ef825a36eeb786e9615f45ec76aa29909df5cdd36",
        ),
        (
            "99/61/522b973ba38987b22a4a71beaed2ea6ac9fd4f687baaa2bc9a45100625e0/numpy-2.5.5-cp312-cp312-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
            "704d819265e5d1064d932968e9ee85fff2103ccc78c05b878c06943ba27b8507",
        ),
    ),
    (3, 13): (
        (
            "a9/b6/759cc7838e5640d30e365e3b8466987172526faabf1779f0bf776f566b1e/onnxruntime_gpu-1.32.0-cp313-cp313-manylinux_2_28_x86_64.whl",
            "d3cec70e7a7dcfb085e0e6458210211541a33ffbf89c6a6e4e3d6adf7262cd6d",
        ),
        (
            "40/d6/68dd5a83914bbcaf32b3165993f7955979916708cb0156d1e28231e18803/numpy-2.5.5-cp313-cp313-manylinux_2_27_x86_64.manylinux_2_28_x86_64.whl",
            "824025655df929268bfe6b47ed91a00d14209a6f760847cf150be446829e1ce4",
        ),
    ),
}
COMMON_WHEELS = (
    (
        "2e/76/932be4b50ef6ccedf9d3c6639b056a967a86258c6d9200643f01269211ca/tokenizers-0.22.2-cp39-abi3-manylinux_2_17_x86_64.manylinux2014_x86_64.whl",
        "369cc9fc8cc10cb24143873a0d95438bb8ee257bb80c71989e3ee290e8d72c67",
    ),
    (
        "e6/7f/bcc7654037a71c703a330be75a85a76b0b548c8d0edbfe092a662d268724/flatbuffers-26.12.11-py3-none-any.whl",
        "d66fbef33012bcb895eed8254f91ced8c3d5ef4ed6019ae3fe96195edd53e6b3",
    ),
    (
        "ba/7b/5504f91c9c2733f693d7759e50ede5d27119d4da7e5836c46d3b5ff81d56/packaging-26.4-py3-none-any.whl",
        "81383611a09c1bc0b08b76e0fd5829d7c6824c65b27a6aee339da133f4233ea2",
    ),
    (
        "75/4d/b7a3fe939b2401acba4492e7b19881c001cc3de7a2e500147cb7832b880c/protobuf-7.37.1-cp310-abi3-manylinux2014_x86_64.whl",
        "bd78ca54d30a0569dafd4230d20891906145c06a98343e83bf71b186fca81417",
    ),
)


BOOTSTRAP_FAILURES = {
    "e5-t4-python-platform",
    "e5-t4-wheel-install",
    "e5-t4-native-runtime",
    "e5-t4-worker-timeout",
    "e5-t4-worker-failed",
}


class BootstrapFailure(ValueError):
    """A bounded diagnostic safe to include in a provider receipt."""


def build_requirements(python_version):
    rows = PINNED_WHEELS.get(python_version)
    if rows is None:
        raise ValueError("The reviewed T4 bootstrap requires CPython 3.12 or 3.13")
    return "".join(
        f"{PYPI_FILES}{filename} --hash=sha256:{sha256}\n"
        for filename, sha256 in (*rows, *COMMON_WHEELS)
    )


def runtime_ready(pins):
    try:
        return all(version(package) == expected for package, expected in pins.items())
    except PackageNotFoundError:
        return False


def timed_run(error_code, *args, **kwargs):
    try:
        return subprocess.run(*args, **kwargs)
    except subprocess.TimeoutExpired:
        raise BootstrapFailure(error_code) from None


def bootstrap_probe(payload, pins):
    """Run from a private temporary directory on the same assigned T4."""
    import os

    started = perf_counter()
    python_version = sys.version_info[:2]
    if (
        platform.system() != "Linux"
        or platform.machine() != "x86_64"
        or python_version not in PINNED_WHEELS
    ):
        raise BootstrapFailure("e5-t4-python-platform")
    requirements = build_requirements(python_version)
    with TemporaryDirectory(prefix="model-pool-e5-runtime-") as directory:
        work = Path(directory)
        vendor = work / "vendor"
        env = {**os.environ, "PYTHONDONTWRITEBYTECODE": "1"}
        env.pop("PYTHONPATH", None)
        if not runtime_ready(pins):
            lock = work / "requirements.txt"
            lock.write_text(requirements)
            installed = timed_run(
                "e5-t4-wheel-install",
                [
                    sys.executable,
                    "-m",
                    "pip",
                    "--isolated",
                    "--disable-pip-version-check",
                    "install",
                    "--no-index",
                    "--no-deps",
                    "--only-binary=:all:",
                    "--require-hashes",
                    "--timeout",
                    "8",
                    "--retries",
                    "1",
                    "--target",
                    str(vendor),
                    "-r",
                    str(lock),
                ],
                capture_output=True,
                timeout=45,
            )
            if installed.returncode:
                raise BootstrapFailure("e5-t4-wheel-install")
            env["PYTHONPATH"] = str(vendor)
        script = work / "probe.py"
        script.write_text(
            "from contextlib import redirect_stdout\n"
            "from io import StringIO\n"
            "import onnxruntime\n"
            "with redirect_stdout(StringIO()):\n"
            "    onnxruntime.preload_dlls(msvc=False)\n" + payload
        )
        bootstrap_seconds = perf_counter() - started
        worker = timed_run(
            "e5-t4-worker-timeout",
            [sys.executable, "-B", str(script)],
            text=True,
            capture_output=True,
            env=env,
            timeout=max(1, 72 - bootstrap_seconds),
        )
        if worker.returncode:
            is_runtime_error = any(
                text in worker.stderr
                for text in (
                    "CUDA libraries cannot load",
                    "runtime lacks the reviewed E5 CUDA dependencies",
                    "ImportError:",
                    "ModuleNotFoundError:",
                )
            )
            raise BootstrapFailure(
                "e5-t4-native-runtime" if is_runtime_error else "e5-t4-worker-failed"
            )
        try:
            report = json.loads(worker.stdout)
        except ValueError:
            raise BootstrapFailure("e5-t4-worker-failed") from None
        report["bootstrap_ms"] = bootstrap_seconds * 1000
        report["pipeline_ms"] += report["bootstrap_ms"]
        return report


def bootstrap_result(payload, pins, fixture_id):
    try:
        return bootstrap_probe(payload, pins)
    except BootstrapFailure as error:
        return {"fixture": fixture_id, "failure": str(error)}
