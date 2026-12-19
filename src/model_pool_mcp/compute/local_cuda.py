"""Read-only admission evidence for the single local CUDA device."""

import csv
import re
import subprocess
from pathlib import Path
from typing import cast, get_args

from .contracts import Contract, Count, DeviceRuntimeStatus, Slug, Target

PCI_DEVICES = Path("/sys/bus/pci/devices")
RUNTIME_STATUS = frozenset(get_args(DeviceRuntimeStatus))
UNQUALIFIED_RUNTIME_STATES = frozenset(("suspended", "suspending", "resuming", "error"))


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


def cuda_runtime_status(pci_devices: Path = PCI_DEVICES) -> DeviceRuntimeStatus:
    """Read kernel state without opening a device or querying its driver."""
    try:
        devices = [
            path
            for path in pci_devices.iterdir()
            if (path / "vendor").read_text().strip() == "0x10de"
            and int((path / "class").read_text().strip(), 16) >> 16 == 3
        ]
        if len(devices) != 1:
            return "unknown"
        status = (devices[0] / "power/runtime_status").read_text().strip()
    except (OSError, ValueError):
        return "unknown"
    return cast(DeviceRuntimeStatus, status) if status in RUNTIME_STATUS else "unknown"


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
