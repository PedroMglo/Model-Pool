"""One bounded question over explicit file grants. No storage or generation."""

import csv
import hashlib
import math
import os
import re
import time
from contextlib import ExitStack
from typing import Annotated, Literal

from pydantic import Field, StringConstraints, model_validator

from .contracts import FileRef, MediaMillis, Policy, RecordWindow, Request, SheetWindow
from .decisions import AUDIO, IMAGE, TEXT, VIDEO
from .errors import PoolError
from .graph import TEXT_FILE_BYTES
from .knowledge import _errors
from .knowledge_contracts import Contract, Excerpt, Language, Page, SourceReference
from .native import require
from .policy import admitted_request, check_profile, limits
from .references import recheck_grant, selected
from .service import execute, execution_slot

FORMATS = AUDIO | IMAGE | TEXT | VIDEO | {"pdf", "docx", "xlsx", "pptx"}
SOURCE_LIMITS = {
    "sources": 4,
    "total_bytes": 1024**3,
    "pdf_pages_per_source": 32,
    "media_ms_per_source": 300_000,
    "chunks": 512,
    "text_characters": 192_000,
    "visual_candidates": 256,
    "required_terms_per_source": 8,
}


def literal_field_pattern(label):
    return re.compile(
        r"[ \t]*" + re.escape(label) + r"[ \t]*:[ \t]*(\S(?:.*\S)?)[ \t]*"
    )


class GrantedSource(Contract):
    file_ref: FileRef
    pages: tuple[Page, Page] | None = None
    media_window_ms: tuple[MediaMillis, MediaMillis] | None = None
    record_window: RecordWindow | None = None
    sheet_window: SheetWindow | None = None
    required_terms: list[
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=96)
        ]
    ] = Field(
        default_factory=list, max_length=SOURCE_LIMITS["required_terms_per_source"]
    )
    require_unique: bool = Field(default=False, strict=True)

    @model_validator(mode="after")
    def check_range(self):
        if self.required_terms or self.require_unique:
            from .source_ranking import normalized

            terms = {normalized(term) for term in self.required_terms}
            if (
                not terms
                or len(terms) != len(self.required_terms)
                or any(not any(ch.isalnum() for ch in t) for t in terms)
            ):
                raise ValueError(
                    "Supply distinct, non-empty literal terms for this source"
                )
        if (
            sum(
                v is not None
                for v in (
                    self.pages,
                    self.media_window_ms,
                    self.record_window,
                    self.sheet_window,
                )
            )
            > 1
        ):
            raise ValueError("Select one source region")
        if (
            self.pages
            and not 1
            <= self.pages[1] - self.pages[0] + 1
            <= SOURCE_LIMITS["pdf_pages_per_source"]
        ):
            raise ValueError("Invalid page range")
        if (
            self.media_window_ms
            and not 0
            < self.media_window_ms[1] - self.media_window_ms[0]
            <= SOURCE_LIMITS["media_ms_per_source"]
        ):
            raise ValueError("Invalid time window")
        return self

    def accepts(self, ext):
        return (
            ext in FORMATS
            and (not self.pages or ext == "pdf")
            and (not self.media_window_ms or ext in AUDIO | VIDEO)
            and (not self.record_window or ext in {"csv", "tsv"})
            and (not self.sheet_window or ext == "xlsx")
        )


class SourceQuestion(Contract):
    schema_version: Literal[1] = 1
    question: Excerpt
    sources: list[GrantedSource] = Field(min_length=1, max_length=4)
    language: Language = "multilingual"
    strategy: Literal["hybrid", "lexical"] = "hybrid"
    selection: Literal["shared", "per_source"] = "shared"
    limit: int = Field(default=5, ge=1, le=16, strict=True)
    policy: Policy = Field(default_factory=Policy)
    literal_field: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=1, max_length=96)
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def check_sources(self):
        if not self.question.strip() or len({s.file_ref for s in self.sources}) != len(
            self.sources
        ):
            raise ValueError("Supply a nonblank question and distinct grants")
        if self.limit < sum(bool(s.required_terms) for s in self.sources):
            raise ValueError("Provide at least one result slot per required source")
        if self.literal_field is not None and (
            self.strategy != "lexical"
            or any(s.required_terms for s in self.sources)
            or not re.fullmatch(r"[^:\r\n\x00-\x1f]+", self.literal_field)
        ):
            raise ValueError(
                "Literal fields require lexical reading and a single label"
            )
        return self


class QuestionRun:
    """Charge all subrequests to one wall deadline and one step allowance."""

    def __init__(self, request, cancelled):
        self.request = request
        self.policy = request.policy
        self.cancelled = cancelled
        self.limits = limits(self.policy)
        self.start = time.monotonic()
        self.deadline = self.start + self.limits["budget_seconds"]
        self.active = []
        self.remaining = self.policy.max_steps
        self.costs = []
        self.coverage = []
        self.gaps = []
        self.texts = []
        self.frames = []
        self.detections = []
        self.characters = 0
        self.field_sources = set()
        self.field_matches = []
        self.field_pattern = (
            literal_field_pattern(request.literal_field)
            if request.literal_field is not None
            else None
        )

    def read_literal_field(self, source, body, derivation, offset):
        if derivation != "native_text":
            self.gap("literal_field", "non_native_projection")
            return
        self.field_sources.add(source.source_id)
        for line in body.splitlines(keepends=True):
            quote = line.rstrip("\r\n")
            match = self.field_pattern.fullmatch(quote)
            if match:
                require(len(quote) <= 480, "output_limit")
                require(
                    len(self.field_matches) < SOURCE_LIMITS["chunks"], "output_limit"
                )
                self.field_matches.append(
                    {
                        "value": match[1],
                        "quote": quote,
                        "start": offset,
                        "end": offset + len(quote),
                        "source": source.model_dump(exclude_none=True),
                    }
                )
            offset += len(line)

    def literal_result(self):
        complete = not self.gaps and len(self.field_sources) == len(
            self.request.sources
        )
        values = {entry["value"] for entry in self.field_matches}
        status = (
            "conflict"
            if len(values) > 1
            else "verified"
            if complete and values
            else "insufficient"
        )
        return {
            "status": "ok" if status == "verified" else "abstain",
            "hits": [],
            "literal_field": {
                "label": self.request.literal_field,
                "status": status,
                "matches": self.field_matches[: self.request.limit],
                "coverage_complete": complete,
            },
        }

    def check(self):
        for src, stream, _ in self.active:
            recheck_grant(src.file_ref, stream)
        if time.monotonic() >= self.deadline or (
            self.cancelled is not None and self.cancelled.is_set()
        ):
            raise PoolError(
                "deadline_or_cancelled", "Source question expired or cancelled"
            )

    def options(self):
        self.check()
        require(self.remaining > 0, "step_budget")
        seconds = math.ceil(self.deadline - time.monotonic())
        require(seconds > 0, "deadline_or_cancelled")
        return self.policy.model_copy(
            update={"max_seconds": seconds, "max_steps": self.remaining}
        )

    def charge(self, capability, out):
        self.check()
        cost = out.get("execution") or {}
        steps = max(1, cost.get("steps_used", 1))
        require(steps <= self.remaining, "step_budget")
        self.remaining -= steps
        self.costs.append(
            {
                "capability": capability,
                "status": out["status"],
                "steps": steps,
                "elapsed_ms": cost.get("elapsed_ms"),
                "models_loaded": cost.get("models_loaded"),
                "peak_tree_rss_kib": cost.get("peak_tree_rss_kib"),
            }
        )

    def native_slot(self):
        return execution_slot(
            native=self.limits["native_slot"],
            check=self.check,
            **{
                k: self.limits[k] for k in ("wait_ms", "queue_ms", "queue_per_consumer")
            },
        )

    def analyze(self, capability, ref=None, *, optional=(), **inputs):
        req = Request(
            capabilities=[capability],
            file_ref=ref,
            inputs=inputs,
            language=self.request.language,
            policy=self.options(),
            allow_partial=True,
        )
        out = execute(req, cancelled=self.cancelled)
        self.charge(capability, out)
        for error in _errors(out):
            code = error.get("code", "unavailable")
            if code not in optional and not (
                capability == "analyze_video"
                and out.get("result")
                and code
                in {
                    "empty_result",
                    "provider_unavailable",
                    "inference_failed",
                    "load_failed",
                    "transcription_failed",
                    "no_audio",
                }
            ):
                raise PoolError(code, "A source operation failed")
            if capability in ("detect_objects", "ocr") and code == "empty_result":
                # A detector can finish with zero labels on a text-only
                # image. Record the empty observation independently.
                self.coverage[-1].setdefault("empty_observations", []).append(
                    capability
                )
            elif ref is None:
                self.gaps.append(
                    {"source_id": "query", "component": capability, "code": code}
                )
            else:
                self.gap(
                    error.get("component", capability),
                    code,
                    **(
                        {"window": inputs["media_window_ms"]}
                        if "media_window_ms" in inputs
                        else {}
                    ),
                )
        if out["status"] != "ok" and not _errors(out):
            raise PoolError("incomplete_operation", "A source operation did not finish")
        return req, out

    def gap(self, what, code, **where):
        self.gaps.append(
            {
                "source_id": self.coverage[-1]["source_id"],
                "component": what,
                "code": code,
                **where,
            }
        )

    def open(self, stack):
        total = 0
        for spec in self.request.sources:
            stream, ext = stack.enter_context(selected(token=spec.file_ref))
            require(spec.accepts(ext), "unsupported_combination")
            size = os.fstat(stream.fileno()).st_size
            total += size
            require(total <= SOURCE_LIMITS["total_bytes"], "input_limit")
            if ext in TEXT - {"csv", "tsv"}:
                require(size <= TEXT_FILE_BYTES, "input_limit")
            if ext in IMAGE | {"docx", "pptx", "xlsx"}:
                require(size <= 16 * 1024**2, "input_limit")
            if ext in {"csv", "tsv"}:
                require(size <= 64 * 1024**2, "input_limit")
            self.active.append((spec, stream, ext))
        self.check()

    def read(self):
        from .source_readers import read_source

        seen = {}
        for index, (spec, stream, ext) in enumerate(self.active, 1):
            self.check()
            with self.native_slot():
                self.check()
                digest = hashlib.sha256()
                while block := stream.read(1024**2):
                    self.check()
                    digest.update(block)
                stream.seek(0)
            source = SourceReference(
                source_id=f"source-{index}",
                revision=digest.hexdigest(),
                parent_id=f"source-{index}",
                provenance={"format": ext},
            )
            self.coverage.append(
                {
                    "source_id": source.source_id,
                    "revision": source.revision,
                    "format": ext,
                }
            )
            previous = seen.setdefault(source.revision, source.source_id)
            if previous != source.source_id:
                self.coverage[-1]["identical_content_as"] = previous
            first = len(self.texts)
            start = len(self.frames)
            read_source(self, spec, source, stream, ext)
            self.coverage[-1].update(
                text_chunks=len(self.texts) - first,
                visual_candidates=len(self.frames) - start,
            )
            if (
                first == len(self.texts)
                and start == len(self.frames)
                and source.source_id not in self.field_sources
            ):
                self.gap("source", "no_usable_evidence")

    def receipt(self):
        return {
            "steps_used": self.policy.max_steps - self.remaining,
            "operations": self.costs,
            "elapsed_ms": round((time.monotonic() - self.start) * 1000),
            "peak_tree_rss_kib": max(
                (op["peak_tree_rss_kib"] or 0 for op in self.costs), default=0
            ),
            "generative_calls": 0,
        }


def ask_sources(request: SourceQuestion, *, cancelled=None):
    """Match one question against the current versions of up to four local sources."""
    from .source_ranking import match

    request = admitted_request(request)
    require(request.policy.risk == "standard", "independent_verification_unavailable")
    require(request.policy.minimum_quality == "experimental", "quality_threshold")
    require("literal" not in request.policy.exclude, "excluded")
    if request.strategy == "hybrid":
        require(
            not {"embed", "semantic"}.intersection(request.policy.exclude), "excluded"
        )
    run = QuestionRun(request, cancelled)
    try:
        run.check()
        check_profile(run.policy)
        with ExitStack() as stack:
            run.open(stack)
            run.read()
            result = run.literal_result() if run.field_pattern else match(run)
            run.check()
            check_profile(run.policy)
        # ExitStack rechecks every grant and file identity after the final model.
        run.active.clear()
        run.check()
    except (OSError, ValueError, csv.Error) as exc:
        raise PoolError(
            "invalid_input", "Unable to read or project the selected sources"
        ) from exc
    return {
        "schema_version": 1,
        **result,
        "sources": run.coverage,
        "gaps": run.gaps,
        "execution": run.receipt(),
        "limitations": [
            "Literal fields represent complete native text within the selected scope only.",
            "An absent literal field does not establish that the concept is absent.",
        ]
        if request.literal_field is not None
        else [
            "Ranked evidence only. A matching term, score or observation does not verify an answer.",
            "Video uses sampled frames. OCR, detection and speech can miss content or substitute words.",
            "Time intervals, pages and records address the selected source. Absence of a hit does not establish absence in the source.",
        ],
    }
