"""Read-only admission evidence for the single local CUDA device."""

import csv
import re
import subprocess

from .contracts import Contract, Count, Slug, Target


class CudaDevice(Contract):
    hardware: Slug
    driver_version: Slug
    free_mib: Count
    busy: bool

    @property
    def target(self):
        return Target(
            provider_id="local",
            plan_id="host",
            resource_id="cuda",
            device_kind="gpu",
            hardware=self.hardware,
        )


def probe_cuda():
    fields = subprocess.run(
        [
            "nvidia-smi",
            "--query-gpu=name,driver_version,memory.free",
            "--format=csv,noheader,nounits",
        ],
        check=True,
        capture_output=True,
        text=True,
        timeout=3,
    )
    (row,) = csv.reader(fields.stdout.splitlines(), skipinitialspace=True)
    name, driver, free_mib = row
    applications = subprocess.run(
        ["nvidia-smi", "--query-compute-apps=used_gpu_memory", "--format=csv,noheader"],
        check=True,
        capture_output=True,
        text=True,
        timeout=3,
    )
    return CudaDevice(
        hardware=re.sub(r"[^a-z0-9._-]+", "-", name.lower()).strip("-"),
        driver_version=driver,
        free_mib=int(free_mib),
        busy=bool(applications.stdout.strip()),
    )


def cuda_worker_released(pid):
    """Check that the already reaped worker PID has no CUDA compute context."""
    try:
        applications = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid", "--format=csv,noheader,nounits"],
            check=True,
            capture_output=True,
            text=True,
            timeout=3,
        )
        return pid not in {int(row) for row in applications.stdout.splitlines()}
    except (OSError, subprocess.SubprocessError, ValueError):
        return False
