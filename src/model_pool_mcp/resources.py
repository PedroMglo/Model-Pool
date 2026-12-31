"""Linux host and cgroup v2 admission, plus sampled process-tree supervision."""

import os
import signal
import subprocess
import threading
from pathlib import Path

import psutil

from .contracts import PoolError

MIB = 1024**2


class WorkerBudget(PoolError):
    """A running worker breached a limit. Never retry as provider admission."""

    def __init__(self, cause, budget, peak):
        super().__init__(
            "resource_budget", "Worker memory limit or RAM reserve breached"
        )
        self.details = {"cause": cause, "budget_mib": budget, "peak_tree_rss_kib": peak}


def available_mib(*, strict=False):
    available = psutil.virtual_memory().available
    root = Path("/sys/fs/cgroup")
    try:
        group = next(
            line[3:]
            for line in Path("/proc/self/cgroup").read_text().splitlines()
            if line.startswith("0::")
        )
        path = (root / group.lstrip("/")).resolve()
        if strict and (not (root / "cgroup.controllers").is_file() or not path.is_dir()
                       or not path.is_relative_to(root)):
            raise OSError("Unverified cgroup v2 path")
        while path == root or root in path.parents:
            limit = path / "memory.max"
            if limit.exists() and (value := limit.read_text().strip()) != "max":
                available = min(
                    available, int(value) - int((path / "memory.current").read_text())
                )
            path = path.parent
    except (OSError, StopIteration, ValueError):
        if strict:
            raise OSError("Cgroup v2 memory evidence unavailable") from None
    return max(0, available // MIB)


def ram_ceiling(budget_mib, reserve_mib, available):
    return min(budget_mib, available - reserve_mib)


def gpu(index=None):
    try:
        row = subprocess.check_output(
            [
                "nvidia-smi",
                *(["-i", str(index)] if index is not None else []),
                "--query-gpu=memory.total,memory.free",
                "--format=csv,noheader,nounits",
            ],
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
        ).splitlines()[0]
        total, free = map(int, row.split(","))
        return {"total_mib": total, "free_mib": free}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


def admit_attached(
    *, ram_mib, vram_mib, device, budget_mib, reserve_mib, resident_ram_mib
):
    if max(0, ram_mib - resident_ram_mib) > ram_ceiling(
        budget_mib, reserve_mib, available_mib()
    ):
        raise PoolError("resource_budget", "Estimated RAM admission failed")
    if vram_mib:
        observed = gpu(device)
        if observed is None:
            raise PoolError("resource_budget", "GPU memory availability is unknown")
        if vram_mib > observed["free_mib"]:
            raise PoolError("resource_budget", "Estimated VRAM admission failed")


def tree_kib(pid):
    try:
        proc = psutil.Process(pid)
        children = proc.children(recursive=True)
    except psutil.Error:
        return 0
    rss = 0
    for member in [proc, *children]:
        try:
            rss += member.memory_info().rss
        except psutil.Error:
            continue
    return rss // 1024


def supervise(
    proc, data, timeout, budget, reserve, *, cancelled=None, check_access=None
):
    peak = 0
    exceeded = False
    access_lost = False
    done = threading.Event()

    def terminate():
        if done.is_set():
            return
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def monitor():
        nonlocal peak, exceeded, access_lost
        while not done.wait(0.08):
            if cancelled and cancelled.is_set():
                terminate()
                break
            if check_access is not None:
                try:
                    check_access()
                except Exception:  # noqa: BLE001
                    # A failed check must stop the worker, not just the monitor.
                    access_lost = True
                    terminate()
                    break
            peak = max(peak, tree_kib(proc.pid))
            if peak > budget * 1024 or available_mib() < reserve:
                exceeded = True
                terminate()
                break

    thread = threading.Thread(target=monitor, daemon=True)
    thread.start()
    try:
        # Keep a single communicate() so a full stdin pipe resumes even
        # when startup or a large base64 message takes several samples.
        stdout, stderr = proc.communicate(data, timeout=timeout)
    except BaseException as exc:
        terminate()
        proc.communicate()
        if isinstance(exc, subprocess.TimeoutExpired):
            raise PoolError("timeout", "Worker deadline exceeded") from None
        raise
    finally:
        done.set()
        thread.join()
    if access_lost:
        raise PoolError("invalid_reference", "Grant no longer valid")
    if cancelled and cancelled.is_set():
        raise PoolError("cancelled", "Request cancelled")
    if exceeded:
        raise WorkerBudget("tree" if peak > budget * 1024 else "reserve", budget, peak)
    return stdout, stderr, peak
