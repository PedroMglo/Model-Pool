"""Optional, local resource measurements for benchmark clients only."""

import contextlib
import shutil
import subprocess
import threading
import time

import psutil


def _device():
    if not shutil.which("nvidia-smi"):
        return None
    try:
        out = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
            timeout=2,
            check=True,
            capture_output=True,
            text=True,
        )
        return (
            sum(int(line.strip()) for line in out.stdout.splitlines())
            if out.stdout.strip()
            else None
        )
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


@contextlib.contextmanager
def measured(*, device=False, period=0.25):
    """Report a process tree RSS sum and device-wide occupancy, never per-job GPU use."""
    root = psutil.Process()
    done = threading.Event()
    first = _device() if device else None
    result = {
        "period_s": period,
        "samples": 0,
        "process_tree_peak_rss_kib": 0,
        "device_start_mib": first,
        "device_peak_mib": first,
        "device_samples": int(first is not None),
    }

    def sample():
        while not done.is_set():
            start = time.monotonic()
            total = 0
            for proc in [root, *root.children(recursive=True)]:
                with contextlib.suppress(psutil.Error):
                    total += proc.memory_info().rss
            result["samples"] += 1
            result["process_tree_peak_rss_kib"] = max(
                result["process_tree_peak_rss_kib"], total // 1024
            )
            if first is not None:
                current = _device()
                if current is not None:
                    result["device_samples"] += 1
                    result["device_peak_mib"] = max(result["device_peak_mib"], current)
            done.wait(max(0.01, period - (time.monotonic() - start)))

    task = threading.Thread(target=sample, daemon=True)
    start = time.monotonic()
    task.start()
    try:
        yield result
    finally:
        done.set()
        task.join()
        result["elapsed_ms"] = round((time.monotonic() - start) * 1000, 2)
