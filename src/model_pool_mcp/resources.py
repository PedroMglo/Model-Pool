"""Linux host and cgroup v2 admission, plus sampled process-tree supervision."""

import os
import signal
import subprocess
import threading
from pathlib import Path

import psutil

from .contracts import PoolError

MIB = 1024**2


def available_mib():
    available = psutil.virtual_memory().available
    root = Path("/sys/fs/cgroup")
    try:
        group = next(
            line[3:] for line in Path("/proc/self/cgroup").read_text().splitlines() if line.startswith("0::")
        )
        path = (root / group.lstrip("/")).resolve()
        while path == root or root in path.parents:
            limit = path / "memory.max"
            if limit.exists() and (value := limit.read_text().strip()) != "max":
                available = min(available, int(value) - int((path / "memory.current").read_text()))
            path = path.parent
    except (OSError, StopIteration, ValueError):
        pass
    return max(0, available // MIB)


def gpu():
    try:
        row = subprocess.check_output(
            ["nvidia-smi", "--query-gpu=memory.total,memory.free", "--format=csv,noheader,nounits"],
            text=True,
            timeout=2,
            stderr=subprocess.DEVNULL,
        ).splitlines()[0]
        total, free = map(int, row.split(","))
        return {"total_mib": total, "free_mib": free}
    except (OSError, subprocess.SubprocessError, ValueError, IndexError):
        return None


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


def supervise(proc, data, timeout, budget, reserve):
    peak = 0
    exceeded = False
    done = threading.Event()

    def terminate():
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass

    def monitor():
        nonlocal peak, exceeded
        while not done.wait(0.08):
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
    if exceeded:
        raise PoolError("resource_budget", "Worker tree exceeded budget or RAM reserve")
    return stdout, stderr, peak
