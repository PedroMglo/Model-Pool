"""Opt-in local fault for an isolated stdio subprocess, never imported by the engine."""

import errno
import os
import socket
import threading

if os.getenv("MODEL_POOL_TEST_WAKEUP") == "deny":
    original = socket.socket.send

    def send(self, data, *args, **kwargs):
        if (
            self.family == socket.AF_UNIX
            and data == b"\0"
            and threading.current_thread() is not threading.main_thread()
        ):
            with open(os.environ["MODEL_POOL_TEST_EVENTS"], "a", encoding="ascii") as f:
                f.write("denied\n")
            raise PermissionError(errno.EPERM, "synthetic-private-diagnostic")
        return original(self, data, *args, **kwargs)

    socket.socket.send = send
