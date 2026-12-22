"""One decision and execution path for ask over CLI and MCP."""

import base64
import csv
import re
import time
from contextlib import ExitStack
from functools import cached_property

from . import __version__, native, service
from .contracts import (
    AskRequest,
    Inputs,
    PoolError,
    Request,
    ReservedCheck,
    UnanimityCheck,
)
from .decisions import AUDIO, AUDIO_FIELDS, CODE, COMPONENT, IMAGE, TEXT, VIDEO, decide
from .families import FAMILY, describe_providers, review_cost, review_encoders
from .graph import (
    FORMATS,
    GOALS,
    NATIVE,
    PROVIDERS,
    TEXT_GOALS,
    TEXT_PROOFS,
    Trace,
    compile_graph,
    independently_verify,
    validate,
    validate_text_source,
    verify_line,
    verify_recount,
    verify_written_equations,
)
from .native import require
from .planner import REQUIRED
from .policy import admitted_request, check_profile, limits, provider_floor
from .presentation import QUESTIONS, append_issues, render
from .references import recheck_grant, selected
from .search import (
    align,
    passages_for_search,
    preview_alignment,
    reserve_claim,
    retrieval_query,
    verify_claim,
)
from .service import execution_slot


class Run:
    def __init__(
        self,
        req,
        stream,
        ext,
        cancelled=None,
        *,
        structured=None,
        diagnostics=False,
        trace=None,
        budget=None,
        index=0,
    ):
        self.limits = limits(req.policy) if budget is None else budget
        self.trace = trace or Trace(
            req.policy, cancelled, time.monotonic() + self.limits["budget_seconds"]
        )
        self.cancelled = cancelled
        self.req = req
        self.stream = stream
        self.ext = ext or req.inputs.file_type
        self.d = decide(req.instruction, self.ext, req.inputs)
        self.data = req.inputs
        self.history_window = None
        self.structured = structured
        self.diagnostics = diagnostics
        self.index = index
        self.image_text = req.policy.include_image_text or bool(
            re.search(
                r"\b(?:including images?|including (?:differences |text )?in (?:the )?images|incluindo (?:diferencas |texto )?(?:que estejam )?(?:nas |em )?imagens)\b",
                self.d.positive,
            )
        )
        self.sources = [self]
        self.grants = ()
        self.pdf_pages = None
        self.cache = {}
        self.ids = {}
        self.outcomes = {}
        self.deps = []
        self.operations = self.trace.operations
        self.errors = self.trace.errors
        self.deadline = self.trace.deadline
        self.language = self.d.language
        self.explicit = structured.capabilities if structured else []
        self.denied = set(req.policy.exclude) | {
            PROVIDERS.get(k, k) for k in self.d.excluded if k != "semantic"
        }
        self.d.excluded.update(GOALS.get(k, k) for k in self.denied)
        if "embed" in self.denied:
            self.denied.add("embed_code")
        if "classify" in self.denied:
            self.denied.add("classify_intent")
        if "code" in self.denied:
            self.denied.update(("inspect_python", "inspect_code"))
        if structured and "language" in structured.model_fields_set:
            self.language = structured.language
        if stream:
            require(
                not (
                    self.data.file_type
                    or self.data.file_b64
                    or self.data.code
                    or self.data.text
                ),
                "conflicting_sources",
            )
            require(
                ext in TEXT | IMAGE | VIDEO | AUDIO | {"pdf", "docx", "xlsx", "pptx"},
                "unsupported_format",
            )
            if ext not in TEXT:
                self.data = self.data.model_copy(update={"file_type": ext})
        if self.ext and not stream:
            require(self.data.file_b64, "file")

    def prepare(self):
        data = self.data
        self.inline_system = None
        goals = self.explicit or self.d.goals
        if data.text_recount or data.literal_with:
            validate_text_source(self, goals)
        if data.claim_pairs:
            require(
                goals in (["verify_claim"], ["verify"])
                and not self.ext
                and self.d.verification == {}
                and not self.d.arguments,
                "unsupported_combination",
            )
            require(len(data.claim_pairs) <= self.req.policy.max_steps, "step_budget")
        if "verify_claim" in goals or "verify" in goals:
            bound = self.d.verification
            require(bound is not None, "ambiguous")
            for key, value in bound.items():
                require(getattr(data, key) in (None, value), "conflict")
            if "evidence" in bound:
                if data.passages:
                    require("rerank" in goals or "semantic" in goals, "conflict")
                if self.ext:
                    require(len(goals) > 1, "conflict")
            self.data = data = data.model_copy(update=bound)
            self.d.query = data.query
            require(
                all(v is None or v.strip() for v in (data.claim, data.evidence)),
                "missing_inputs",
            )
        if "classify_intent" in goals:
            require(len(set(data.labels)) == len(data.labels), "invalid_input")
            if self.d.arguments:
                # Only a single quoted operand, explicitly bound to the intent.
                bound = re.search(
                    r"\b(?:intent|intencao)\s*(?:(?:of|de|do pedido|da mensagem)\s+|:\s*)?__arg(\d+)__",
                    self.d.positive,
                )
                if bound or goals == ["classify_intent"]:
                    require(
                        goals == ["classify_intent"]
                        and bound
                        and bound[1] == "0"
                        and len(self.d.arguments) == 1,
                        "ambiguous",
                    )
                    text = self.d.arguments[0]
                    require(not self.ext and data.text in (None, text), "conflict")
                    self.data = data = data.model_copy(update={"text": text})
            if not (data.text or "").strip():
                if self.explicit:
                    raise PoolError("missing_inputs", "classify_intent needs text")
                self.d.goals.remove("classify_intent")
                self.d.pending["classify_intent"] = "intent_text"
                self.d.missing.append("intent_text")
        if self.ext == "pdf":
            # An explicit capability must not erase a conflicting page selection.
            if self.explicit and self.explicit != ["count_pages"]:
                require("page" not in self.d.missing, "page")
            if self.d.page is not None and "page" in data.model_fields_set:
                require(self.d.page == data.page, "conflict")
            if self.explicit == ["read_page"] and self.d.page is None:
                self.d.page = data.page
            if (
                "literal" in (self.explicit or self.d.goals)
                and data.query
                and self.d.arguments
                and "verify" not in goals
                and "verify_claim" not in goals
            ):
                require(set(self.d.arguments) == {data.query}, "conflict")
        if data.page_order == "rows":
            require(
                self.ext == "pdf"
                and len(self.sources) == 1
                and list(self.explicit or self.d.goals) in (["read_page"], ["read"])
                and not self.image_text,
                "unsupported_combination",
            )
        if data.invoice_currency is not None:
            require(
                "invoice" in (self.explicit or self.d.goals), "unsupported_combination"
            )
        if data.table_summary is not None:
            require(
                (self.explicit or self.d.goals) == ["stats"]
                and len(self.sources) == 1
                and self.ext in ("csv", "tsv")
                and self.stream is not None
                and not (data.values or data.matrix),
                "unsupported_combination",
            )
            require(
                not re.search(
                    r"[<>=]|\b(?:group\w* by|agrupa\w* por|filtr\w*|filter\w*|top|where|onde|sort\w*|ordena\w*)\b",
                    self.d.positive,
                ),
                "conflicting_sources",
            )
        if data.scenario_bounds is not None or data.alert_costs is not None:
            require(
                bool(
                    set(self.explicit or self.d.goals) & {"forecast", "capacity_plan"}
                ),
                "unsupported_combination",
            )
        if data.forecast_history:
            goals = self.explicit or self.d.goals
            require(
                goals and set(goals) <= {"forecast", "capacity_plan"} and not self.ext,
                "unsupported_combination",
            )
            history = data.forecast_history
            # Keep the forecast origin fixed. A missing final sample cannot be
            # silently removed, and compressing internal gaps changes the period.
            start = max((i + 1 for i, x in enumerate(history) if x is None), default=0)
            suffix = history[start:]
            require(len(suffix) >= max(5, 3 * (data.period or 1)), "insufficient_data")
            self.history_window = {
                "supplied": len(history),
                "missing": history.count(None),
                "discarded_prefix": start,
                "observations": len(suffix),
            }
            self.data = data = data.model_copy(
                update={"values": suffix, "forecast_history": []}
            )
        if self.explicit:
            self.d.goals = [GOALS.get(cap, cap) for cap in self.explicit]
            self.d.missing = []
            self.d.pending.clear()
            for cap in self.explicit:
                goal = GOALS.get(cap, cap)
                if cap in FORMATS and self.ext and self.ext not in FORMATS[cap]:
                    raise PoolError("unsupported_format", "Incompatible source format")
                for key in REQUIRED[cap]:
                    if cap == "verify_claim" and data.claim_pairs:
                        continue
                    if cap == "rerank" and data.rank_fusion is not None:
                        continue
                    if cap == "embed" and key == "texts" and data.embedding_batches:
                        continue
                    if (
                        cap == "detect_anomalies"
                        and key == "matrix"
                        and data.anomaly_windows
                    ):
                        continue
                    if (
                        cap == "extract_entities"
                        and key == "text"
                        and (data.texts or data.entity_batches)
                    ):
                        continue
                    if key == "file_refs" and len(self.sources) == 2:
                        continue
                    if self.ext and (
                        key in ("file_b64", "file_ref", "file_type")
                        or (
                            key in ("text", "texts", "passages", "evidence")
                            and goal in TEXT_GOALS
                        )
                        or (key in ("code", "code_language") and self.ext in CODE)
                        or (
                            key == "values"
                            and self.ext in ("csv", "tsv")
                            and goal
                            in ("stats", "anomalies", "forecast", "capacity_plan")
                        )
                    ):
                        continue
                    if key == "evidence" and data.passages and data.query:
                        continue
                    if getattr(data, key, None) in (None, "", []):
                        raise PoolError("missing_inputs", f"{cap} needs {key}")
        if data.embedding_batches:
            require(
                self.d.goals == ["embed"] and not self.ext and len(self.sources) == 1,
                "unsupported_combination",
            )
            require(
                len(data.embedding_batches) <= self.req.policy.max_steps, "step_budget"
            )
        if data.entity_batches:
            require(
                self.d.goals == ["entities"] and not self.ext, "unsupported_combination"
            )
            require(
                len(data.entity_batches) <= self.req.policy.max_steps, "step_budget"
            )
        if (
            "entities" in self.d.goals
            and (data.texts or data.entity_batches)
            and not data.text
            and not self.ext
        ):
            require(
                not data.code and len(set(data.labels)) == len(data.labels),
                "invalid_input",
            )
        if data.context_size:
            require(
                self.d.goals in (["rerank"], ["semantic"]) and len(self.sources) == 1,
                "unsupported_combination",
            )
            require(self.d.query and (self.ext or data.passages), "missing_inputs")
            require(not (self.ext and data.passages), "conflicting_sources")
        if data.retrieval_mode != "rerank":
            require(
                self.d.goals in (["rerank"], ["semantic"]), "unsupported_combination"
            )
            if data.rank_fusion is not None:
                require(
                    self.d.goals == ["rerank"] and not self.ext,
                    "unsupported_combination",
                )
                require(self.req.policy.risk != "critical", "unverified")
            else:
                require(self.d.query and (self.ext or data.passages), "missing_inputs")
                require(not (self.ext and data.passages), "conflicting_sources")
            if data.retrieval_mode == "dual_cosine":
                require(not self.ext and data.passages, "unsupported_combination")
                require(self.req.policy.max_steps >= 3, "step_budget")
            minimum = provider_floor("rerank", self.worker_settings("rerank")[0])
            require(
                self.req.policy.minimum_quality == "experimental"
                and minimum == "experimental"
                and self.req.policy.profile == "adaptive",
                "quality_threshold",
            )
        if data.anomaly_windows:
            require(
                self.d.goals in (["anomalies"], ["detect_anomalies"])
                and not self.ext
                and data.anomaly_mode != "latest",
                "unsupported_combination",
            )
            require(
                len(data.anomaly_windows) <= self.req.policy.max_steps, "step_budget"
            )
        if "detect_anomalies" in self.d.goals:
            require(data.anomaly_mode != "latest", "unsupported_combination")
        if data.anomaly_mode == "temporal" and (
            "anomalies" in self.d.goals or "detect_anomalies" in self.d.goals
        ):
            require(
                (data.matrix or data.anomaly_windows)
                and not data.values
                and not self.ext,
                "unsupported_combination",
            )
            require(
                all(len(w) >= 32 for w in (data.anomaly_windows or [data.matrix])),
                "invalid_input",
            )
        if "anomalies" in self.d.goals:
            latest = re.search(
                r"\b(?:latest|last|current) (?:point|value|observation|sample)\b"
                r"|\b(?:ultim[oa]|atual) (?:ponto|valor|observacao|amostra)\b",
                self.d.positive,
            )
            mode = data.anomaly_mode or ("latest" if latest else "retrospective")
            if mode == "latest":
                require(not data.anomaly_windows, "unsupported_combination")
                require(not data.matrix, "unsupported_combination")
                if data.values and self.ext not in ("csv", "tsv"):
                    require(len(data.values) >= 33)
            self.data = data = data.model_copy(update={"anomaly_mode": mode})
        if "verify" in self.d.goals and len(self.sources) > 1:
            self.data = data = data.model_copy(update={"evidence_mode": "contrast"})
        if "verify" in self.d.goals and data.evidence_mode == "contrast":
            require(not data.evidence and data.claim and self.d.query, "missing_inputs")
            require(self.ext or len(data.passages) >= 2, "missing_inputs")
        if data.selection_max_items is not None:
            require(self.d.goals == ["optimize"], "unsupported_combination")
            if self.req.policy.risk == "critical":
                from .graph import selection_layout

                selection_layout(data)
        if data.alignment_records or data.alignment_unit == "line":
            require(
                self.d.goals == ["align"] and all(s.ext == "txt" for s in self.sources),
                "unsupported_combination",
            )
        if (
            data.alignment_records
            or data.alignment_unit == "line"
            or data.alignment_mode != "reciprocal"
            or data.alignment_overflow == "pool"
        ):
            require("align" in self.d.goals, "unsupported_combination")
            require(
                self.req.policy.minimum_quality == "experimental"
                and provider_floor("align", self.worker_settings("align")[0])
                == "experimental"
                and self.req.policy.profile == "adaptive",
                "quality_threshold",
            )
        if "align" in self.d.goals:
            require(len(self.sources) == 2, "source_count")
        if len(self.sources) > 1:
            if "compare" in self.d.goals and not self.explicit:
                self.d.goals = [g for g in self.d.goals if g not in ("read", "ocr")]
            require(
                all(g in TEXT_GOALS for g in self.d.goals), "unsupported_combination"
            )
            require(
                not (data.evidence or data.passages or data.texts),
                "conflicting_sources",
            )
            self.d.search_track = None
        if "compare" in self.d.goals and len(self.sources) > 1:
            require(len(self.sources) == 2, "source_count")
        if "capacity_plan" in self.d.goals:
            require(data.capacity is not None, "missing_inputs")
        if data.forecast_members is not None:
            require(
                bool(set(self.d.goals) & {"forecast", "capacity_plan"}),
                "unsupported_combination",
            )
        if data.forecast_mode in (
            "prequential",
            "seasonal_fixed",
            "seasonal_single",
            "seasonal_pair",
            "phase",
            "phase_peak",
            "capacity_cost",
            "capacity_alert",
        ) and set(self.d.goals) & {
            "forecast",
            "capacity_plan",
        }:
            from .seasonal import check_phase

            match = re.search(r"(?:next|proxim\w*)\s+(\d+)", self.d.positive)
            horizon = int(match[1]) if match else data.horizon
            require(
                data.period is not None and 1 <= horizon <= data.period, "invalid_input"
            )
            if data.values and self.ext not in ("csv", "tsv"):
                check_phase(len(data.values), data.period, horizon)
                if data.forecast_mode == "seasonal_fixed":
                    from .seasonal_pairs import fixed_origins

                    fixed_origins(len(data.values), data.period, horizon)
                if data.forecast_mode in (
                    "prequential",
                    "seasonal_single",
                    "seasonal_pair",
                ):
                    from .prequential import origins

                    origins(len(data.values), data.period, horizon)
                if data.forecast_mode == "capacity_alert":
                    from .alerts import offsets

                    offsets(len(data.values), data.period, horizon)
        if self.image_text and "ocr" in self.denied:
            raise PoolError("excluded", "Image text requires OCR permission")
        if self.ext in IMAGE and "ocr" in self.d.excluded:
            require(not set(self.d.goals) & TEXT_GOALS, "excluded")
        if "layout" in self.d.goals:
            require("ocr" not in self.denied, "excluded")
        if (
            "verify" in self.d.goals
            and not data.evidence
            and (data.passages or self.ext)
        ):
            require(self.d.query, "missing_inputs")
        if set(self.d.goals) & self.d.excluded:
            raise PoolError("excluded", "Requested goal excluded by policy")
        if "linear" in self.d.goals and "=" in self.req.instruction:
            self.inline_system = native.equations(self.req.instruction)
            _, matrix, values = self.inline_system
            if data.matrix or data.values:
                require(data.matrix == matrix and data.values == values, "conflict")
        if data.speech_recovery:
            require(
                self.ext in AUDIO
                and len(self.sources) == 1
                and self.d.goals
                and set(self.d.goals) <= {"transcribe", "literal"}
                and self.worker_settings("transcribe")[0] == "pt",
                "unsupported_combination",
            )
        graph = compile_graph(self)
        if self.req.policy.risk == "critical":
            required = sum(node["condition"] == "required" for node in graph)
            require(required <= self.req.policy.max_steps, "verification_budget")
        return graph

    def tr(self, pt, en):
        return pt if self.language == "pt" else en

    @cached_property
    def source(self):
        from .graph import TEXT_CHARACTERS, TEXT_FILE_BYTES

        limit = TEXT_CHARACTERS
        if self.ext in TEXT and self.stream:
            raw = self.stream.read(TEXT_FILE_BYTES + 1)
            require(len(raw) <= TEXT_FILE_BYTES, "input_limit")
            text = raw.decode("utf-8-sig")
            # Only exact file scans can consume the whole existing byte budget.
            if self.d.goals and set(self.d.goals) <= {"count", "literal"}:
                limit = TEXT_FILE_BYTES
        else:
            text = self.data.code or self.data.text or ""
        require(text.strip())
        require(len(text) <= limit, "input_limit")
        return text

    @cached_property
    def table(self):
        # Denied filter/sort clauses must never be reapplied by the CSV parser.
        return native.Table(self.source, self.d.positive, self.ext, self.d.arguments)

    @cached_property
    def encoded(self):
        raw = self.stream.read(16 * 1024**2 + 1)
        require(len(raw) <= 16 * 1024**2, "input_limit")
        return base64.b64encode(raw).decode()

    def worker_settings(self, cap, options=None):
        lang = (
            self.language
            if cap
            in (
                "classify",
                "classify_intent",
                "extract_entities",
                "verify_claim",
                "rerank",
            )
            else "multilingual"
        )
        if cap in ("transcribe", "analyze_video"):
            if re.search(
                r"\b(?:pt[- ]pt|portugues (?:europeu|de portugal)|european portuguese)\b",
                self.d.positive,
            ):
                lang = "pt"
                options = {**(options or {}), "speech_locale": "pt-PT"}
            elif re.search(
                r"\b(?:(?:narracao|audio|fala|transcreve|transcrever|gravacao|reuniao|entrevista|debate|podcast) em portugues|portuguese (?:speech|narration|audio|recording|interview|meeting|podcast))\b",
                self.d.positive,
            ):
                lang = "pt"
            elif re.search(
                r"\b(?:english (?:narration|audio|speech)|(?:narracao|audio|fala) em ingles)\b",
                self.d.positive,
            ):
                lang = "en"
        if self.structured and (
            "language" in self.structured.model_fields_set or self.explicit
        ):
            lang = self.structured.language
        if cap in ("read_page", "ocr", "analyze_document") and self.data.ocr_language:
            lang = self.data.ocr_language
        return lang, options

    def check_access(self):
        # A worker on one side of a comparison can depend on either input.
        for token, stream in self.grants:
            recheck_grant(token, stream)

    def speech_review_blocker(self, lang, options):
        self.trace.check()
        self.check_access()
        reserved = int(
            "literal" in self.d.goals and "literal" not in self.trace.charged
        )
        if self.trace.steps + 1 + reserved > self.req.policy.max_steps:
            return "step_budget"
        try:
            service.resolve(
                "transcribe",
                lang,
                policy=self.req.policy,
                provider_id="whisper-small",
                locale=options.get("speech_locale"),
            )
        except PoolError as exc:
            if exc.code in service.PROVIDER_UNAVAILABLE:
                return exc.code
            raise
        return None

    def worker(
        self,
        cap,
        *,
        options=None,
        stream=False,
        cache=None,
        candidate_indices=None,
        **changes,
    ):
        require(not self.trace.native_slot, "unsupported_combination")
        key = cache or cap
        if key in self.cache:
            item = self.cache[key]
            if isinstance(item, PoolError):
                raise item
            self.deps.append(self.ids[key])
            return item
        require(cap not in self.denied, "excluded")
        self.check_access()
        self.trace.check(charge=cap)
        if cap == "embed":
            for _ in self.data.embedding_batches[1:]:
                self.trace.check(charge=cap)
            for _ in range(0, len((options or {}).get("additional_passages", [])), 16):
                self.trace.check(charge=cap)
        if cap == "verify_claim" and self.data.claim_pairs:
            for _ in self.data.claim_pairs[1:]:
                self.trace.check(charge=cap)
        if cap == "extract_entities":
            for _ in self.data.entity_batches[1:]:
                self.trace.check(charge=cap)
        if cap == "detect_anomalies":
            for _ in self.data.anomaly_windows[1:]:
                self.trace.check(charge=cap)
        if self.stream and cap in (
            "ocr",
            "analyze_document",
            "embed_image",
            "detect_objects",
        ):
            changes["file_b64"] = self.encoded
        if candidate_indices is not None:
            # The encoder already receives the selected texts in options.
            changes["passages"] = []
        if self.data.retrieval_literals:
            # Only the local retrieval policy checks the caller's constraints.
            changes["retrieval_literals"] = None
        data = Inputs(**{**self.data.model_dump(), **changes})
        lang, options = self.worker_settings(cap, options)
        if cap == "transcribe" and data.speech_recovery:
            options = {"speech_provider": "whisper-base", **(options or {})}
        req = Request(inputs=data, language=lang, policy=self.req.policy)
        if cap == "analyze_video":
            optional_audio = "tasks" not in (options or {})
            tasks = (options or {}).get(
                "tasks",
                ["ocr", "transcribe", "detect_objects"]
                + (["embed_image"] if data.query else []),
            )
            options = {
                **(options or {}),
                "optional_audio": optional_audio,
                "tasks": [t for t in tasks if t not in self.denied],
            }
        if cap == "read_page":
            if self.image_text:
                require("ocr" not in self.denied, "excluded")
                options = {**(options or {}), "include_image_text": True}
            if "ocr" in self.denied or data.page_order == "rows":
                options = {"tasks": []}
        if cap == "analyze_document":
            require("ocr" not in self.denied, "excluded")
        start = time.monotonic()
        prior_loads = self.trace.may_have_loaded_models
        try:
            self.trace.worker_attempts += 1
            self.trace.may_have_loaded_models |= self.may_load_model(cap)
            op = service._run_step(
                cap,
                req,
                stream=self.stream if stream else None,
                diagnostics=self.diagnostics,
                options=options,
                deadline=self.deadline,
                cancelled=self.cancelled,
                check_access=self.check_access if self.grants else None,
            )
            if cap in ("read_page", "count_pages"):
                total = op["result"]["pages"]
                require(
                    self.pdf_pages is None or total == self.pdf_pages,
                    "coverage_conflict",
                )
                self.pdf_pages = total
        except service.NoMatches as exc:
            self.trace.check()
            self.operations.append(exc.operation)
            self.trace.empty_searches.append(exc.operation)
            self.cache[key] = exc
            raise
        except (service.EncoderLimit, service.ClaimLimit) as exc:
            self.operations.append(exc.operation)
            self.cache[key] = exc
            raise
        except service.RepeatedSpeech as exc:
            self.operations.append(exc.operation)
            if data.speech_recovery and options["speech_provider"] == "whisper-base":
                blocker = self.speech_review_blocker(lang, options)
                if blocker is None:
                    return self.worker(
                        cap,
                        options={**options, "speech_provider": "whisper-small"},
                        stream=stream,
                        cache=cache,
                        **changes,
                    )
                exc.operation["review_skipped"] = blocker
            self.cache[key] = exc
            raise
        except PoolError as exc:
            if isinstance(exc, service.ProviderRefusal):
                # Provider admission rejected this step before starting the
                # worker. Keep the uncertainty of any earlier worker intact.
                self.trace.may_have_loaded_models = prior_loads
                self.trace.provider_refusals.add(len(self.operations))
            self.cache[key] = exc
            self.operations.append(
                {
                    "capability": cap,
                    "error": exc.code,
                    "elapsed_ms": round((time.monotonic() - start) * 1000),
                }
            )
            raise
        result = op.pop("result")
        self.trace.check()
        self.last_inputs = data
        op.setdefault("provenance", {})
        if cap == "embed" and (options or {}).get("candidates"):
            op["provenance"]["representation_id"] = result["representation_id"]
            op["provenance"]["candidate_role"] = options.get(
                "candidate_role", "passage"
            )
        if cap == "verify_claim" and getattr(self, "passage_index", None) is not None:
            op["provenance"]["passage_index"] = self.passage_index
        location = {"page": data.page} if cap == "read_page" else {}
        if cap in ("classify", "classify_intent"):
            location = {
                "template_language": "pt" if lang == "pt" else "en",
                "alternatives": len(result["labels"]),
            }
            if cap == "classify_intent":
                location["abstained"] = result["abstained"]
        if candidate_indices is not None:
            location["candidate_indices"] = candidate_indices
        if (
            cap == "embed"
            and (options or {}).get("candidates")
            and "fragment_counts" in result
        ):
            location["fragment_counts"] = result["fragment_counts"]
        if cap == "read_page" and data.page_order == "rows":
            op["provenance"]["page_order"] = "rows"
            location["row_count"] = len(result["rows"])
        if cap == "detect_anomalies" and data.anomaly_windows:
            location["window_sizes"] = result["window_sizes"]
        if cap == "embed" and data.embedding_batches:
            location["batch_sizes"] = result["batch_sizes"]
            location["texts"] = len(result["vectors"])
        if cap == "embed" and "additional_passages" in (options or {}):
            location["passages"] = len(result["vectors"])
            if self.data.alignment_mode == "record_review":
                location.update(
                    role=key[-2], lines=list(key[-1]), first_line=key[-1][0]
                )
            elif self.data.alignment_records or self.data.alignment_unit == "line":
                # Alignment cache keys end with the zero-based passage offset.
                location["first_line"] = key[-1] + 1
            if "fragment_counts" in result:
                location["fragment_counts"] = result["fragment_counts"]
            op["provenance"]["representation_id"] = result["representation_id"]
        if cap == "transcribe":
            location["intervals"] = [[s["start"], s["end"]] for s in result["segments"]]
        if cap == "analyze_video":
            location["timestamps"] = [e["at"] for e in result["events"]]
            location["intervals"] = [
                [s["start"], s["end"]] for s in result.get("transcribed", [])
            ]
        if cap == "detect_objects":
            location["regions"] = [x["cxcywh"] for x in result["objects"]]
        if cap == "analyze_document":
            location["tables"] = result["tables"]
            if result.get("undecoded_formula_markers"):
                location["undecoded_formula_markers"] = result[
                    "undecoded_formula_markers"
                ]
        if cap == "forecast":
            location["observations"] = len(data.values)
            if "selection" in result:
                location["validation_origins"] = result["selection"]["origins"]
            if data.alert_costs:
                location["cost_source"] = "inputs.alert_costs"
                location["validation_origins"] = result["alert_selection"]["origins"]
            if data.scenario_bounds is not None:
                location["scenario_source"] = "inputs.scenario_bounds"
            if self.history_window:
                location.update(self.history_window)
        if cap == "extract_entities" and "text_count" in result:
            location["batch_sizes"] = result["batch_sizes"]
            location["texts"] = result["text_count"]
            location["spans"] = [
                [item["text_index"], item["start"], item["end"]]
                for item in result["entities"]
            ]
        if cap == "verify_claim" and "passage_indices" in op["provenance"]:
            location["passage_indices"] = op["provenance"]["passage_indices"]
        elif cap == "verify_claim" and data.claim_pairs:
            location["pair_indices"] = list(range(len(data.claim_pairs)))
        elif cap == "verify_claim":
            location["passage_index"] = getattr(self, "passage_index", None)
        upstream = (
            self.deps
            if cap
            in ("embed", "rerank", "verify_claim", "classify", "extract_entities")
            else []
        )
        eid = self.trace.record(
            cap, result, upstream, self.index, op["provenance"], location
        )
        self.ids[key] = eid
        self.deps.append(eid)
        op["evidence_id"] = eid
        if self.structured:
            op["result"] = result
        self.operations.append(op)
        self.errors.extend(result.get("errors", []))
        self.cache[key] = result
        return result

    @cached_property
    def media(self):
        return self.worker("media_info", stream=True)

    @cached_property
    def video(self):
        goals = self.d.goals
        tasks = [COMPONENT[g] for g in goals if g in COMPONENT]
        if self.d.search_track and self.d.search_track not in tasks:
            tasks.append(self.d.search_track)
        opts = {"tasks": tasks, "frames": "frames" in goals}
        r = self.worker("analyze_video", options=opts, stream=True, query=self.d.query)
        if r["truncated"]:
            self.errors.append({"component": "video", "code": "window_limit"})
        return r

    @cached_property
    def extraction(self):
        before = len(self.trace.evidence)
        pages, truncated = self.extract()
        ids = [e["id"] for e in self.trace.evidence[before:]]
        if not ids:
            ids = list(self.deps)
        if not ids:
            ids = [self.trace.record("text", {"text": self.source}, [], self.index)]
        return pages, ids, truncated

    @property
    def extracted(self):
        pages, ids, truncated = self.extraction
        # A visible prefix is useful to read, but cannot establish a full
        # count, absence, comparison, or complete set of matching passages.
        require(not truncated, "input_limit")
        return pages, ids

    @property
    def pages(self):
        return self.page_content()[0]

    def page_content(self, *, allow_prefix=False):
        pages = []
        truncated = False
        for source in self.sources:
            if allow_prefix:
                parts, ids, cut = source.extraction
                truncated |= cut
            else:
                parts, ids = source.extracted
            self.deps.extend(ids)
            for page, text in parts:
                where = (
                    page
                    if len(self.sources) == 1
                    else {"source": source.index, "page": page}
                )
                pages.append((where, text))
        return pages, truncated

    def extract(self):
        if self.ext in AUDIO | VIDEO:
            transcript = self.worker("transcribe", stream=True)
            return [
                ({"start": s["start"], "end": s["end"]}, s["text"])
                for s in transcript["segments"]
            ], False
        if self.ext in ("xlsx", "docx", "pptx"):
            result = self.worker("analyze_document")
            return [(None, result["markdown"])], result["truncated"]
        if self.ext in IMAGE:
            require("ocr" not in self.d.excluded, "excluded")
            result = self.worker("ocr")
            text = result["text"].strip()
            require(text, "empty_result")
            return [(1, text)], result["truncated"]
        if self.ext != "pdf":
            return [(None, self.source)], False
        first = self.d.page if self.d.page is not None else 1
        require(1 <= first <= 100000, "page")
        pages = []
        size = 0
        for n in range(first, first + 30):
            opts = {"tasks": [] if "ocr" in self.d.excluded else ["ocr"]}
            result = self.worker(
                "read_page", page=n, stream=True, options=opts, cache=("read_page", n)
            )
            if self.d.page is None and result["pages"] > 30:
                raise PoolError("page", "Select a page for documents over 30 pages")
            size += len(result["text"])
            require(size <= 400000 and not result["truncated"], "input_limit")
            pages.append((n, result["text"]))
            if self.d.page or n == result["pages"]:
                return pages, False
        raise PoolError("page", "Select a page for documents over 30 pages")

    @property
    def inspection_language(self):
        return (
            CODE.get(self.ext)
            or self.data.code_language
            or ("python" if self.data.code else None)
        )

    @property
    def requests_lint(self):
        return self.inspection_language == "python" and bool(
            re.search(r"\b(?:diagnostic(?:s|os?)?|lint)\b", self.d.positive)
        )

    def inspect(self):
        lang = self.inspection_language
        require(lang, "file")

        def parse(code, key):
            cap = "inspect_python" if lang == "python" else "inspect_code"
            return self.worker(cap, code=code, code_language=lang, cache=(cap, key))

        if "compare" in self.d.goals:
            require(self.data.text and self.data.code)
        if "compare" in self.d.goals or self.requests_lint:
            require(self.trace.steps + 2 <= self.req.policy.max_steps, "step_budget")
        result = parse(self.source, 0)
        if "compare" in self.d.goals:
            other = parse(self.data.text, 1)

            def names(r):
                require(
                    r.get("syntax_valid", True)
                    and not r.get("has_error")
                    and not r.get("truncated")
                )
                return (
                    set(r.get("tables", []))
                    | {x["name"] for x in r.get("symbols", [])}
                    | {x["module"] for x in r.get("imports", [])}
                )

            old, new = names(result), names(other)
            return {
                "removed": sorted(old - new),
                "added": sorted(new - old),
                "unchanged": len(old & new),
                "limitations": ["Compares symbol, import and table names only."],
            }
        if self.requests_lint:
            lint = self.worker("inspect_code", code=self.source, code_language=lang)
            status = lint.get("ruff_status")
            require(status != "unavailable", "dependency_missing")
            require(
                status in ("complete", "truncated")
                and isinstance(lint.get("ruff_diagnostics"), list),
                "invalid_output",
            )
            result = {
                **result,
                "ruff_status": status,
                "ruff_diagnostics": lint["ruff_diagnostics"],
            }
            if status == "truncated":
                result["truncated"] = True
        return result

    def numbers(self, goal):
        if goal == "stats" and self.data.table_summary is not None:
            from .table_summary import summarize

            return summarize(
                self.stream,
                self.ext,
                self.data.table_summary.model_copy(deep=True),
                self.trace.check,
            )
        values = self.data.values
        key = None
        records = list(range(1, len(values) + 1))
        if self.ext in ("csv", "tsv"):
            if goal == "rows" or (goal == "stats" and self.table.group):
                return self.table.result()
            if goal in ("forecast", "capacity_plan") and self.table.sorted:
                raise PoolError("chronology", "Sorting changes chronological order")
            key, values = self.table.series()
            records = [i for i, _ in self.table.rows]
        elif not values:
            found = re.search(r"\[([+\-0-9.,\s]+)\]", self.req.instruction)
            if found:
                values = Inputs(values=[float(x) for x in found[1].split(",")]).values
                records = list(range(1, len(values) + 1))
        if (
            goal == "anomalies"
            and not values
            and (self.data.matrix or self.data.anomaly_windows)
        ):
            return self.worker("detect_anomalies")
        require(values)
        if goal == "stats":
            result = native.describe(values.copy())
        elif goal == "anomalies":
            if self.data.anomaly_mode == "latest":
                if self.ext in ("csv", "tsv") and self.table.sorted:
                    raise PoolError("chronology", "Sorting changes chronological order")
                result = native.latest_anomaly(values, records)
            else:
                result = native.anomalies(values, records)
        elif goal in ("forecast", "capacity_plan"):
            match = re.search(r"(?:next|proxim\w*)\s+(\d+)", self.d.positive)
            period = self.data.period
            # Infer annual seasonality only for an explicitly regular cadence
            # and enough data to evaluate at least three complete cycles.
            if period is None and not re.search(
                r"\b(?:sem sazonalidade|nonseasonal|without seasonality)\b",
                self.req.instruction.casefold(),
            ):
                if len(values) >= 36 and re.search(
                    r"\b(?:mensal|mensais|monthly|meses|months)\b", self.d.positive
                ):
                    period = 12
                elif len(values) >= 12 and re.search(
                    r"\b(?:trimestral|trimestrais|quarterly|trimestres|quarters)\b",
                    self.d.positive,
                ):
                    period = 4
            result = self.worker(
                "forecast",
                period=period,
                values=values,
                horizon=int(match[1]) if match else self.data.horizon,
            )
            if goal == "capacity_plan":
                from .statistics import capacity_plan

                result = capacity_plan(result, self.data.capacity)
            if self.history_window:
                result = {**result, "history_window": self.history_window}
                if self.history_window["discarded_prefix"]:
                    result["limitations"] = [
                        *result.get("limitations", []),
                        "Only consecutive observations after the last gap were used. No imputation.",
                    ]
        elif goal == "posterior":
            result = self.worker("estimate_rate", values=values)
        else:
            raise PoolError("table", "Expected CSV")
        return {"column": key, **result}

    @cached_property
    def retrieval_source(self):
        passages = self.data.passages
        locations = []
        if not passages:
            locations = passages_for_search(self.pages)
            passages = [x["text"] for x in locations]
        return passages, locations

    def rank(self, *, checking=False):
        reserved = reserve_claim(self, checking)
        passages, locations = self.retrieval_source
        require(self.d.query, "query")
        query = retrieval_query(self.d.query)
        indices = list(range(len(passages)))
        if reserved:
            # Extraction may have read multiple pages or revealed a shortlist.
            pending = int("rerank" not in self.cache)
            pending += int(len(indices) > 16 and "shortlist" not in self.cache)
            require(
                self.trace.steps + pending + 1 <= self.req.policy.max_steps,
                "step_budget",
            )
        if len(indices) > 16:
            require("embed" not in self.d.excluded, "excluded")
            require(all(len(p) <= 12000 for p in passages), "passage_limit")
            scores = self.worker(
                "embed",
                query=query,
                options={"candidates": passages},
                cache="shortlist",
            )["similarities"]
            indices = sorted(indices, key=lambda i: -scores[i])[:16]
        result = self.worker(
            "rerank", query=query, passages=[passages[i] for i in indices]
        )
        ranking = []
        for hit in result["ranking"]:
            index = indices[hit["index"]]
            ranking.append(
                {
                    **hit,
                    "index": index,
                    "text": passages[index],
                    **(locations[index] if locations else {}),
                }
            )
        require(ranking, "empty_result")
        return {
            **result,
            "ranking": ranking,
            "candidates": len(passages),
            "expanded_query": query != self.d.query,
        }

    def solve(self, goal):
        d, data, ext = self.d, self.data, self.ext
        if goal in (
            "read_page",
            "analyze_video",
            "embed_code",
            "detect_anomalies",
            "classify_intent",
            "inspect_python",
            "inspect_code",
        ):
            changes = {}
            if goal == "read_page" and self.d.page is not None:
                changes["page"] = self.d.page
            if goal == "analyze_video":
                require(ext in VIDEO, "file")
            if goal == "embed_code":
                require(data.texts and data.embedding_role, "missing_inputs")
            if goal == "classify_intent":
                require(data.text, "missing_inputs")
            if goal.startswith("inspect_") and self.stream:
                changes = {"code": self.source, "code_language": CODE.get(ext)}
            return self.worker(
                goal, stream=goal in ("read_page", "analyze_video"), **changes
            )
        if goal in ("duration", "metadata"):
            require(ext in AUDIO | VIDEO, "file")
            if goal == "duration":
                require(
                    (self.media.get("duration_seconds") or 0) > 0, "unknown_duration"
                )
                return {"duration_seconds": self.media["duration_seconds"]}
            require(self.media["streams"], "empty_result")
            for key, pattern in AUDIO_FIELDS.items():
                if re.search(r"\b(?:" + pattern + r")\b", d.positive):
                    audio = [s for s in self.media["streams"] if s["type"] == "audio"]
                    require(
                        audio and all(s.get(key) for s in audio),
                        "insufficient_evidence",
                    )
            return self.media
        if ext in VIDEO and goal in (
            "cuts",
            "frames",
            "ocr",
            "objects",
            "visual",
            "transcribe",
        ):
            if (
                goal == "transcribe"
                and not d.search_track
                and not set(d.goals)
                & {
                    "cuts",
                    "frames",
                    "ocr",
                    "objects",
                    "visual",
                }
            ):
                result = self.worker("transcribe", stream=True)
                require(
                    any(s["text"].strip() for s in result["segments"]), "empty_result"
                )
                return result
            v = self.video
            common = {
                k: v[k] for k in ("decoded", "last_probe", "truncated", "limitations")
            }
            if goal == "cuts":
                return {**common, "cuts": v["cuts"]}
            if goal == "transcribe":
                require(
                    any(s["text"].strip() for s in v["transcribed"]), "empty_result"
                )
                return {
                    **common,
                    "segments": v["transcribed"],
                    "language": v["speech_language"],
                }
            field = {
                "frames": "jpeg_b64",
                "objects": "classified",
                "visual": "cosine",
                "ocr": "ocr",
            }[goal]
            events = [
                {k: e[k] for k in ("at", field, "speech_indices")}
                for e in v["events"]
                if e.get(field) or e.get(field) == 0
            ]
            require(events, "empty_result")
            if goal == "visual":
                events.sort(key=lambda e: -e[field])
            return {**common, "events": events}
        if goal in ("objects", "visual", "transcribe"):
            require(ext in (AUDIO if goal == "transcribe" else IMAGE), "file")
            result = self.worker(
                COMPONENT[goal], stream=goal == "transcribe", query=d.query
            )
            if goal == "transcribe":
                require(
                    any(s["text"].strip() for s in result["segments"]), "empty_result"
                )
            require(
                result.get(
                    {
                        "objects": "objects",
                        "visual": "vector",
                        "transcribe": "segments",
                    }[goal]
                ),
                "empty_result",
            )
            return result
        if goal == "page_count":
            require(ext == "pdf", "file")
            return self.worker("count_pages", stream=True)
        if goal == "layout":
            require(ext in ("pdf", "docx", "xlsx", "pptx"), "file")
            require("ocr" not in d.excluded, "excluded")
            r = self.worker("analyze_document")
            if (
                not self.explicit
                and re.search(r"\b(tables?|tabelas?)\b", d.positive)
                and "layout" not in d.positive
            ):
                require(r["tables"], "empty_result")
            return r
        if goal in ("read", "ocr"):
            require(ext == "pdf" or ext in IMAGE, "file")
            pages, truncated = self.page_content(allow_prefix=True)
            result = {"pages": [{"page": i, "text": t} for i, t in pages]}
            if data.page_order == "rows":
                result["pages"] = [self.cache["read_page", i] for i, _ in pages]
                result["limitations"] = result["pages"][0]["limitations"]
            if truncated:
                result["truncated"] = True
            return result
        if goal == "invoice":
            from .billing import invoice

            return invoice(
                self.pages, d.positive, expected_currency=self.data.invoice_currency
            )
        if goal == "fields":
            return native.fields(self.pages, d.positive)
        if goal == "literal":
            if data.literal_with:
                return native.unique_line(
                    self.source,
                    [data.query, *data.literal_with],
                    self.trace.check,
                )
            if d.search_track:
                if ext in AUDIO:
                    transcript = self.worker("transcribe", stream=True)
                    v = {
                        "transcribed": transcript["segments"],
                        "limitations": transcript["limitations"],
                    }
                else:
                    v = self.video
                if d.search_track == "ocr":
                    samples = [(e["at"], e["ocr"]) for e in v["events"] if e.get("ocr")]
                else:
                    samples = [
                        (s["start"], s["text"])
                        for s in v["transcribed"]
                        if s["text"].strip()
                    ]
                require(samples, "empty_result")
                result = native.literal(enumerate(text for _, text in samples), d.query)
                for hit in result["matches"]:
                    hit["at"] = samples[hit.pop("page")][0]
                if d.search_track == "transcribe" and not re.search(
                    r"\b(?:literal\w*|exat\w*|exact\w*|apenas|somente|only|sem sugest\w*|sem aproxima\w*|no suggestions|without suggestions)\b",
                    self.req.instruction.casefold(),
                ):
                    result["suggestions"] = native.nearby_speech(samples, d.query)
                return {
                    **result,
                    "track": d.search_track,
                    "samples": len(samples),
                    "limitations": v["limitations"]
                    + ["Matches refer to sampled frames or segment starts only."],
                }
            if data.text_recount:
                return native.literal([(None, self.source)], data.query)
            return native.literal(self.pages, d.query)
        if goal == "count":
            text = (
                self.source
                if data.text_recount
                else "\n".join(t for _, t in self.pages)
            )
            return {
                "lines": len(text.splitlines()),
                "words": len(text.split()),
                "characters": len(text),
            }
        if goal in ("semantic", "rerank"):
            from .retrieval import cooperative, dual_cosine, reading_context

            if data.retrieval_mode == "rank_fusion":
                if isinstance(data.rank_fusion, ReservedCheck):
                    from .rank_bound import check_reservations

                    return check_reservations(data.rank_fusion)
                if isinstance(data.rank_fusion, UnanimityCheck):
                    from .rank_bound import assess

                    return assess(data.rank_fusion)
                from .rank_fusion import combine

                result = combine(data.rank_fusion)
            elif data.retrieval_mode == "dual_cosine":
                result = dual_cosine(self)
            elif data.retrieval_mode == "cooperative":
                result = cooperative(self)
            else:
                result = self.rank()
            if data.context_size and not result.get("abstention"):
                context = reading_context(
                    result["ranking"],
                    *self.retrieval_source,
                    data.context_size,
                    data.context_anchors or 1,
                )
                result["context"] = context
                result["limitations"] = [
                    *result.get("limitations", []),
                    *context["limitations"],
                ]
            return result
        if goal == "align":
            return align(self)
        if goal == "compare" and (len(self.sources) > 1 or data.texts):
            if len(self.sources) > 1:
                # Page boundaries separate lines without adding a trailing blank
                # to sources that already end with a line terminator.
                lines = [[], []]
                for location, text in self.pages:
                    lines[location["source"]].extend(text.splitlines())
                return native.compare_lines(lines)
            return native.compare(data.texts)
        if goal in ("code", "compare"):
            return self.inspect()
        if goal in (
            "stats",
            "rows",
            "anomalies",
            "forecast",
            "posterior",
            "capacity_plan",
        ):
            return self.numbers(goal)
        if goal == "linear":
            if self.inline_system is not None:
                names, a, b = self.inline_system
                result = self.worker("solve_linear", matrix=a, values=b)
                return {**result, "variables": names}
            require(data.matrix and data.values, "equations")
            return self.worker("solve_linear")
        if goal == "constraints":
            require(data.matrix and data.values)
            decision = self.worker("check_constraints")
            require(decision.get("status") in ("sat", "unsat"), "unproven")
            return decision
        if goal == "optimize":
            require(data.weights and data.values and data.capacity is not None)
            r = self.worker("optimize_selection")
            require(r["status"] == "OPTIMAL", "unproven")
            if data.selection_max_items is not None:
                require(
                    len(r["selected"]) <= data.selection_max_items,
                    "verification_conflict",
                )
                r["selection_max_items"] = data.selection_max_items
            return r
        if goal == "verify":
            return verify_claim(self)
        if goal in ("entities", "classify"):
            if (
                goal == "entities"
                and (data.texts or data.entity_batches)
                and not data.text
                and not ext
            ):
                return self.worker("extract_entities")
            r = self.worker(
                "extract_entities" if goal == "entities" else goal,
                text="\n".join(t for _, t in self.pages),
            )
            require(r["entities" if goal == "entities" else "labels"], "empty_result")
            return r
        if goal == "embed":
            if data.embedding_batches:
                return self.worker(
                    "embed", embedding_role=data.embedding_role or "passage"
                )
            return self.worker(
                "embed_code" if ext in CODE and not self.explicit else "embed",
                texts=data.texts or [t for _, t in self.pages],
                embedding_role=data.embedding_role or "passage",
            )
        raise PoolError("unsupported", "Unsupported operation")

    def render(self, goal, r):
        return render(
            goal, r, self.tr, self.d, rank_fusion=self.data.rank_fusion is not None
        )

    def native_admission(self, graph):
        """Only allowlisted in-memory work may run beside a worker."""
        if not self.limits["native_slot"] or not graph:
            return False
        if self.data.rank_fusion is not None:
            return (
                self.d.goals == ["rerank"]
                and not self.ext
                and len(graph) == 1
                and graph[0]["capability"] == "rerank"
                and self.data.retrieval_mode == "rank_fusion"
                and graph[0]["source"] is None
                and not graph[0]["depends_on"]
            )
        if self.d.goals == ["stats"]:
            return (
                not self.ext
                and bool(self.data.values)
                and self.data.table_summary is None
                and all(n["capability"] == "stats" for n in graph)
            )
        return (
            bool(self.d.goals)
            and set(self.d.goals) <= {"literal", "count"}
            and not self.d.search_track
            and all(not src.ext or src.ext in TEXT for src in self.sources)
            and all(
                n["capability"]
                in {
                    "text",
                    "literal",
                    "count",
                    "unique_line_recount",
                    *TEXT_PROOFS.values(),
                }
                for n in graph
            )
        )

    def may_load_model(self, cap):
        if cap == "read_page":
            return "ocr" not in self.denied and self.data.page_order != "rows"
        return FAMILY.get(cap) != "exact" and cap not in (
            "media_info",
            "count_pages",
            "inspect_python",
            "inspect_code",
        )

    def execute(self):
        graph = self.prepare()
        self.trace.native_slot = self.native_admission(graph)
        plan = self.d.describe(self.ext)
        plan["execution_slot"] = "native" if self.trace.native_slot else "shared"
        if self.data.literal_with:
            plan["literal_lookup"] = {
                "method": "unique_line",
                "references": 1 + len(self.data.literal_with),
            }
        if self.data.speech_recovery:
            plan["speech_recovery"] = {
                "mode": self.data.speech_recovery,
                "trigger": "speech_repetition",
                "primary": "whisper-base",
                "review": "whisper-small",
                "review_fits_steps": self.req.policy.max_steps
                >= 2 + int("literal" in self.d.goals),
            }
        if self.data.invoice_currency is not None:
            plan["invoice_currency"] = self.data.invoice_currency
        if self.data.table_summary is not None:
            spec = self.data.table_summary
            plan["table_summary"] = {
                "group_by": spec.group_by,
                "sum_column": spec.sum_column,
                "filter_columns": sorted(spec.equals),
                "expected_matches": spec.expected_matches,
                "unique_by": spec.unique_by,
            }
            if spec.expected_keys_sha256 is not None:
                plan["table_summary"]["check_keys"] = True
        if self.history_window:
            plan["history_window"] = self.history_window
        if self.data.entity_batches:
            plan["entity_batch_sizes"] = list(map(len, self.data.entity_batches))
        if self.data.embedding_batches:
            plan["embedding_batch_sizes"] = list(map(len, self.data.embedding_batches))
        if self.data.anomaly_windows:
            plan["window_sizes"] = list(map(len, self.data.anomaly_windows))
        if self.data.selection_max_items is not None:
            plan["selection_max_items"] = self.data.selection_max_items
        cooperative = self.data.retrieval_mode != "rerank"
        if self.data.context_size:
            plan["context"] = {
                "limit": self.data.context_size,
                "anchors": self.data.context_anchors or 1,
                "order": "source",
            }
        if cooperative:
            plan["retrieval_mode"] = self.data.retrieval_mode
            if fusion := self.data.rank_fusion:
                plan["rank_fusion"] = {
                    "lists": len(fusion.lists),
                    "limit": fusion.limit,
                    "reserve": fusion.reserve,
                    "source": "consumer",
                }
                if isinstance(fusion, UnanimityCheck):
                    plan["rank_fusion"]["method"] = "unanimity_bound"
                elif isinstance(fusion, ReservedCheck):
                    plan["rank_fusion"].update(
                        method="reserved_unanimity",
                        total_lists=fusion.total_lists,
                        quota=fusion.limit // fusion.total_lists,
                    )
            if self.data.retrieval_support_limit:
                plan["retrieval_support_limit"] = self.data.retrieval_support_limit
            if self.data.retrieval_literals:
                plan["retrieval_literal_count"] = len(self.data.retrieval_literals)
            if self.data.retrieval_candidate_limit:
                plan["retrieval_candidate_limit"] = self.data.retrieval_candidate_limit
            if self.data.retrieval_stop:
                from .retrieval import stop_policy

                plan["retrieval_stop"] = stop_policy()
            if self.data.retrieval_overflow == "pool":
                plan["retrieval_overflow"] = "pool"
        if "align" in self.d.goals:
            plan["alignment_mode"] = self.data.alignment_mode
            if self.data.alignment_guard == "quantities":
                plan["alignment_guard"] = "quantities"
            plan["alignment_overflow"] = self.data.alignment_overflow
            if self.data.alignment_unit == "line":
                plan["alignment_unit"] = "line"
            if self.data.alignment_records:
                plan["alignment_records"] = self.data.alignment_records.model_dump()
            if self.data.alignment_mode == "adaptive":
                from .alignment_policy import selection

                plan["alignment_selection"] = selection(
                    self.data.alignment_error_cost, self.data.alignment_guard
                )
        if "verify" in self.d.goals:
            plan["evidence_mode"] = self.data.evidence_mode
            if self.data.claim_pairs:
                plan["claim_pair_count"] = len(self.data.claim_pairs)
        if set(self.d.goals) & {"forecast", "capacity_plan"}:
            plan["forecast_mode"] = self.data.forecast_mode
            if self.data.forecast_mode == "seasonal_fixed":
                from .prequential import WINDOW

                plan["seasonal_selection"] = {
                    "fixed": self.data.forecast_members,
                    "calibration_windows": WINDOW,
                    "model_calls": 0,
                }
            if self.data.forecast_mode in ("seasonal_single", "seasonal_pair"):
                from .seasonal_pairs import plan_selection

                plan["seasonal_selection"] = plan_selection(self.data.forecast_mode)
            if self.data.forecast_mode == "capacity_alert":
                from .alerts import CYCLES, MAX_ORIGINS, RULES, strategy

                plan["alert_selection"] = {
                    "costs": self.data.alert_costs.model_dump(),
                    "scenarios": [c.model_dump() for c in self.data.alert_scenarios],
                    "candidates": list(RULES),
                    "validation": strategy(self.data.alert_selector),
                    "cycles": CYCLES,
                    "max_origins": MAX_ORIGINS,
                }
            elif self.data.alert_costs:
                from .seasonal import ALERT_MEMBERS

                plan["alert_selection"] = {
                    "costs": self.data.alert_costs.model_dump(),
                    "candidates": list(ALERT_MEMBERS),
                    "validation": "prior_matching_phases",
                }
            if self.data.scenario_bounds is not None:
                plan["scenario"] = {
                    "source": "inputs.scenario_bounds",
                    "verified": False,
                }
        if {"anomalies", "detect_anomalies"} & set(self.d.goals):
            plan["anomaly_mode"] = self.data.anomaly_mode or "retrospective"
        plan.update(
            self.limits,
            graph=graph,
            policy_version=1,
            profile=self.req.policy.profile,
            risk=self.req.policy.risk,
            sources=[s.ext for s in self.sources],
            fingerprint=self.req.policy.fingerprint,
            minimum_quality=self.req.policy.minimum_quality,
        )
        plan["page"] = self.d.page
        plan["dependencies"] = {n["id"]: list(n["depends_on"]) for n in graph}
        results = {}
        answers = []
        for code in self.d.missing:
            affected = [g for g, v in self.d.pending.items() if v == code]
            if affected:
                self.errors.extend({"component": g, "code": code} for g in affected)
            else:
                self.errors.append({"code": code})
        if not self.d.goals and not self.errors:
            self.errors.append({"code": "video" if self.ext in VIDEO else "ambiguous"})
        if len(self.d.goals) > 10:
            raise PoolError("too_many_steps", "Too many operations")
        if self.req.preview:
            check_profile(self.req.policy)
            describe_providers(self, graph)
            plan["cost_review"] = review_cost(
                graph,
                self.limits,
                len(
                    self.data.claim_pairs
                    or self.data.entity_batches
                    or self.data.anomaly_windows
                ),
                embedding_batches=len(self.data.embedding_batches),
                alignment=preview_alignment(
                    self.sources,
                    self.data.alignment_mode,
                    plan.get("alignment_selection"),
                    self.data.alignment_records,
                    self.data.alignment_unit,
                )
                if "align" in self.d.goals
                else None,
            )
            if self.data.retrieval_mode == "cooperative" and self.d.goals:
                from .retrieval import preview_selection

                plan["retrieval_selection"] = preview_selection(
                    self, graph, plan["cost_review"]["remaining_steps"]
                )
                plan["cost_review"]["with_encoders"] = review_encoders(
                    graph, self.limits, plan["cost_review"], plan["retrieval_selection"]
                )
        strict = self.req.policy.risk == "critical" or (
            self.structured and not self.structured.allow_partial
        )
        # A partial request can run independent goals after a planning issue.
        # Keep its origin, but account for all work at delivery. Fatal errors
        # still use the live phase in dispatch.
        first_issue_phase = self.trace.phase if self.errors else None
        if not self.req.preview and self.d.goals and self.d.missing and strict:
            self.errors.extend(
                {"component": g, "code": "not_run", "reason": self.d.missing[0]}
                for g in self.d.goals
            )
        elif not self.req.preview and self.d.goals:
            self.trace.phase = "admission"
            with execution_slot(
                wait_ms=self.limits["wait_ms"],
                queue_ms=self.limits["queue_ms"],
                queue_per_consumer=self.limits["queue_per_consumer"],
                check=self.trace.check,
                native=self.trace.native_slot,
            ) as waited:
                if waited:
                    self.check_access()
                check_profile(self.req.policy)
                self.trace.phase = "execution"
                for position, node in enumerate(graph):
                    goal = node["id"]
                    if goal not in self.d.goals:
                        continue
                    self.deps = []
                    start = time.monotonic()
                    try:
                        native_step = cooperative or (
                            goal in NATIVE and node["capability"] != "detect_anomalies"
                        )
                        self.trace.check(charge=goal if native_step else None)
                        result = self.solve(goal)
                        require(result, "empty_result")
                        if self.data.literal_with and result.get("abstention"):
                            self.trace.check()
                            self.errors.append(
                                {"component": goal, "code": result["abstention"]}
                            )
                            continue
                        if cooperative and result.get("abstention"):
                            self.errors.append(
                                {
                                    "component": goal,
                                    "code": result["abstention"],
                                    "skipped": result["skipped"],
                                    **(
                                        {"support": result["support"]}
                                        if "support" in result
                                        else {}
                                    ),
                                }
                            )
                            continue
                        if goal == "verify" and result.get("abstention"):
                            self.trace.check()
                            self.outcomes[goal] = list(dict.fromkeys(self.deps))
                            self.errors.append(
                                {
                                    "component": goal,
                                    "code": result["abstention"],
                                    "reviews": result["reviews"],
                                    "no_anchor": result.get("no_anchor", []),
                                    "unconfirmed_sources": result.get(
                                        "unconfirmed_sources", []
                                    ),
                                    "claim_conflicts": result.get(
                                        "claim_conflicts", []
                                    ),
                                    "opposing_states": result.get(
                                        "opposing_states", []
                                    ),
                                    "conflicting_pairs": result.get(
                                        "conflicting_pairs", []
                                    ),
                                }
                            )
                            if self.structured and not self.structured.allow_partial:
                                results.clear()
                                break
                            continue
                        if cooperative:
                            if isinstance(self.data.rank_fusion, ReservedCheck):
                                from .rank_bound import validate_reservations

                                validate_reservations(self.data.rank_fusion, result)
                            elif isinstance(self.data.rank_fusion, UnanimityCheck):
                                from .rank_bound import validate_bound

                                validate_bound(self.data.rank_fusion, result)
                            elif self.data.rank_fusion is not None:
                                from .rank_fusion import validate_fusion

                                validate_fusion(self.data.rank_fusion, result)
                            elif self.data.passages:
                                validate("rerank", result, self.data)
                            else:
                                validate("semantic", result)
                        elif native_step:
                            validate(goal, result)
                        if self.req.policy.risk == "critical":
                            self.trace.phase = "verification"
                            self.trace.check(charge="verify:" + goal)
                            details = {}
                            if self.data.text_recount:
                                verifier = verify_recount(
                                    goal,
                                    self.source,
                                    self.data.query,
                                    result,
                                    self.trace.check,
                                )
                            elif self.data.literal_with:
                                verifier = verify_line(
                                    self.source, self.data, result, self.trace.check
                                )
                            elif self.data.table_summary is not None:
                                from .table_summary import verify_summary

                                verifier = verify_summary(
                                    self.stream,
                                    self.ext,
                                    self.data.table_summary,
                                    result,
                                    self.trace.check,
                                )
                            else:
                                verifier = independently_verify(
                                    goal,
                                    result,
                                    self.data
                                    if goal in ("stats", "posterior")
                                    else self.last_inputs,
                                    self.trace.check,
                                    details=details,
                                )
                                if goal == "linear" and self.inline_system is not None:
                                    verify_written_equations(
                                        native.equation_parts(self.req.instruction),
                                        result,
                                        self.last_inputs,
                                    )
                                    details["written_equations"] = True
                            result["verification"] = {
                                "method": verifier,
                                "verified": True,
                                **details,
                            }
                            self.trace.phase = "execution"
                        self.trace.check()
                        if not self.structured:
                            answer = self.render(goal, result).strip()
                            require(answer, "empty_result")
                            answers.append(answer)
                        results[goal] = result
                        if goal == "invoice" and not result["arithmetic_checked"]:
                            self.errors.append(
                                {
                                    "component": "invoice",
                                    "code": "arithmetic_unverified",
                                }
                            )
                        if result.get("truncated"):
                            self.errors.append({"component": goal, "code": "truncated"})
                        if native_step:
                            operation = "rerank" if cooperative else goal
                            provenance = {"engine": "python", "revision": __version__}
                            location = None
                            if self.data.literal_with:
                                provenance.update(plan["literal_lookup"])
                                location = result["matches"][0]
                            if self.data.table_summary is not None:
                                location = {"records": result["scanned"]}
                                provenance.update(
                                    method="streaming_groups",
                                    **plan["table_summary"],
                                )
                            if cooperative:
                                provenance.update(
                                    engine=self.data.retrieval_mode,
                                    participants=result["participants"],
                                    skipped=result["skipped"],
                                    method=result["method"],
                                )
                                if "support" in result:
                                    provenance["support"] = result["support"]
                                if self.data.rank_fusion is not None:
                                    provenance.update(
                                        source="consumer",
                                        scope=result["scope"],
                                        quota=result["quota"],
                                    )
                                    if "skip_remaining" in result:
                                        for key in (
                                            "remaining",
                                            "protected_count",
                                            "skip_remaining",
                                            "reason",
                                        ):
                                            provenance[key] = result[key]
                                    if "skip_second" in result:
                                        provenance["skip_second"] = result[
                                            "skip_second"
                                        ]
                            eid = self.trace.record(
                                operation,
                                result,
                                self.deps,
                                self.index if len(self.sources) == 1 else None,
                                provenance,
                                location=location,
                            )
                            op = {
                                "capability": operation,
                                "evidence_id": eid,
                                "provenance": provenance,
                                "elapsed_ms": round((time.monotonic() - start) * 1000),
                                "peak_worker_rss_kib": None,
                                "peak_tree_rss_kib": 0,
                                "timings": {},
                            }
                            if self.structured:
                                op["result"] = result
                            self.operations.append(op)
                            self.deps.append(eid)
                        if self.req.policy.risk == "critical":
                            self.deps.append(
                                self.trace.record(
                                    verifier, result["verification"], self.deps
                                )
                            )
                        if not self.deps and goal in ("duration", "metadata"):
                            self.deps.append(self.ids["media_info"])
                        if not self.deps and "analyze_video" in self.ids:
                            self.deps.append(self.ids["analyze_video"])
                        if self.data.context_size:
                            context = result["context"]
                            self.deps.append(
                                self.trace.record(
                                    "retrieval_context",
                                    context,
                                    self.deps,
                                    self.index,
                                    location={
                                        "anchors": context["anchors"],
                                        "indices": [
                                            p["index"] for p in context["passages"]
                                        ],
                                    },
                                )
                            )
                        self.outcomes[goal] = list(dict.fromkeys(self.deps))
                    except (PoolError, ValueError, csv.Error) as exc:
                        code = getattr(exc, "code", "invalid_input")
                        if (
                            self.data.speech_recovery
                            or self.data.context_size
                            or (
                                code == "resource_budget"
                                and not isinstance(exc, service.ProviderRefusal)
                            )
                            or code
                            in ("cancelled", "profile_mismatch", "invalid_reference")
                            # A single alignment has no independently deliverable
                            # side. Use the same error/abstention path on all APIs.
                            or (goal == "align" and len(self.d.goals) == 1)
                            or self.req.policy.risk == "critical"
                            or (self.structured and not self.structured.allow_partial)
                        ):
                            raise
                        self.errors.append({"component": goal, "code": code})
                        if code in (
                            "step_budget",
                            "timeout",
                            "resource_budget",
                            "invalid_config",
                            "cancelled",
                        ):
                            self.errors.extend(
                                {
                                    "component": later["id"],
                                    "code": "not_run",
                                    "reason": code,
                                }
                                for later in graph[position + 1 :]
                                if later["id"] in self.d.goals
                            )
                            break
        if self.req.preview and self.d.goals:
            status = "preview"
            answers.append(" → ".join(self.d.goals))
        elif results:
            status = "partial" if self.errors else "ok"
        else:
            status = (
                "clarify"
                if any(x["code"] in QUESTIONS for x in self.errors)
                else "abstain"
            )
        append_issues(
            answers,
            self.errors,
            self.tr,
            self.language,
            multiple_sources=len(self.sources) > 1,
        )
        execution = self.trace.execution_summary(
            self.may_load_model,
            speech_recovery=self.data.speech_recovery and not self.req.preview,
        )
        if self.req.policy.risk == "critical" and results and not self.req.preview:
            execution["critical_checks"] = self.trace.critical_checks(
                graph, results, self.outcomes
            )
        if results and not self.req.preview:
            self.trace.validate_delivery(
                graph, results, self.outcomes, len(self.sources)
            )
        out = {
            "schema_version": 1,
            "status": status,
            "answer": "\n".join(answers),
            "result": next(iter(results.values())) if len(results) == 1 else results,
            "execution": execution,
            "limitations": list(
                dict.fromkeys(
                    note for r in results.values() for note in r.get("limitations", [])
                )
            ),
        }
        if self.errors:
            out["failure_trace"] = self.trace.failure(
                self.errors[0]["code"], phase=first_issue_phase
            )
            execution.update(self.trace.claim_limit_cost(self.errors[0]["code"]))
        withheld = (
            (self.data.retrieval_support_limit or self.data.literal_with)
            and self.errors
            and not results
        )
        evidence, operations, outcomes = (
            self.trace.evidence,
            self.operations,
            self.outcomes,
        )
        protected = {"align"}
        if self.data.evidence_mode == "adaptive":
            protected.add("verify")
        if self.errors and (protected.intersection(self.d.goals) - results.keys()):
            # Keep full accounting above. Neither diagnostic presentation nor
            # partial mode should release a failed side's vectors or source text.
            outcomes = {goal: self.outcomes[goal] for goal in results}
            evidence, operations = self.trace.supporting_work(outcomes)
        if not withheld and (
            self.req.presentation != "normal" or self.req.policy.include_intermediate
        ):
            out["evidence"] = evidence
            out["result_evidence"] = outcomes
        if self.structured:
            if not answers:
                out.pop("answer")
            requested = {n["capability"] for n in graph if n["id"] in self.d.goals}
            if self.data.passages and "verify" in self.d.goals:
                requested.add("rerank")
            out["operations"] = [
                op
                if self.req.policy.include_intermediate or op["capability"] in requested
                else {k: v for k, v in op.items() if k != "result"}
                for op in operations
                if "result" in op and not withheld
            ]
            out["planning"] = {
                **plan,
                "language": self.structured.language
                if self.explicit
                else self.language,
                "method": "explicit" if self.explicit else "rules",
                "steps": [
                    node["capability"]
                    for node in graph
                    if node["condition"] == "required"
                ],
            }
            if self.structured.assistance != "off":
                out["assistance"] = {"status": "skipped", "reason": "not_qualified"}
            if self.errors:
                out["errors"] = self.errors
                if not results and (not self.req.preview or not self.d.goals):
                    out["status"] = (
                        "abstain"
                        if any(
                            "reviews" in e
                            or "skipped" in e
                            or e["code"] in ("no_matching_line", "ambiguous_line")
                            for e in self.errors
                        )
                        or (
                            len(self.trace.empty_searches) == len(self.errors)
                            and all(e["code"] == "empty_result" for e in self.errors)
                        )
                        else "error"
                    )
                    first = self.errors[0]
                    code = (
                        first["code"]
                        if first["code"] != "ambiguous"
                        else "ambiguous_request"
                    )
                    out["error"] = {"code": code, "message": code}
                    out["failure_trace"]["code"] = code
            return out
        if self.errors:
            out["issues"] = self.errors
            if status == "abstain":
                code = self.errors[0]["code"]
                out["error"] = {"code": code, "message": code}
        if self.req.preview or self.req.presentation == "diagnostic":
            out["plan"] = plan
            out["operations"] = [] if withheld else operations
        if self.req.presentation == "normal" and not self.req.preview:
            out.pop("result")
        return out


def dispatch(
    req: AskRequest | Request, *, path=None, cancelled=None, diagnostics=False
):
    # One clock across policy, source grants, waiting, execution and return.
    started = time.monotonic()
    runs = []
    phase = "admission"
    try:
        req = admitted_request(req)
        budget = limits(req.policy)
        trace = Trace(req.policy, cancelled, started + budget["budget_seconds"])
        trace.check()
        structured = req if isinstance(req, Request) else None
        if structured:
            req = AskRequest(
                instruction=req.prompt or " ",
                inputs=req.inputs,
                file_ref=req.file_ref,
                file_refs=req.file_refs,
                policy=req.policy,
                preview=req.preview,
            )
        phase = "source"
        with ExitStack() as stack:
            paths = (
                path if isinstance(path, list) else [path] if path is not None else []
            )
            tokens = req.file_refs or ([req.file_ref] if req.file_ref else [])
            require(not (paths and tokens) and len(paths) <= 4, "conflicting_sources")
            handles = (
                [(p, None) for p in paths]
                or [(None, t) for t in tokens]
                or [(None, None)]
            )
            for i, (p, t) in enumerate(handles):
                stream, ext = stack.enter_context(selected(p, t))
                trace.check()
                runs.append(
                    Run(
                        req,
                        stream,
                        ext,
                        cancelled,
                        structured=structured,
                        diagnostics=diagnostics,
                        trace=trace,
                        budget=budget,
                        index=i,
                    )
                )
                trace.check()
            runs[0].sources = runs
            if tokens:
                grants = tuple(zip(tokens, (r.stream for r in runs), strict=True))
                for run in runs:
                    run.grants = grants
            phase = "run"
            out = runs[0].execute()
            trace.phase = "return"
        # ExitStack rechecks grants. A late cancellation or timeout must also
        # discard completed results, but must never mask a revoked grant.
        finished = time.monotonic()
        if out["status"] in ("ok", "partial", "preview", "clarify"):
            trace.check()
        out["execution"]["elapsed_ms"] = round((finished - started) * 1000)
        return out
    except (OSError, ValueError, PoolError, csv.Error) as exc:
        code = getattr(exc, "code", "invalid_input")
        failure = (
            runs[0].trace.failure(code)
            if phase == "run"
            else {
                "phase": phase,
                "code": code,
                "charged_steps": [],
                "worker_attempts": 0,
                "worker_errors": [],
            }
        )
        return {
            "schema_version": 1,
            "status": "abstain"
            if isinstance(exc, service.NoMatches)
            or code
            in (
                "unverified",
                "speech_repetition",
                "ambiguous_context",
                "verification_conflict",
                "ambiguous_alignment",
                "insufficient_alignment_support",
                "coverage_conflict",
                "identity_conflict",
                "independent_verification_unavailable",
                "verification_budget",
                "conflict",
            )
            else "error",
            "error": {
                "code": code,
                "message": str(exc)
                if isinstance(exc, PoolError)
                and not (phase == "run" and "align" in runs[0].d.goals)
                else code,
                "retryable": code in ("busy", "timeout", "resource_budget"),
            },
            "answer": f"Request failed ({code}).",
            "issues": [{"code": code}],
            "failure_trace": failure,
            "execution": {
                "steps": [],
                "steps_used": len(failure["charged_steps"]),
                "elapsed_ms": round((time.monotonic() - started) * 1000),
                "rss_scope": "worker_tree_only",
                "models_loaded": None
                if phase == "run" and runs[0].trace.may_have_loaded_models
                else 0,
                "generative_calls": 0,
                **(
                    runs[0].trace.no_match_cost()
                    if phase == "run" and isinstance(exc, service.NoMatches)
                    else {}
                ),
                **(runs[0].trace.alignment_cost(code) if phase == "run" else {}),
                **(runs[0].trace.claim_limit_cost(code) if phase == "run" else {}),
                **(
                    runs[0].trace.claim_conflict_cost()
                    if phase == "run" and code == "conflict"
                    else {}
                ),
                **(
                    runs[0].trace.completed_model_cost(("embed", "rerank"))
                    if phase == "run" and code in ("ambiguous_context", "token_limit")
                    else {}
                ),
                **(runs[0].trace.speech_cost(code) if phase == "run" else {}),
                **(
                    {"memory_failure": exc.details}
                    if phase == "run" and isinstance(exc, service.WorkerBudget)
                    else {}
                ),
            },
        }


def ask(req: AskRequest, *, path=None, cancelled=None):
    return dispatch(req, path=path, cancelled=cancelled)
