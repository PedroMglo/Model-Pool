"""Host admission policy for a candidate with a measured workload envelope."""

import fcntl
import os
import stat
import time
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from typing import Annotated, Literal

import psutil
from pydantic import BaseModel, ConfigDict, Field

from .contracts import PoolError
from .resources import MIB, available_mib


@dataclass(frozen=True)
class HostPolicy:
    cpu_ceiling_pct: float
    ram_ceiling_pct: float
    reserve_mib: int
    evidence_ttl_seconds: float = 10
    warning_pct: float | None = None
    recovery_pct: float | None = None
    recovery_seconds: float = 0
    max_steal_pct: float | None = None
    max_pressure_pct: float | None = None
    staging_floor_mib: int = 0


FEDORA = HostPolicy(cpu_ceiling_pct=100, ram_ceiling_pct=100, reserve_mib=0)
CONTABO = HostPolicy(
    cpu_ceiling_pct=80,
    ram_ceiling_pct=80,
    reserve_mib=3072,
    warning_pct=70,
    recovery_pct=65,
    recovery_seconds=150,
    max_steal_pct=5,
    max_pressure_pct=10,
    staging_floor_mib=30 * 1024,
)


@dataclass(frozen=True)
class HostSample:
    sampled_at: float
    cpu_pct: float
    steal_pct: float
    total_mib: int
    host_available_mib: int
    effective_available_mib: int
    # Each PSI some/avg10 reading is host-wide (CPU, memory, I/O).
    pressure_pct: tuple[float, float, float]
    staging_available_mib: int | None
    swap_used_mib: int = 0


@dataclass(frozen=True)
class WorkloadEnvelope:
    peak_cpu_pct: float
    peak_ram_mib: int
    staging_mib: int = 0


@dataclass(frozen=True)
class ProtectionState:
    observed_at: float
    healthy: bool
    # Supply only additional load not yet represented in the host sample.
    pending_cpu_pct: float
    pending_ram_mib: int
    rising_cpu_pct: float
    rising_ram_mib: int
    margin_cpu_pct: float
    margin_ram_mib: int
    # None means no pressure event is latched. Zero means latched with no recovery.
    recovered_seconds: float | None = None


@dataclass(frozen=True)
class Admission:
    reason: str
    projected_cpu_pct: float | None = None
    projected_ram_pct: float | None = None
    projected_host_available_mib: int | None = None
    warning: bool = False

    @property
    def admitted(self):
        return self.reason == "admitted"


def _numbers(*values):
    return all(
        isinstance(value, (int, float)) and isfinite(value) and value >= 0
        for value in values
    )


def predict(policy, sample, workload, *, now, protection=None):
    """Evaluate one job. This function does not acquire or modify host state."""
    if workload is None or not (
        _numbers(workload.peak_cpu_pct, workload.peak_ram_mib, workload.staging_mib)
        and 0 < workload.peak_cpu_pct <= 100
        and workload.peak_ram_mib > 0
    ):
        return Admission("workload-unprofiled")
    if sample is None or not (
        0 <= now - sample.sampled_at < policy.evidence_ttl_seconds
        and len(sample.pressure_pct) == 3
        and _numbers(
            sample.cpu_pct,
            sample.steal_pct,
            *sample.pressure_pct,
            sample.host_available_mib,
            sample.effective_available_mib,
        )
        and max(sample.cpu_pct, sample.steal_pct, *sample.pressure_pct) <= 100
        and 0
        <= sample.effective_available_mib
        <= sample.host_available_mib
        <= sample.total_mib
        and sample.total_mib > 0
    ):
        return Admission("host-evidence-unavailable")

    cpu, ram = workload.peak_cpu_pct, workload.peak_ram_mib
    if policy.recovery_pct is not None:
        if protection is None or not (
            0 <= now - protection.observed_at < policy.evidence_ttl_seconds
            and _numbers(
                protection.pending_cpu_pct,
                protection.pending_ram_mib,
                protection.rising_cpu_pct,
                protection.rising_ram_mib,
                protection.margin_cpu_pct,
                protection.margin_ram_mib,
            )
        ):
            return Admission("protection-evidence-unavailable")
        if not protection.healthy:
            return Admission("critical-services")
        observed_ram_pct = 100 * (1 - sample.host_available_mib / sample.total_mib)
        if protection.recovered_seconds is not None and not (
            _numbers(protection.recovered_seconds)
            and protection.recovered_seconds >= policy.recovery_seconds
            and max(sample.cpu_pct, observed_ram_pct) < policy.recovery_pct
        ):
            return Admission("recovery-hysteresis")
        cpu += (
            protection.pending_cpu_pct
            + protection.rising_cpu_pct
            + protection.margin_cpu_pct
        )
        ram += (
            protection.pending_ram_mib
            + protection.rising_ram_mib
            + protection.margin_ram_mib
        )

    projected_cpu = sample.cpu_pct + cpu
    host_available = sample.host_available_mib - ram
    projected_ram = 100 * (1 - host_available / sample.total_mib)
    warning = (
        policy.warning_pct is not None
        and max(projected_cpu, projected_ram) >= policy.warning_pct
    )
    reason = "admitted"
    if policy.max_steal_pct is not None and sample.steal_pct >= policy.max_steal_pct:
        reason = "cpu-steal"
    elif (
        policy.max_pressure_pct is not None
        and max(sample.pressure_pct) >= policy.max_pressure_pct
    ):
        reason = "pressure"
    elif host_available < policy.reserve_mib:
        reason = "host-ram-reserve"
    elif ram > sample.effective_available_mib:
        reason = "cgroup-memory"
    elif projected_ram >= policy.ram_ceiling_pct:
        reason = "projected-ram"
    elif projected_cpu >= policy.cpu_ceiling_pct:
        reason = "projected-cpu"
    elif workload.staging_mib and (
        sample.staging_available_mib is None
        or not _numbers(sample.staging_available_mib)
        or sample.staging_available_mib
        < policy.staging_floor_mib + workload.staging_mib
    ):
        reason = "staging-space"
    return Admission(reason, projected_cpu, projected_ram, host_available, warning)


def _pressure(kind):
    row = next(
        fields
        for line in Path(f"/proc/pressure/{kind}").read_text().splitlines()
        if (fields := line.split()) and fields[0] == "some"
    )
    return float(next(field[6:] for field in row if field.startswith("avg10=")))


def observe(staging=None):
    """One bounded Linux sample. No provider, database or service calls."""
    try:
        before = psutil.cpu_times()
        time.sleep(0.1)
        after = psutil.cpu_times()
        # guest and guest_nice are already included in user and nice.
        deltas = {
            key: value - getattr(before, key)
            for key, value in after._asdict().items()
            if key not in {"guest", "guest_nice"}
        }
        duration = sum(deltas.values())
        if duration <= 0 or min(deltas.values()) < 0:
            return None
        memory = psutil.virtual_memory()
        return HostSample(
            sampled_at=time.monotonic(),
            cpu_pct=100 * (duration - deltas["idle"] - deltas["iowait"]) / duration,
            steal_pct=100 * deltas["steal"] / duration,
            total_mib=memory.total // MIB,
            host_available_mib=memory.available // MIB,
            effective_available_mib=min(
                memory.available // MIB, available_mib(strict=True)
            ),
            pressure_pct=tuple(_pressure(kind) for kind in ("cpu", "memory", "io")),
            staging_available_mib=psutil.disk_usage(staging).free // MIB
            if staging
            else None,
            swap_used_mib=psutil.swap_memory().used // MIB,
        )
    except (OSError, KeyError, ValueError, StopIteration):
        return None


@contextmanager
def reserve_worker(lock_path, policy, observe_now, workload, *, protection_now=None):
    """Serialize sampling and launch on a single pre-provisioned local lock inode.

    Pass the yielded descriptor to the worker. As long as that worker (or an
    inheriting process) is alive the flock survives a supervisor crash.
    """
    try:
        fd = os.open(
            lock_path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        )
    except OSError:
        raise PoolError(
            "invalid_config", "Shared governor lock is unavailable"
        ) from None
    try:
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid not in (0, os.getuid())
            or info.st_nlink != 1
            or info.st_mode & 0o022
        ):
            raise PoolError("invalid_config", "Invalid shared governor lock")
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise PoolError(
                "busy", "Another heavy worker has the host reservation"
            ) from None
        sample = observe_now()
        protection = protection_now() if protection_now else None
        result = predict(
            policy, sample, workload, now=time.monotonic(), protection=protection
        )
        if not result.admitted:
            raise PoolError(
                "resource_budget", f"Host governor refused admission ({result.reason})"
            )
        yield fd
    finally:
        # Do not issue LOCK_UN. A live worker may still share this description.
        os.close(fd)


class EmbeddingProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    model: Literal["e5-small"]
    revision: Annotated[str, Field(pattern=r"^[a-f0-9]{40}$")]
    runtime: Annotated[str, Field(pattern=r"^[0-9][a-zA-Z0-9.+-]{1,39}$")]
    threads: Annotated[int, Field(ge=1, le=16)]
    max_items: Annotated[int, Field(ge=1, le=16)]
    max_item_utf8_bytes: Annotated[int, Field(ge=1, le=1024)]
    peak_host_cpu_pct: Annotated[float, Field(gt=0, le=100, allow_inf_nan=False)]
    peak_tree_ram_mib: Annotated[int, Field(ge=1, le=65536)]


class LocalLaunchProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    schema_version: Literal[1]
    host_policy: Literal["fedora"]
    lock: Annotated[str, Field(min_length=2, max_length=4096)]
    profiles: Annotated[list[EmbeddingProfile], Field(min_length=1, max_length=16)]


def configured_worker_slot(job, provenance, *, budget_mib):
    """Opt-in Fedora launch path for the first measured plain E5 shape."""
    setting = os.environ.get("MODEL_POOL_GOVERNOR_FILE")
    if setting is None:
        return nullcontext(None)
    try:
        if not os.path.isabs(setting):
            raise ValueError("Expected an absolute operator path")
        flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC
        with os.fdopen(os.open(setting, flags), "rb") as stream:
            info = os.fstat(stream.fileno())
            if (
                not stat.S_ISREG(info.st_mode)
                or info.st_uid not in (0, os.getuid())
                or info.st_mode & 0o022
            ):
                raise ValueError("Expected a trusted operator file")
            data = stream.read(16385)
        if len(data) > 16384:
            raise ValueError("Launch profile too large")
        launcher = LocalLaunchProfile.model_validate_json(data)
        if not os.path.isabs(launcher.lock):
            raise ValueError("Expected an absolute host lock")
    except (OSError, ValueError):
        raise PoolError(
            "invalid_config", "Invalid host governor configuration"
        ) from None

    if (
        job["capability"] != "embed"
        or job.get("local_file")
        or job.get("options")
        or job["inputs"].get("pool_fragments")
        or job.get("engine") != "onnx-cpu"
    ):
        raise PoolError("resource_budget", "Host governor workload shape is unprofiled")
    texts = job["inputs"]["texts"]
    runtime = provenance["packages"]["onnxruntime"]
    matches = [
        profile
        for profile in launcher.profiles
        if profile.model == provenance["model"]
        and profile.revision == provenance["revision"]
        and profile.runtime == runtime
        and profile.threads == job["threads"]
        and 0 < len(texts) <= profile.max_items
        and max(len(item.encode("utf-8")) for item in texts)
        <= profile.max_item_utf8_bytes
    ]
    if len(matches) != 1 or matches[0].peak_tree_ram_mib > budget_mib:
        raise PoolError(
            "resource_budget", "Host governor needs one matching measured workload"
        )
    envelope = WorkloadEnvelope(
        matches[0].peak_host_cpu_pct, matches[0].peak_tree_ram_mib
    )
    return reserve_worker(launcher.lock, FEDORA, observe, envelope)
