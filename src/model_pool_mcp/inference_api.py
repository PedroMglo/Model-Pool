"""Loopback Chat Completions transport. OpenCode retains ownership of its tools."""

import asyncio
import json
import logging
import time
from contextlib import suppress
from pathlib import Path
from uuid import uuid4

import httpx
import uvicorn
from pydantic import ValidationError
from starlette.requests import ClientDisconnect, Request
from starlette.responses import JSONResponse

from .contracts import PoolError, Request as SpecialistRequest
from .llm_pool import Config, HOP_HEADER, LLMPool, MAX_BODY, body_bytes, decode
from .router import AUTO, ExecutionBudget, RequestEnvelope, Router

LOG = logging.getLogger("model_pool.inference")

OPTIONS = {
    "model",
    "messages",
    "stream",
    "tools",
    "tool_choice",
    "stream_options",
    "temperature",
    "top_p",
    "max_tokens",
    "max_completion_tokens",
    "stop",
    "seed",
    "reasoning_effort",
    "frequency_penalty",
    "presence_penalty",
    "n",
}
STATUS = {
    "unknown_model": 404,
    "model_unavailable": 503,
    "busy": 429,
    "backend_busy": 503,
    "backend_unavailable": 502,
    "backend_response": 502,
    "inference_failure": 502,
    "timeout": 504,
    "resource_budget": 503,
    "body_too_large": 413,
    "not_found": 404,
    "method_not_allowed": 405,
    "forbidden_origin": 403,
}


def _error(error):
    status = STATUS.get(error.code, 400)
    return status, {
        "error": {
            "message": str(error),
            "code": error.code,
            "param": None,
            "type": "server_error" if status >= 500 else "invalid_request_error",
        }
    }


def _read_chat(payload, request_id, timeout):
    if not isinstance(payload, dict) or type(payload.get("model")) is not str:
        raise PoolError("invalid_request", "A model ID and messages are required")
    extension = payload.pop("model_pool", None)
    if payload.keys() - OPTIONS:
        raise PoolError("unsupported_feature", "Unknown or unsupported chat option")
    messages = payload.get("messages")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 256:
        raise PoolError("invalid_request", "Supply between 1 and 256 messages")
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in (
            "system",
            "user",
            "assistant",
            "tool",
        ):
            raise PoolError("invalid_request", "Unsupported message role")
        role = message["role"]
        if message.keys() - {
            "role",
            "content",
            "name",
            "tool_call_id",
            "tool_calls",
            "reasoning_content",
        }:
            raise PoolError("unsupported_feature", "Unsupported message fields")
        content = message.get("content")
        if isinstance(content, list):
            if not all(
                isinstance(part, dict)
                and part.get("type") == "text"
                and isinstance(part.get("text"), str)
                and part.keys() == {"type", "text"}
                for part in content
            ):
                raise PoolError(
                    "unsupported_feature", "Only text message parts are supported"
                )
        elif not isinstance(content, str) and not (
            content is None and role == "assistant" and message.get("tool_calls")
        ):
            raise PoolError(
                "invalid_request", "Messages require text or assistant tool calls"
            )
        if role == "tool" and not isinstance(message.get("tool_call_id"), str):
            raise PoolError("invalid_request", "Tool messages require a tool_call_id")
        if "tool_calls" in message and (
            role != "assistant" or not isinstance(message["tool_calls"], list)
        ):
            raise PoolError(
                "invalid_request", "Only assistant messages may contain tool calls"
            )
    if type(payload.get("stream", False)) is not bool:
        raise PoolError("invalid_request", "stream must be a boolean")
    if "stream_options" in payload:
        options = payload["stream_options"]
        if (
            not payload.get("stream")
            or not isinstance(options, dict)
            or options.keys() - {"include_usage"}
            or type(options.get("include_usage", False)) is not bool
        ):
            raise PoolError(
                "unsupported_feature",
                "Only include_usage is supported for streaming options",
            )
    if "tools" in payload:
        tools = payload["tools"]
        if (
            not isinstance(tools, list)
            or len(tools) > 64
            or not all(
                isinstance(tool, dict)
                and tool.get("type") == "function"
                and isinstance(tool.get("function"), dict)
                and isinstance(tool["function"].get("name"), str)
                for tool in tools
            )
        ):
            raise PoolError("invalid_request", "Supply up to 64 function tools")
    if type(payload.get("n", 1)) is not int or payload.get("n", 1) != 1:
        raise PoolError(
            "unsupported_feature", "Only one completion per request is supported"
        )
    if "max_completion_tokens" in payload:
        if "max_tokens" in payload:
            raise PoolError("invalid_request", "Specify one output token limit")
        payload["max_tokens"] = payload.pop("max_completion_tokens")
    if "max_tokens" in payload and (
        type(payload["max_tokens"]) is not int or payload["max_tokens"] <= 0
    ):
        raise PoolError(
            "invalid_request", "The output token limit must be a positive integer"
        )

    specialized = None
    if extension is not None:
        if (
            payload["model"] != AUTO
            or not isinstance(extension, dict)
            or extension.keys() != {"specialized"}
            or len(messages) != 1
            or messages[0]["role"] != "user"
            or payload.get("tools")
            or "tool_choice" in payload
        ):
            raise PoolError(
                "invalid_request",
                "Combined execution requires a fresh auto request and one specialized plan",
            )
        try:
            specialized = SpecialistRequest.model_validate(extension["specialized"])
        except ValidationError:
            raise PoolError(
                "invalid_request", "Invalid typed specialized request"
            ) from None
        if (
            specialized.preview
            or specialized.allow_partial
            or specialized.assistance != "off"
            or specialized.file_ref
            or specialized.file_refs
        ):
            raise PoolError(
                "invalid_request",
                "Combined requests require complete inline specialized execution",
            )
    return RequestEnvelope(
        request_id, specialized, payload, budget=ExecutionBudget(timeout)
    )


def _chat_response(document, id, *, streaming=False):
    if (
        not isinstance(document, dict)
        or not isinstance(document.get("choices"), list)
        or document.get("object")
        != ("chat.completion.chunk" if streaming else "chat.completion")
    ):
        raise PoolError(
            "backend_response", "The local runtime returned an invalid completion"
        )
    document["model"] = id
    return document


def _direct_completion(result, *, reply=None, usage=None):
    source = result.decision.source
    message = {"role": "assistant", "content": None}
    if source and source.tool_call:
        message["tool_calls"] = [source.tool_call]
    else:
        if reply is None:
            reply = source.reply if source else result.operations
        message["content"] = json.dumps(reply, ensure_ascii=False)
    return {
        "id": f"chatcmpl-{result.request_id}",
        "object": "chat.completion",
        "created": int(time.time()),
        "model": AUTO,
        "choices": [
            {
                "index": 0,
                "finish_reason": "tool_calls" if "tool_calls" in message else "stop",
                "message": message,
            }
        ],
        "usage": usage
        or {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
    }


def _with_provenance(document, result):
    if result.decision.mode == "combined":
        document["model_pool"] = {
            "schema_version": 1,
            "operations": [
                {"capability": op["capability"], "provenance": op["provenance"]}
                for op in result.operations
            ],
        }
    return document


def _event(data):
    return (
        b"data: "
        + json.dumps(
            data, ensure_ascii=True, separators=(",", ":"), allow_nan=False
        ).encode()
        + b"\n\n"
    )


async def _local_completion(document, chat, headers, scope, receive, send):
    if not chat.get("stream"):
        await JSONResponse(document, headers=headers)(scope, receive, send)
        return
    headers.update({"content-type": "text/event-stream", "cache-control": "no-cache"})
    await send(
        {
            "type": "http.response.start",
            "status": 200,
            "headers": [
                (name.encode(), value.encode()) for name, value in headers.items()
            ],
        }
    )
    base = {key: document[key] for key in ("id", "created", "model")}
    base["object"] = "chat.completion.chunk"
    choice = document["choices"][0]
    delta = choice["message"].copy()
    if "tool_calls" in delta:
        delta["tool_calls"] = [
            dict(call, index=i) for i, call in enumerate(delta["tool_calls"])
        ]
    for fields in (
        {"delta": delta, "finish_reason": None},
        {"delta": {}, "finish_reason": choice["finish_reason"]},
    ):
        await send(
            {
                "type": "http.response.body",
                "more_body": True,
                "body": _event({**base, "choices": [dict(fields, index=0)]}),
            }
        )
    if chat.get("stream_options", {}).get("include_usage"):
        await send(
            {
                "type": "http.response.body",
                "more_body": True,
                "body": _event({**base, "choices": [], "usage": document["usage"]}),
            }
        )
    await send({"type": "http.response.body", "body": b"data: [DONE]\n\n"})


async def _stream(response, result, model_id, send):
    started = time.monotonic()
    buffer = bytearray()
    data = []
    first = True
    event_bytes = 0
    async for chunk in response.aiter_bytes():
        buffer.extend(chunk)
        while b"\n" in buffer:
            end = buffer.index(b"\n")
            line = bytes(buffer[:end]).rstrip(b"\r")
            del buffer[: end + 1]
            if len(line) > MAX_BODY:
                raise PoolError(
                    "backend_response",
                    "The local runtime stream line exceeds its size limit",
                )
            if line.startswith(b"data:"):
                data.append(line[5:].lstrip(b" "))
                event_bytes += len(line) + 1
                if event_bytes > MAX_BODY:
                    raise PoolError(
                        "backend_response",
                        "The local runtime stream event exceeds its size limit",
                    )
            elif not line and data:
                raw = b"\n".join(data)
                data.clear()
                event_bytes = 0
                if raw == b"[DONE]":
                    await send(
                        {"type": "http.response.body", "body": b"data: [DONE]\n\n"}
                    )
                    return
                document = _chat_response(decode(raw), model_id, streaming=True)
                if first:
                    LOG.info(
                        "id=%s first_chunk_ms=%.3f",
                        result.request_id,
                        (time.monotonic() - started) * 1000,
                    )
                    _with_provenance(document, result)
                    first = False
                await send(
                    {
                        "type": "http.response.body",
                        "body": _event(document),
                        "more_body": True,
                    }
                )
        if len(buffer) + event_bytes > MAX_BODY:
            raise PoolError(
                "backend_response",
                "The local runtime stream event exceeds its size limit",
            )
    raise PoolError("backend_response", "The local runtime closed an incomplete stream")


async def _wait_disconnect(receive):
    while (await receive())["type"] != "http.disconnect":
        pass


class InferenceAPI:
    def __init__(self, config, client):
        self.pool = LLMPool(config, client)
        self.router = Router(llm=self.pool, source_tool=config.auto_source_tool)
        self.timeout = config.timeout_seconds

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            raise RuntimeError("Only HTTP is supported")
        request_id = uuid4().hex
        request = Request(scope, receive)
        started = False

        async def send_response(message):
            nonlocal started
            if message["type"] == "http.response.start":
                message["headers"].append((b"x-request-id", request_id.encode()))
                started = True
            await send(message)

        try:
            if request.headers.get("origin") or request.url.hostname not in (
                "localhost",
                "127.0.0.1",
                "::1",
            ):
                raise PoolError(
                    "forbidden_origin",
                    "Only local non-browser clients may access inference",
                )
            if HOP_HEADER in request.headers:
                raise PoolError(
                    "recursive_request",
                    "A Model-Pool instance cannot serve as its own backend",
                )
            path, method = scope["path"], scope["method"]
            envelope = None
            if path == "/v1/chat/completions" and method == "POST":
                loop = asyncio.get_running_loop()
                deadline = loop.time() + self.timeout
                async with asyncio.timeout_at(deadline):
                    body = bytearray()
                    async for chunk in request.stream():
                        if len(body) + len(chunk) > MAX_BODY:
                            raise PoolError("body_too_large", "Chat body exceeds 2 MiB")
                        body.extend(chunk)
                    try:
                        payload = decode(body)
                    except PoolError:
                        raise PoolError(
                            "invalid_request", "Invalid JSON request"
                        ) from None
                    envelope = _read_chat(
                        payload, request_id, max(0, deadline - loop.time())
                    )
            elif path == "/v1/models":
                if method != "GET":
                    raise PoolError(
                        "method_not_allowed", "Unsupported method for this endpoint"
                    )
            elif path == "/v1/chat/completions":
                raise PoolError(
                    "method_not_allowed", "Unsupported method for this endpoint"
                )
            else:
                raise PoolError("not_found", "Unknown inference endpoint")
            work = asyncio.create_task(
                self._respond(envelope, scope, receive, send_response)
            )
            disconnected = asyncio.create_task(_wait_disconnect(receive))
            try:
                done, _ = await asyncio.wait(
                    (work, disconnected), return_when=asyncio.FIRST_COMPLETED
                )
                if work in done:
                    await work
            finally:
                disconnected.cancel()
                work.cancel()
                await asyncio.gather(disconnected, work, return_exceptions=True)
            return
        except (ClientDisconnect, ConnectionError):
            return
        except TimeoutError:
            error = PoolError("timeout", "Inference deadline exceeded")
        except PoolError as exc:
            error = exc
        except Exception as exc:
            LOG.error("id=%s failure_type=%s", request_id, type(exc).__name__)
            error = PoolError("inference_failure", "Inference failed")
        status, payload = _error(error)
        LOG.info("id=%s error=%s", request_id, error.code)
        with suppress(ConnectionError):
            if started:
                await send({"type": "http.response.body", "body": _event(payload)})
            else:
                await JSONResponse(payload, status_code=status)(
                    scope, receive, send_response
                )

    async def _respond(self, envelope, scope, receive, send):
        if envelope is None:
            async with asyncio.timeout(self.timeout):
                data = [
                    {
                        "id": id,
                        "object": "model",
                        "created": 0,
                        "owned_by": "model-pool",
                    }
                    for id in await self.pool.list_models()
                ]
            await JSONResponse({"object": "list", "data": data})(scope, receive, send)
            return
        async with self.router.open_chat(envelope) as (result, completion):
            headers = {
                "x-model-pool-route": result.decision.mode,
                "x-model-pool-reason": result.decision.reason,
            }
            if completion is None:
                await _local_completion(
                    _direct_completion(result),
                    envelope.chat,
                    headers,
                    scope,
                    receive,
                    send,
                )
                return
            response, state = completion
            headers["x-model-pool-provider"] = result.decision.provider
            if state.revision:
                headers["x-model-pool-revision"] = state.revision
            if result.decision.source:
                from .auto_sources import select_excerpts

                document = _chat_response(decode(await body_bytes(response)), AUTO)
                choices = document["choices"]
                message = (
                    choices[0].get("message")
                    if choices and isinstance(choices[0], dict)
                    else None
                )
                answer = select_excerpts(
                    message.get("content") if isinstance(message, dict) else None,
                    result.decision.source.excerpts,
                )
                await _local_completion(
                    _direct_completion(
                        result, reply=answer, usage=document.get("usage")
                    ),
                    envelope.chat,
                    headers,
                    scope,
                    receive,
                    send,
                )
            elif envelope.chat.get("stream"):
                if not response.headers.get("content-type", "").startswith(
                    "text/event-stream"
                ):
                    raise PoolError(
                        "backend_response",
                        "The local runtime did not return an event stream",
                    )
                headers.update(
                    {"content-type": "text/event-stream", "cache-control": "no-cache"}
                )
                await send(
                    {
                        "type": "http.response.start",
                        "status": 200,
                        "headers": [
                            (name.encode(), value.encode())
                            for name, value in headers.items()
                        ],
                    }
                )
                await _stream(response, result, envelope.chat["model"], send)
            else:
                document = _chat_response(
                    decode(await body_bytes(response)), envelope.chat["model"]
                )
                await JSONResponse(_with_provenance(document, result), headers=headers)(
                    scope, receive, send
                )


def serve(config_path: Path, port: int):
    try:
        with config_path.open("rb") as file:
            data = file.read(MAX_BODY + 1)
            if len(data) > MAX_BODY:
                raise PoolError(
                    "invalid_config", "Inference configuration exceeds its size limit"
                )
            config = Config.model_validate_json(data, strict=True)
    except (OSError, ValidationError):
        raise PoolError(
            "invalid_config",
            "Could not read the inference configuration; check its path and schema",
        ) from None
    if any(
        model.url("/").split("/")[2] == f"127.0.0.1:{port}" for model in config.models
    ):
        raise PoolError(
            "invalid_config",
            "The inference listener cannot also be its upstream endpoint",
        )

    async def run():
        async with httpx.AsyncClient(trust_env=False) as client:
            application = InferenceAPI(config, client)
            server = uvicorn.Server(
                uvicorn.Config(
                    application,
                    host="127.0.0.1",
                    port=port,
                    lifespan="off",
                    access_log=False,
                    ws="none",
                    limit_concurrency=32,
                    timeout_graceful_shutdown=5,
                )
            )
            await server.serve()

    asyncio.run(run())
