"""Two local consumers and an interrupted transport after successful requests."""

import asyncio
import errno
import json
import os
import socket
import sys
import tempfile
import threading
import time
from contextlib import asynccontextmanager
from pathlib import Path
from unittest.mock import patch

from check import HERE, LOCK, digest, require, verify
from context_migration import check_install
from disconnected_trial import network
from isolation_probe import VERSION, Client, request
from stdio_protocols import call
from stdio_protocols import request as rpc
from stdio_start import LIMIT, ROOT, close

from model_pool_mcp.references import grant, revoke

DEADLINE = 2
IDENTITIES = ("batch", "interactive")
MARKERS = ("synthetic-first", "synthetic-second")


def child():
    # Test subprocess only. The launcher creates the trigger after successful calls.
    from model_pool_mcp.server import main

    trigger = Path(os.environ["MODEL_POOL_TEST_TRIGGER"])
    original = socket.socket.send

    def send(sock, data, *args, **kwargs):
        if (
            sock.family == socket.AF_UNIX
            and data == b"\0"
            and threading.current_thread() is not threading.main_thread()
            and trigger.exists()
        ):
            with trigger.with_suffix(".events").open("a") as log:
                log.write("denied\n")
            raise PermissionError(errno.EPERM, "synthetic-private-diagnostic")
        return original(sock, data, *args, **kwargs)

    with patch.object(socket.socket, "send", send):
        main()


@asynccontextmanager
async def session(folder, identity, label, tokens, cleanup):
    private = [*tokens, *MARKERS, str(folder), "synthetic-private-diagnostic"]
    trigger = folder / label
    env = {
        **os.environ,
        "MODEL_POOL_CONSUMER": identity,
        "MODEL_POOL_TEST_TRIGGER": str(trigger),
    }
    errors = folder / (label + ".log")
    with errors.open("xb") as err:
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            Path(__file__).resolve(),
            "child",
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=err,
            limit=LIMIT,
            env=env,
        )
        c = Client(proc, private)
        try:
            async with asyncio.timeout(6):
                init = await rpc(
                    c,
                    "initialize",
                    {
                        "protocolVersion": VERSION,
                        "capabilities": {},
                        "clientInfo": {"name": "offline-continuity", "version": "1"},
                    },
                )
                require(init["protocolVersion"] == VERSION, "Version")
                await c.send("notifications/initialized", {}, True)
                info = await call(c, "capabilities", {})
                require(info["storage_path"] is None, "Discovery")
            yield c
        finally:
            cleanup[label] = await close(proc)
    require(
        not any(m.encode() in errors.read_bytes() for m in private), "stderr marker"
    )
    require(
        proc.returncode is not None
        and (cleanup[label] != "exited" or proc.returncode == 0),
        "Exit",
    )


async def count(c, token, words):
    out = await call(c, "analyze", {"request": request(token)})
    usage = out["execution"]
    require(usage["models_loaded"] == usage["generative_calls"] == 0, "Model")
    if words is None:
        require(
            out["error"]["code"] == "invalid_reference"
            and not out.get("result")
            and not out["failure_trace"]["charged_steps"],
            "Grant",
        )
    else:
        require(
            out["status"] == "ok"
            and out["result"]["words"] == words
            and out["result_evidence"]
            and usage["steps"] == ["count"],
            "Count",
        )


async def exercise(folder, i, denied):
    j = 1 - i
    path = folder / "primary"
    cleanup = {}
    tokens = []
    for k, name in enumerate(IDENTITIES):
        f = folder / f"input{k}.txt"
        f.write_text((MARKERS[k] + " ") * (k + 2))
        with patch.dict(os.environ, MODEL_POOL_CONSUMER=name):
            tokens.append(grant(f)["file_ref"])
    async with session(folder, IDENTITIES[j], "peer", tokens, cleanup) as other:
        async with session(folder, IDENTITIES[i], "primary", tokens, cleanup) as first:
            await count(first, tokens[i], i + 2)
            await count(other, tokens[j], j + 2)
            await count(first, tokens[j], None)
            await count(other, tokens[i], None)
            if denied:
                path.touch(exist_ok=False)
            start = time.monotonic()
            outcome = "ok"
            try:
                async with asyncio.timeout(DEADLINE):
                    await count(first, tokens[i], i + 2)
            except TimeoutError:
                outcome = "timeout"
            elapsed = time.monotonic() - start
            log = path.with_suffix(".events")
            if denied:
                require(
                    outcome == "timeout"
                    and log.is_file()
                    and "denied" in log.read_text().splitlines(),
                    "Interruption",
                )
            else:
                require(outcome == "ok" and not log.exists(), "Healthy control")
            # In either case revoke the authorization before closing the session.
            with patch.dict(os.environ, MODEL_POOL_CONSUMER=IDENTITIES[i]):
                revoke(tokens[i])
            await count(other, tokens[j], j + 2)
        async with session(folder, IDENTITIES[i], "fresh", tokens, cleanup) as fresh:
            await count(fresh, tokens[i], None)
            await count(fresh, tokens[j], None)
            await count(other, tokens[j], j + 2)
            with patch.dict(os.environ, MODEL_POOL_CONSUMER=IDENTITIES[j]):
                revoke(tokens[j])
            await count(other, tokens[j], None)
    require(
        cleanup["peer"] == cleanup["fresh"] == "exited"
        and (denied or cleanup["primary"] == "exited"),
        "Cleanup",
    )
    return {
        "outcome": outcome,
        "seconds": elapsed,
        "cleanup": cleanup,
        "peer_after": 2,
        "foreign_denied": 3,
        "revoked_denied": 2,
        "automatic_replays": 0,
        "marker_disclosures": 0,
    }


async def run():
    verify()
    isolation = network()
    wheel = ROOT / "rebuilt-stdio-start/model_pool_mcp-0.5.1-py3-none-any.whl"
    record = json.loads((HERE / "results/offline-stdio-start.json").read_bytes())
    count_files = check_install(wheel, record["installation"]["candidate"]["wheel"])
    trials = {}
    for i, name in enumerate(IDENTITIES):
        trials[name] = {}
        for denied in (False, True) if i == 0 else (True, False):
            with (
                tempfile.TemporaryDirectory(dir=ROOT / "stdio-start") as td,
                patch.dict(os.environ, XDG_RUNTIME_DIR=td, MODEL_POOL_HOME=td),
            ):
                async with asyncio.timeout(30):
                    trials[name][
                        "interrupted" if denied else "normal"
                    ] = await exercise(Path(td), i, denied)
    return {
        "protocol": LOCK,
        "network": isolation,
        "wheel": digest(wheel),
        "files": count_files,
        "helpers": {
            k: digest(HERE / k)
            for k in (
                "stdio_continuity.py",
                "stdio_protocols.py",
                "stdio_start.py",
                "isolation_probe.py",
                "context_migration.py",
                "check.py",
                "disconnected_trial.py",
            )
        },
        "deadline": DEADLINE,
        "trials": trials,
        "scope": "Two local stdio processes, one synthetic denial per identity after successful calls. Timeouts are unresolved requests. Only the test client bounds waiting, revokes grants and replaces the affected process. No retries or service-level guarantee.",
    }


if __name__ == "__main__":
    network()
    if sys.argv[1:] == ["child"]:
        child()
    elif not sys.argv[1:]:
        print(json.dumps(asyncio.run(run()), indent=2))
    else:
        raise SystemExit("Run without arguments")
