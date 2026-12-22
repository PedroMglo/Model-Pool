from collections import OrderedDict, deque
from statistics import median
from typing import Any, Literal, NamedTuple

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ValidationError

from .contracts import AskRequest, Inputs, Policy, PoolError, Request
from .policy import consumer_scope
from .service import discover, execute, get_int


class PoolServer(FastMCP):
    async def call_tool(self, name: str, arguments: dict[str, Any]):
        # FastMCP validates before entering the tool. A validation error may
        # quote values, user-defined keys, or the whole enclosing request.
        try:
            return await super().call_tool(name, arguments)
        except (ToolError, ValidationError) as exc:
            if isinstance(exc, ValidationError) or isinstance(
                exc.__cause__, ValidationError
            ):
                raise ToolError(
                    "Invalid tool arguments. Check the input schema in tools/list."
                ) from None
            raise ToolError("Tool call failed. Check tools/list and retry.") from None


mcp = PoolServer("Model Pool MCP")


class _Route(NamedTuple):
    mode: str
    language: str
    threads: int
    revisions: tuple[tuple[str, str], ...]
    lexical_vote: bool
    overflow: str
    candidates: int
    width_bucket: int


class SessionTiming:
    """Success-only samples owned by one stdio loop. No content or file identifiers."""

    minimum = 8
    window = 32
    capacity = 128

    def __init__(self):
        self.scope = consumer_scope()
        if not self.scope:
            raise PoolError(
                "invalid_config", "Session timing requires a named consumer"
            )
        self.samples = OrderedDict()

    @staticmethod
    def route(request, out):
        data = request.inputs
        plan = out.get("planning", {})
        if (
            request.capabilities != ["rerank"]
            or request.prompt
            or request.file_ref
            or request.file_refs
            or data.file_type
            or data.file_b64
            or not data.query
            or not data.passages
            or data.retrieval_mode not in ("rerank", "cooperative")
            or data.retrieval_support_limit
            or data.retrieval_stop
            or data.context_size
            or plan.get("profile") != "adaptive"
            or plan.get("risk") != "standard"
            or out.get("errors")
        ):
            return None
        native = False
        if request.preview:
            if out["status"] != "preview":
                return None
            nodes = {n["id"]: n for n in plan["graph"]}
            if data.retrieval_mode == "cooperative":
                selection = plan["retrieval_selection"]
                native = selection["native"] == "bm25"
                keys = [f"retrieval:{k}" for k in selection["encoder_order"]]
            else:
                keys = ["rerank"]
            providers = [nodes[k].get("provider") for k in keys]
            if not providers or not all(providers):
                return None
            revisions = tuple((p["id"], p["revision"]) for p in providers)
        else:
            if out["status"] != "ok" or not out.get("result_evidence"):
                return None
            native = "bm25" in out["result"].get("participants", ())
            revisions = tuple(
                (p["model"], p["revision"])
                for op in out["operations"]
                if "model" in (p := op["provenance"])
            )
            if not revisions or len(revisions) != out["execution"]["models_loaded"]:
                return None
        # Bucket by longest input. Do not retain exact lengths, queries or hashes.
        width = max(len(data.query), max(map(len, data.passages)))
        return _Route(
            data.retrieval_mode,
            request.language,
            plan["threads"],
            revisions,
            native,
            data.retrieval_overflow,
            len(data.passages),
            max(7, (width - 1).bit_length()),
        )

    def observe(self, request, out):
        if self.scope != consumer_scope():
            return
        key = self.route(request, out)
        if key is None:
            return
        if request.preview:
            samples = self.samples.get(key, ())
            if len(samples) >= self.minimum:
                plan = out["planning"]
                typical = median(samples)
                plan["cost_review"]["session_timing"] = {
                    "advisory_only": True,
                    "successful_requests": len(samples),
                    "median_elapsed_ms": typical,
                    "deadline_risk": typical > plan["budget_seconds"] * 1000,
                    "providers": [name for name, _ in key.revisions],
                }
            return
        ms = out["execution"]["elapsed_ms"]
        if type(ms) is int and ms > 0:
            self.samples.setdefault(key, deque(maxlen=self.window)).append(ms)
            self.samples.move_to_end(key)
            if len(self.samples) > self.capacity:
                self.samples.popitem(last=False)


_timing = None


@mcp.tool()
async def ask(
    instruction: str,
    file_ref: str | None = None,
    inputs: Inputs | None = None,
    preview: bool = False,
    presentation: Literal["normal", "structured", "diagnostic"] = "structured",
    schema_version: Literal[1] = 1,
    file_refs: list[str] | None = None,
    policy: Policy | None = None,
) -> dict[str, Any]:
    """Resolve a PT/EN task locally. Use CLI-issued grants, never paths. Preview performs no inference."""
    import asyncio
    import threading

    from .daily import ask as run

    cancelled = threading.Event()

    try:
        return await asyncio.to_thread(
            run,
            AskRequest(
                instruction=instruction,
                file_ref=file_ref,
                file_refs=file_refs or [],
                policy=policy or Policy(),
                inputs=inputs or Inputs(),
                preview=preview,
                presentation=presentation,
                schema_version=schema_version,
            ),
            cancelled=cancelled,
        )
    except asyncio.CancelledError:
        cancelled.set()
        raise
    except ValueError:
        return {
            "schema_version": 1,
            "status": "error",
            "answer": "Invalid request",
            "execution": {"steps": [], "models_loaded": 0, "generative_calls": 0},
        }


@mcp.tool()
def capabilities() -> dict[str, Any]:
    """Discover available capabilities, experimental providers and installation status."""
    # A local administrator may inspect the store through the CLI. Even an
    # unscoped stdio client only needs the availability of its providers.
    out = {**discover(), "storage_path": None}
    if _timing is not None:
        out["session_timing"] = {
            "capability": "rerank",
            "minimum": _timing.minimum,
            "window": _timing.window,
            "capacity": _timing.capacity,
        }
    return out


@mcp.tool()
async def analyze(request: Request) -> dict[str, Any]:
    """Analyze a structured request; infer supported intents from prompt or specify capabilities. No model selection."""
    import asyncio
    import threading

    cancelled = threading.Event()
    try:
        out = await asyncio.to_thread(execute, request, cancelled=cancelled)
        # Never let a cancelled worker update the stdio process after its caller left.
        if _timing is not None:
            _timing.observe(request, out)
        return out
    except asyncio.CancelledError:
        cancelled.set()
        raise


@mcp.tool()
async def preview(request: Request) -> dict[str, Any]:
    """Plan a prompt or explicit capabilities with no inference."""
    return await analyze(request.model_copy(update={"preview": True}))


@mcp.tool()
async def verify_claim(
    claim: str, evidence: str, language: str = "multilingual"
) -> dict[str, Any]:
    """Determine semantic entailment, neutrality or contradiction relative to supplied evidence."""
    return await analyze(
        Request(
            capabilities=["verify_claim"],
            language=language,
            inputs=Inputs(claim=claim, evidence=evidence),
        )
    )


@mcp.tool()
async def classify(
    text: str, labels: list[str], language: str = "multilingual"
) -> dict[str, Any]:
    """Classify text against supplied candidate labels."""
    return await analyze(
        Request(
            capabilities=["classify"],
            language=language,
            inputs=Inputs(text=text, labels=labels),
        )
    )


@mcp.tool()
async def embed(
    texts: list[str], role: str, language: str = "multilingual"
) -> dict[str, Any]:
    """Embed text in a versioned representation; role must be query or passage."""
    return await analyze(
        Request(
            capabilities=["embed"],
            language=language,
            inputs=Inputs(texts=texts, embedding_role=role),
        )
    )


@mcp.tool()
async def rerank(
    query: str, passages: list[str], language: str = "multilingual"
) -> dict[str, Any]:
    """Rank supplied passages for relevance to a query."""
    return await analyze(
        Request(
            capabilities=["rerank"],
            language=language,
            inputs=Inputs(query=query, passages=passages),
        )
    )


@mcp.tool()
async def inspect_python(code: str) -> dict[str, Any]:
    """Inspect Python syntax and symbols without executing code."""
    return await analyze(
        Request(capabilities=["inspect_python"], inputs=Inputs(code=code))
    )


@mcp.tool()
async def specialized(request: Request) -> dict[str, Any]:
    """Run any supported typed capability, including document, code, math, ML, optimization and audio. Supply bounded base64 files, not paths."""
    return await analyze(request)


def _check_stdio_wakeup():
    """Check the local worker-to-loop notification path before accepting input."""
    import socket
    import threading

    # CPython's selector loop silently ignores errors when a worker wakes it
    # via a socket pair. A denied send can leave even initialize waiting forever.
    def notify():
        try:
            sender.send(b"\0")
        except OSError:
            return

    try:
        receiver, sender = socket.socketpair()
        with receiver, sender:
            receiver.setblocking(False)
            sender.setblocking(False)
            worker = threading.Thread(target=notify, daemon=True)
            worker.start()
            worker.join(timeout=1)
            if not worker.is_alive() and receiver.recv(1) == b"\0":
                return
    except (OSError, RuntimeError):
        pass
    raise SystemExit(
        "stdio_unavailable: local worker notification failed. "
        "Check thread and Unix socket pair availability."
    )


def main():
    global _timing
    if get_int("MODEL_POOL_SESSION_TIMING", 0, 0, 1):
        _timing = SessionTiming()
    try:
        _check_stdio_wakeup()
        mcp.run(transport="stdio")
    finally:
        _timing = None


if __name__ == "__main__":
    main()
