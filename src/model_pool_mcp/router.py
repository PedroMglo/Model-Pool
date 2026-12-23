"""One pool dispatcher using the existing specialist graph and resource admission."""

import asyncio
import logging
import os
import re
import threading
import time
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from typing import ClassVar, Literal
from uuid import uuid4

from .contracts import AskRequest, PoolError, Request

METRICS = logging.getLogger("model_pool")
METRICS.setLevel(logging.WARNING)
LOG = METRICS.getChild("routing")
AUTO = "auto"
DIRECT = re.compile(
    r"Inspect Python syntax and symbols:\n```python\n(.+?)\n```", re.DOTALL
)


def configure_metrics():
    if os.getenv("MODEL_POOL_METRICS") == "1" and not METRICS.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(name)s %(message)s"))
        METRICS.addHandler(handler)
        METRICS.propagate = False
        METRICS.setLevel(logging.INFO)


@dataclass(frozen=True)
class ExecutionBudget:
    timeout_seconds: float | None = None  # MCP retains its existing policy deadlines.
    parallel: bool = False


@dataclass(frozen=True)
class RequestEnvelope:
    schema_version: ClassVar[int] = 1
    request_id: str = field(default_factory=lambda: uuid4().hex)
    specialized: Request | AskRequest | None = None
    chat: dict | None = None
    budget: ExecutionBudget = field(default_factory=ExecutionBudget)


@dataclass(frozen=True)
class Decision:
    mode: Literal["specialized", "llm", "combined"]
    reason: str
    steps: tuple[str, ...] = ()
    provider: str | None = None
    fallback: str | None = None
    specialized: Request | AskRequest | None = field(default=None, repr=False)


@dataclass
class Result:
    schema_version: ClassVar[int] = 1
    request_id: str
    decision: Decision
    payload: dict | None = None

    @property
    def operations(self):
        return self.payload.get("operations", ()) if self.payload else ()


class Router:
    def __init__(self, executor=None, llm=None):
        self.executor = executor
        self.llm = llm

    def decide(self, request: RequestEnvelope) -> Decision:
        if request.budget.parallel:
            raise PoolError(
                "parallel_unavailable",
                "Parallel execution requires verified independent resource budgets",
            )
        chat = request.chat
        specialized = request.specialized
        if chat is None:
            if specialized is None:
                raise PoolError("invalid_request", "Select an execution capability")
            steps = (
                tuple(specialized.capabilities)
                if isinstance(specialized, Request)
                else ()
            )
            return Decision(
                "specialized",
                "explicit_capability" if steps else "specialist_rules",
                steps,
                specialized=specialized,
            )

        if self.llm is None:
            raise PoolError("model_unavailable", "The LLM pool is disabled")
        selected = chat["model"]
        if specialized is not None:
            if (
                selected != AUTO
                or not isinstance(specialized, Request)
                or not specialized.capabilities
            ):
                raise PoolError(
                    "invalid_request",
                    "Combined execution requires auto and explicit capabilities",
                )
            model = self.llm.select(AUTO)
            self.llm.check_features(model, chat)
            return Decision(
                "combined",
                "explicit_specialized_context",
                tuple(specialized.capabilities),
                model.id,
                specialized=specialized,
            )
        if selected == AUTO and self.llm.auto:
            code = self.direct_code(chat)
            if code is not None:
                direct = Request(capabilities=["inspect_python"], inputs={"code": code})
                return Decision(
                    "specialized",
                    "complete_read_only_template",
                    ("inspect_python",),
                    specialized=direct,
                )
        model = self.llm.select(selected)
        self.llm.check_features(model, chat)
        if selected == AUTO:
            return Decision(
                "llm",
                "configured_auto_model",
                provider=model.id,
                fallback="no_direct_match",
            )
        return Decision("llm", "explicit_model", provider=model.id)

    @staticmethod
    def direct_code(chat: dict) -> str | None:
        # Keep all instructions, history, tools and generation controls on the model path.
        if chat.keys() - {"model", "messages", "stream"} or chat.get("stream"):
            return None
        messages = chat["messages"]
        if len(messages) != 1:
            return None
        message = messages[0]
        if message.keys() != {"role", "content"} or message["role"] != "user":
            return None
        content = message["content"]
        if not isinstance(content, str) or len(content) > 4000:
            return None
        match = DIRECT.fullmatch(content)
        if match and "```" not in match[1]:
            return match[1]
        return None

    def _execute(self, decision, **options):
        if self.executor is not None:
            return self.executor(decision.specialized, **options)
        from .daily import execute_specialized

        return execute_specialized(decision.specialized, **options)

    @staticmethod
    def _log(result, route_ns, lock_ns, execution_ns, outcome, cpu_ns):
        if not LOG.isEnabledFor(logging.INFO):
            return
        from psutil import Process

        stats = result.payload.get("execution", {}) if result.payload else {}
        decision = result.decision
        LOG.info(
            "id=%s mode=%s reason=%s executor=%s fallback=%s outcome=%s "
            "route_ms=%.3f lock_ms=%s execution_ms=%.3f route_cpu_ms=%.3f rss_kib=%d worker_peak_rss_kib=%s",
            result.request_id,
            decision.mode,
            decision.reason,
            decision.provider or decision.steps,
            decision.fallback,
            outcome,
            route_ns / 1e6,
            round(lock_ns / 1e6, 3) if lock_ns is not None else None,
            execution_ns / 1e6,
            cpu_ns / 1e6,
            Process().memory_info().rss // 1024,
            stats.get("peak_tree_rss_kib"),
        )

    def specialized(self, request, **options):
        if not LOG.isEnabledFor(logging.INFO):
            return self._execute(self.decide(request), **options)
        started = time.perf_counter_ns()
        cpu_start = time.thread_time_ns()
        result = Result(request.request_id, self.decide(request))
        routed = time.perf_counter_ns()
        cpu_ns = time.thread_time_ns() - cpu_start
        result.payload = self._execute(result.decision, **options)
        self._log(
            result,
            routed - started,
            None,
            time.perf_counter_ns() - routed,
            result.payload["status"],
            cpu_ns,
        )
        return result.payload

    async def _chat_specialist(self, result):
        # The reservation outlives cancellation until the existing worker has been reaped.
        cancelled = threading.Event()
        task = asyncio.create_task(
            asyncio.to_thread(
                self._execute, result.decision, cancelled=cancelled, reserved=True
            )
        )
        try:
            result.payload = await asyncio.shield(task)
        except asyncio.CancelledError:
            cancelled.set()
            with suppress(PoolError):
                await task
            raise
        if result.payload["status"] != "ok":
            code = result.payload.get("error", {}).get("code", "specialized_abstention")
            raise PoolError(
                code, "The specialized plan could not supply a complete result"
            )

    @asynccontextmanager
    async def open_chat(self, request):
        from .service import execution_slot, get_int

        started = time.perf_counter_ns()
        cpu_start = time.thread_time_ns()
        decision = self.decide(request)
        result = Result(request.request_id, decision)
        routed = time.perf_counter_ns()
        cpu_ns = time.thread_time_ns() - cpu_start
        admitted = None
        outcome = "error"
        try:
            host_timeout = get_int("MODEL_POOL_REQUEST_SECONDS", 420, 1, 1200)
            limit = request.budget.timeout_seconds
            async with asyncio.timeout(
                min(host_timeout, limit) if limit is not None else host_timeout
            ):
                with execution_slot():
                    admitted = time.perf_counter_ns()
                    if decision.specialized is not None:
                        await self._chat_specialist(result)
                    if decision.provider is None:
                        yield result, None
                    else:
                        evidence = (
                            None
                            if result.payload is None
                            else {
                                key: result.payload[key]
                                for key in (
                                    "result",
                                    "operations",
                                    "evidence",
                                    "result_evidence",
                                )
                                if key in result.payload
                            }
                        )
                        async with self.llm.open(
                            decision.provider,
                            request.chat,
                            evidence,
                            request.request_id,
                        ) as completion:
                            yield result, completion
                    outcome = "ok"
        except PoolError as exc:
            outcome = exc.code
            raise
        except (TimeoutError, asyncio.CancelledError) as exc:
            outcome = "timeout" if isinstance(exc, TimeoutError) else "cancelled"
            raise
        finally:
            ended = time.perf_counter_ns()
            self._log(
                result,
                routed - started,
                (admitted or ended) - routed,
                ended - (admitted or ended),
                outcome,
                cpu_ns,
            )


SPECIALIZED_ROUTER = Router()
