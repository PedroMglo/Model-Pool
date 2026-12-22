"""Bounded ordering for trusted Linux processes sharing a local model store."""

import fcntl
import os
import stat
import tempfile
import time
from contextlib import ExitStack

from .contracts import PoolError

MAX_WAITING = 16


def _try_lock(file):
    try:
        fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except BlockingIOError:
        return False


def _acquire(file, end, check):
    while True:
        if check:
            check()
        remaining = end - time.monotonic()
        if remaining <= 0:
            raise PoolError("busy", "Ordered admission expired")
        if _try_lock(file):
            return
        time.sleep(min(0.005, remaining))


def ordered_acquire(path, execution, end, check):
    """Return holding execution until the caller closes its descriptor.

    Registration serializes a snapshot of older live tickets. Keeping their
    descriptors makes filename reuse harmless. A process exit releases the
    locks even if a crash leaves an empty temporary file behind.
    """
    directory = path.with_suffix(".queue")
    directory.mkdir(mode=0o700, exist_ok=True)
    with ExitStack() as tickets:
        older = []
        with (directory / "registration").open("a") as gate:
            _acquire(gate, end, check)
            for entry in directory.glob("wait-*"):
                if check:
                    check()
                if time.monotonic() >= end:
                    raise PoolError("busy", "Ordered registration expired")
                try:
                    fd = os.open(entry, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
                except FileNotFoundError:
                    continue
                handle = tickets.enter_context(os.fdopen(fd, "rb"))
                if not stat.S_ISREG(os.fstat(fd).st_mode):
                    raise PoolError("invalid_config", "Invalid queue entry")
                if _try_lock(handle):
                    handle.close()
                else:
                    older.append(handle)
                    if len(older) >= MAX_WAITING:
                        raise PoolError("busy", "Ordered admission is full")
            ticket = tickets.enter_context(
                tempfile.NamedTemporaryFile(dir=directory, prefix="wait-")
            )
            _acquire(ticket, end, check)
        for previous in older:
            _acquire(previous, end, check)
            previous.close()
        _acquire(execution, end, check)
        if check:
            check()
        if time.monotonic() >= end:
            raise PoolError("busy", "Ordered admission expired")

