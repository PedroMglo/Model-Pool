"""Opt-in test observer on the benchmark subprocess path only."""

import os
import sys


def observe(path):
    # Store event categories only, never arguments or addresses.
    def record(label):
        with open(path, "a", encoding="ascii") as sink:
            sink.write(label + "\n")

    def event(name, args):
        if name == "cpython.run_module":
            module = args[0]
            category = {
                "model_pool_mcp.server": "server",
                "model_pool_mcp.cli": "cli",
                "model_pool_mcp.worker": "worker",
            }.get(module, "other")
            if category == "worker" and any(
                os.getenv(k) != "1" for k in ("HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE")
            ):
                category = "online_worker"
            record(category)
        elif name in {
            "socket.connect",
            "socket.getaddrinfo",
            "socket.gethostbyname",
            "socket.sendmsg",
            "socket.sendto",
            "urllib.Request",
            "http.client.connect",
        }:
            record(name)

    sys.addaudithook(event)
    record("started")


if os.getenv("MODEL_POOL_TEST_EVENTS"):
    observe(os.environ["MODEL_POOL_TEST_EVENTS"])
