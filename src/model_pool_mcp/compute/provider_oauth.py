"""One operator-supervised Kaggle OAuth flow with in-memory credentials."""

import asyncio
import sys
from contextlib import asynccontextmanager
from http.server import BaseHTTPRequestHandler, HTTPServer
from threading import Thread
from urllib.parse import parse_qs, urlsplit

from mcp.client.auth import OAuthClientProvider
from mcp.shared.auth import OAuthClientMetadata
from pydantic import AnyUrl


class _Memory:
    def __init__(self):
        self.tokens = None
        self.client = None

    async def get_tokens(self):
        return self.tokens

    async def set_tokens(self, tokens):
        self.tokens = tokens

    async def get_client_info(self):
        return self.client

    async def set_client_info(self, client):
        self.client = client


@asynccontextmanager
async def kaggle_oauth(endpoint):
    if endpoint != "https://www.kaggle.com/mcp":
        raise ValueError("OAuth is restricted to the official Kaggle endpoint")
    loop = asyncio.get_running_loop()
    callback = loop.create_future()
    opened = False

    def complete(params):
        if callback.done():
            return
        if "error" in params:
            callback.set_exception(PermissionError("Kaggle consent was declined"))
        elif len(params.get("code", [])) == 1 and len(params.get("state", [])) == 1:
            callback.set_result((params["code"][0], params["state"][0]))

    class Callback(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_GET(self):
            self.connection.settimeout(2)
            pathname = urlsplit(self.path)
            host = f"127.0.0.1:{self.server.server_port}"
            if (
                pathname.path != "/callback"
                or self.headers.get("Host") != host
                or len(pathname.query) > 9000
            ):
                self.send_error(404)
                return
            try:
                params = parse_qs(pathname.query, max_num_fields=12)
            except ValueError:
                self.send_error(400)
                return
            self.send_response(200)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(
                b"Kaggle response received. Return to the Model Pool session."
            )
            loop.call_soon_threadsafe(complete, params)

    async def redirect(url):
        nonlocal opened
        parsed = urlsplit(url)
        if opened or (parsed.scheme, parsed.netloc, parsed.path) != (
            "https",
            "www.kaggle.com",
            "/api/v1/oauth2/authorize",
        ):
            raise RuntimeError("Unexpected or repeated Kaggle consent")
        opened = True
        print(
            "Aguardando consentimento no Kaggle para a consulta de quota.",
            file=sys.stderr,
            flush=True,
        )
        # Keep browser launch messages out of the machine-readable output.
        launcher = await asyncio.create_subprocess_exec(
            "xdg-open",
            url,
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        if await launcher.wait():
            raise RuntimeError("Could not open the official Kaggle consent page")

    async def receive():
        return await callback

    with HTTPServer(("127.0.0.1", 0), Callback) as server:
        server.timeout = 0.25
        thread = Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True
        )
        thread.start()
        storage = _Memory()
        try:
            auth = OAuthClientProvider(
                server_url=endpoint,
                storage=storage,
                client_metadata=OAuthClientMetadata(
                    client_name="Model Pool Compute Qualification",
                    redirect_uris=[
                        AnyUrl(f"http://127.0.0.1:{server.server_port}/callback")
                    ],
                    grant_types=["authorization_code"],
                    response_types=["code"],
                    token_endpoint_auth_method="none",
                ),
                redirect_handler=redirect,
                callback_handler=receive,
                timeout=90,
            )
            yield auth, storage
        finally:
            storage.tokens = storage.client = None
            if not callback.done():
                callback.cancel()
            server.shutdown()
            thread.join(timeout=3)
