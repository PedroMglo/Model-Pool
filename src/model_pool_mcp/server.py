from collections import OrderedDict, deque
from statistics import median
from typing import Any, Literal, NamedTuple

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from pydantic import ValidationError

from .chunking import chunk
from .contracts import AskRequest, Inputs, Policy, PoolError, Request
from .knowledge import ProviderRegistry, compose, encode_chunks
from .knowledge_contracts import ChunkRequest, EncodeChunksRequest, KnowledgeRequest
from .media_evidence import MediaEvidenceRequest, observe_media
from .policy import consumer_scope
from .router import configure_metrics
from .service import discover, execute, get_int
from .source_question import FORMATS, SOURCE_LIMITS, SourceQuestion, ask_sources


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
_retrieval = ProviderRegistry()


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
    out["knowledge"] = {
        "schema_version": 1,
        "qualification": "experimental",
        "tools": ["chunk_v1", "embed_chunks_v1", "knowledge_v1", "observe_media_v1", "ask_sources_v1"],
        "source_questions": {
            "input": "Distinct, short-lived file grants only",
            "formats": sorted(FORMATS),
            "limits": SOURCE_LIMITS,
            "strategies": ["lexical", "hybrid"],
            "selection": ["shared", "per_source"],
            "required_terms": "Optional literals must share a returned text chunk and its section in the selected source. require_unique requests exactly one matching chunk.",
            "output": "Ranked evidence, separate visual leads and coverage gaps",
        },
        "modes": ["consumer", "provider"],
        "consumer_inputs": ["rankings", "collections"],
        "selection": ["ranked", "distinct_parents"],
        "follow_references": {
            "mode": "opt_in",
            "scope": "One dense provider or one supplied collection, original filters retained",
            "max_hops": 1,
            "max_seeds": 2,
            "max_targets": 4,
            "max_per_target": 2,
            "collection_pool": 16,
        },
        "fusion": ["same_space", "independent_rankings"],
        "evidence": {
            "optional": ["rerank", "claims", "entity_labels", "requirements", "temporal_alignment", "quantities"],
            "quantities": "Versioned, exact decimal fields in one explicit unit across distinct sources",
            "claim_scope": "Exact candidate, offset, quote and optional source revision",
            "temporal_scope": "One source, document, revision and clock per alignment",
            "nli_media": ["ocr", "transcript"],
        },
        "limits": {
            "provider_searches": 4,
            "collections": 4,
            "collection_values": 65536,
            "candidate_limit": 16,
            "claims": 4,
            "quantities": 8,
            "chunks_per_batch": 64,
            "segments_per_chunk_request": 64,
        },
        "providers": _retrieval.discover(),
    }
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
    texts: list[str], role: str, language: str = "multilingual",
    expected_representation: str | None = None,
) -> dict[str, Any]:
    """Embed text as query or passage, optionally requiring an exact vector space."""
    return await analyze(
        Request(
            capabilities=["embed"],
            language=language,
            inputs=Inputs(
                texts=texts, embedding_role=role,
                expected_embedding_representation=expected_representation,
            ),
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


@mcp.tool()
def chunk_v1(request: ChunkRequest) -> dict[str, Any]:
    """Segment caller-provided regions and preserve exact source offsets."""
    try:
        return chunk(request)
    except PoolError as exc:
        return _knowledge_error(exc)


async def _knowledge_call(func, *args):
    import asyncio
    import threading

    cancelled = threading.Event()
    try:
        return await asyncio.to_thread(func, *args, cancelled=cancelled)
    except asyncio.CancelledError:
        cancelled.set()
        raise
    except PoolError as exc:
        return _knowledge_error(exc)


def _knowledge_error(exc):
    return {
        "schema_version": 1,
        "status": "error",
        "errors": [{"code": exc.code, "message": str(exc)}],
    }


@mcp.tool()
async def embed_chunks_v1(request: EncodeChunksRequest) -> dict[str, Any]:
    """Encode source-linked chunks in one admitted worker in a versioned vector space."""
    return await _knowledge_call(encode_chunks, request)


@mcp.tool()
async def knowledge_v1(request: KnowledgeRequest) -> dict[str, Any]:
    """Review caller rankings, bounded vector collections or explicitly registered searches."""
    return await _knowledge_call(compose, request, _retrieval)


@mcp.tool()
async def ask_sources_v1(request: SourceQuestion) -> dict[str, Any]:
    """Find evidence for a PT/EN question in 1–4 granted local sources. Returns cited excerpts, visual leads and gaps. No paths or generation."""
    return await _knowledge_call(ask_sources, request)


@mcp.tool()
async def observe_media_v1(request: MediaEvidenceRequest) -> dict[str, Any]:
    """Project one bounded local media analysis to source-linked evidence and vectors."""
    return await _knowledge_call(observe_media, request)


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
    configure_metrics()
    import os

    global _timing, _retrieval
    if config := os.environ.pop("MODEL_POOL_PG_CONFIG", None):
        from .providers.postgres import configured_providers

        try:
            _retrieval = ProviderRegistry(configured_providers(config))
        except PoolError as exc:
            raise SystemExit(f"{exc.code}: {exc}") from None
    if get_int("MODEL_POOL_SESSION_TIMING", 0, 0, 1):
        _timing = SessionTiming()
    try:
        _check_stdio_wakeup()
        mcp.run(transport="stdio")
    finally:
        _timing = None
        _retrieval = ProviderRegistry()


if __name__ == "__main__":
    main()
