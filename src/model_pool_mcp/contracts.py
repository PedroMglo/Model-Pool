from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .errors import PoolError  # noqa: F401 - retained public import

NormalizedCoordinate = Annotated[float, Field(ge=0, le=1, allow_inf_nan=False)]

Capability = Literal[
    "verify_claim",
    "classify",
    "embed",
    "rerank",
    "inspect_python",
    "extract_entities",
    "classify_intent",
    "inspect_code",
    "embed_code",
    "analyze_document",
    "ocr",
    "transcribe",
    "detect_speech_activity",
    "embed_acoustic",
    "solve_linear",
    "check_constraints",
    "optimize_selection",
    "forecast",
    "detect_anomalies",
    "estimate_rate",
    "embed_image",
    "image_signature",
    "embed_visual_query",
    "detect_objects",
    "analyze_video",
    "read_page",
    "read_sheet",
    "count_pages",
    "media_info",
    "stats",
    "anomalies",
    "capacity_plan",
    "literal",
    "semantic",
    "compare",
    "align",
    "fields",
    "count",
    "invoice",
    "rows",
]
Number = Annotated[float, Field(allow_inf_nan=False, ge=-1e9, le=1e9)]
NumericInput = Annotated[Number, Field(strict=True)]
Row = Annotated[list[Number], Field(min_length=1, max_length=32)]
MAX_FILE_B64 = 4 * ((16 * 1024**2 + 2) // 3)

ColumnName = Annotated[str, Field(min_length=1, max_length=128)]


class AlertCosts(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    false_alarm: int = Field(ge=1, le=1_000_000)
    miss: int = Field(ge=1, le=1_000_000)


class RecordWindow(BaseModel):
    """Named projection on an authorised delimited file, with explicit continuation."""

    model_config = ConfigDict(extra="forbid", strict=True)
    columns: list[ColumnName] = Field(min_length=1, max_length=32)
    first_record: int = Field(default=1, ge=1, le=1_000_000)
    record_count: int = Field(default=50, ge=1, le=100)
    equals: dict[ColumnName, Annotated[str, Field(max_length=256)]] = Field(
        default_factory=dict, max_length=16
    )
    delimiter: Literal[",", ";", "\t"] | None = None

    @model_validator(mode="after")
    def unambiguous(self):
        names = [*self.columns, *self.equals]
        if len(set(self.columns)) != len(self.columns) or any(not n.strip() for n in names):
            raise ValueError("Select distinct, named columns")
        return self


class TableSummary(BaseModel):
    model_config = ConfigDict(extra="forbid")
    group_by: list[ColumnName] = Field(default_factory=list, max_length=4)
    equals: dict[ColumnName, Annotated[str, Field(max_length=256)]] = Field(
        default_factory=dict, max_length=16
    )
    sum_column: ColumnName | None = None
    expected_matches: int | None = Field(default=None, strict=True, ge=1, le=1_000_000)
    unique_by: ColumnName | None = None
    expected_keys_sha256: str | None = Field(
        default=None, strict=True, pattern=r"^[0-9a-f]{64}$"
    )
    delimiter: Literal[",", ";", "\t"] | None = None

    @model_validator(mode="after")
    def columns(self):
        if self.expected_keys_sha256 is not None and not self.unique_by:
            raise ValueError("An expected key set requires unique_by")
        names = [*self.group_by, *self.equals]
        if self.sum_column:
            names.append(self.sum_column)
        if self.unique_by:
            names.append(self.unique_by)
        if len(set(self.group_by)) != len(self.group_by) or any(
            not name.strip() for name in names
        ):
            raise ValueError("Invalid column names")
        return self


class AlignmentRecords(BaseModel):
    """Consecutive lines are the unordered fields of a fixed-width record."""

    model_config = ConfigDict(extra="forbid", strict=True)
    size: int = Field(ge=2, le=128)
    minimum: int = Field(ge=2, le=128)

    @model_validator(mode="after")
    def majority(self):
        if not self.size // 2 < self.minimum <= self.size:
            raise ValueError("Record matching requires a strict majority of fields")
        return self


class RankedList(BaseModel):
    """Positions relative to a consumer's ordered corpus for one query."""

    model_config = ConfigDict(extra="forbid", strict=True)
    scope: str = Field(pattern=r"^[a-f0-9]{64}$")
    positions: list[Annotated[int, Field(ge=0)]] = Field(max_length=16)


class RankFusion(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    size: int = Field(ge=1, le=2**31 - 1)
    lists: list[RankedList] = Field(min_length=2, max_length=16)
    limit: int = Field(default=8, ge=1, le=16)
    reserve: bool = False

    @model_validator(mode="after")
    def matching_lists(self):
        if self.reserve and self.limit < len(self.lists):
            raise ValueError("Reserve requires at least one place per list")
        if len({r.scope for r in self.lists}) != 1:
            raise ValueError("Rankings must share the same query and corpus order")
        for r in self.lists:
            if len(set(r.positions)) != len(r.positions) or any(
                i >= self.size for i in r.positions
            ):
                raise ValueError("Invalid candidate positions")
        return self


class UnanimityCheck(BaseModel):
    """Only group equality in one known ranking, scoped to one request."""

    model_config = ConfigDict(extra="forbid", strict=True)
    size: int = Field(ge=1, le=2**31 - 1)
    lists: list[RankedList] = Field(min_length=1, max_length=1)
    limit: int = Field(default=8, ge=1, le=16)
    reserve: bool = False
    unanimity_groups: list[Annotated[int, Field(ge=0, le=15)]] = Field(max_length=16)

    @model_validator(mode="after")
    def check_groups(self):
        positions = self.lists[0].positions
        if (
            self.reserve
            or len(self.unanimity_groups) != len(positions)
            or len(set(positions)) != len(positions)
            or any(i >= self.size for i in positions)
        ):
            raise ValueError("Supply one unreserved list with one group per position")
        return self


class ReservedCheck(BaseModel):
    """Protected prefixes of a fixed, unfinished reserved fusion."""

    model_config = ConfigDict(extra="forbid", strict=True)
    size: int = Field(ge=1, le=2**31 - 1)
    lists: list[RankedList] = Field(min_length=1, max_length=15)
    total_lists: int = Field(ge=2, le=16)
    limit: int = Field(default=8, ge=2, le=16)
    reserve: bool
    protected_groups: list[Annotated[int, Field(ge=0, le=15)]] = Field(max_length=15)

    @model_validator(mode="after")
    def check_prefixes(self):
        if not self.reserve or not len(self.lists) < self.total_lists <= self.limit:
            raise ValueError("Expected unfinished fusion with a positive reservation")
        quota = self.limit // self.total_lists
        positions = []
        for ranking in self.lists:
            if (
                ranking.scope != self.lists[0].scope
                or len(ranking.positions) > quota
                or len(set(ranking.positions)) != len(ranking.positions)
            ):
                raise ValueError("Supply only protected prefixes from the same scope")
            positions.extend(ranking.positions)
        if len(positions) != len(self.protected_groups):
            raise ValueError("Expected one group per supplied position in list order")
        known = {}
        for i, g in zip(positions, self.protected_groups, strict=True):
            if i >= self.size or known.setdefault(i, g) != g:
                raise ValueError("Inconsistent protected position")
        return self


LiteralReference = Annotated[str, Field(strict=True, max_length=160)]


def distinct_references(values):
    return len(set(values)) == len(values) and all(
        s and s == s.strip() and s.isprintable() for s in values
    )


class ClaimPair(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    evidence: str = Field(min_length=1, max_length=12000)
    claim: str = Field(min_length=1, max_length=12000)

    @model_validator(mode="after")
    def nonblank(self):
        if not self.claim.strip() or not self.evidence.strip():
            raise ValueError("Both claim and evidence must contain text")
        return self


MediaMillis = Annotated[int, Field(ge=0, le=604800000, strict=True)]


class SheetWindow(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sheet: int = Field(default=1, ge=1, le=1024)
    first_row: int = Field(default=1, ge=1, le=1048576)
    row_count: int = Field(default=100, ge=1, le=200)


class Inputs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    invoice_currency: str | None = Field(
        default=None, pattern=r"^[A-Z]{3}$", strict=True
    )
    table_summary: TableSummary | None = None
    record_window: RecordWindow | None = None
    text: str | None = Field(default=None, max_length=12000)
    claim: str | None = Field(default=None, max_length=12000)
    claim_pairs: list[ClaimPair] | None = Field(
        default=None, min_length=1, max_length=64
    )
    evidence: str | None = Field(default=None, max_length=12000)
    evidence_mode: Literal["adaptive", "contrast"] = "adaptive"
    retrieval_mode: Literal["rerank", "cooperative", "dual_cosine", "rank_fusion"] = (
        "rerank"
    )
    rank_fusion: RankFusion | UnanimityCheck | ReservedCheck | None = None
    retrieval_overflow: Literal["reject", "pool"] = "reject"
    retrieval_stop: Literal["lexical_margin"] | None = None
    retrieval_support_limit: int | None = Field(default=None, strict=True, ge=1, le=16)
    retrieval_literals: list[LiteralReference] | None = Field(
        default=None, min_length=1, max_length=8
    )
    literal_with: list[LiteralReference] | None = Field(
        default=None, min_length=1, max_length=7
    )
    text_recount: bool = Field(default=False, strict=True)
    retrieval_candidate_limit: int | None = Field(
        default=None, strict=True, ge=2, le=16
    )
    context_size: int | None = Field(default=None, strict=True, ge=1, le=16)
    context_anchors: int | None = Field(default=None, strict=True, ge=1, le=3)
    alignment_mode: Literal[
        "reciprocal",
        "centered",
        "dual_cosine",
        "consensus",
        "cascade",
        "assignment",
        "adaptive",
        "record_review",
    ] = "reciprocal"
    alignment_error_cost: int | None = Field(
        default=None, strict=True, ge=1, le=1_000_000
    )
    alignment_guard: Literal["overlap", "margin", "quantities"] | None = None
    alignment_records: AlignmentRecords | None = None
    alignment_unit: Literal["passage", "line"] = "passage"
    alignment_overflow: Literal["reject", "pool"] = "reject"
    query: str | None = Field(default=None, max_length=12000)
    passages: list[str] = Field(default_factory=list, max_length=16)
    labels: list[str] = Field(default_factory=list, max_length=16)
    texts: list[str] = Field(default_factory=list, max_length=16)
    embedding_batches: list[
        Annotated[list[str], Field(min_length=1, max_length=16)]
    ] = Field(default_factory=list, max_length=4)
    entity_batches: list[Annotated[list[str], Field(min_length=1, max_length=16)]] = (
        Field(default_factory=list, max_length=8)
    )
    embedding_role: Literal["query", "passage"] | None = None
    expected_embedding_representation: Annotated[
        str, Field(min_length=1, max_length=256)
    ] | None = None
    code: str | None = Field(default=None, max_length=100000)
    code_language: Literal["python", "rust", "sql", "json", "yaml"] | None = None
    sql_dialect: str | None = Field(default=None, max_length=40)
    file_b64: str | None = Field(default=None, max_length=MAX_FILE_B64)
    file_type: (
        Literal[
            "pdf",
            "docx",
            "xlsx",
            "pptx",
            "png",
            "jpg",
            "jpeg",
            "tiff",
            "wav",
            "mp3",
            "flac",
            "m4a",
            "ogg",
            "oga",
            "mp4",
            "mkv",
            "webm",
            "mov",
        ]
        | None
    ) = None
    matrix: list[Row] = Field(default_factory=list, max_length=1024)
    anomaly_windows: list[
        Annotated[list[Row], Field(min_length=10, max_length=1024)]
    ] = Field(default_factory=list, max_length=16)
    values: list[NumericInput] = Field(default_factory=list, max_length=1024)
    forecast_history: list[Number | None] = Field(default_factory=list, max_length=1024)
    scenario_bounds: list[Number | None] | None = Field(
        default=None, min_length=2, max_length=2
    )
    weights: list[NumericInput] = Field(default_factory=list, max_length=100)
    selection_max_items: int | None = Field(default=None, ge=1, le=100, strict=True)
    capacity: NumericInput | None = None
    page: int = Field(default=1, ge=1, le=100000)
    sheet_window: SheetWindow | None = None
    page_order: Literal["native", "rows", "scan"] = "native"
    table_grid: bool = Field(default=False, strict=True)
    document_pages: (
        tuple[
            Annotated[int, Field(ge=1, le=100000)],
            Annotated[int, Field(ge=1, le=100000)],
        ]
        | None
    ) = None
    ocr_language: Literal["pt", "en", "multilingual"] | None = None
    speech_decoding: Literal["adaptive", "fixed"] = "adaptive"
    speech_repetition_guard: bool = False
    speech_recovery: Literal["pt_small"] | None = None
    period: int | None = Field(default=None, ge=2, le=128)
    anomaly_mode: Literal["retrospective", "latest", "temporal"] | None = None
    forecast_mode: Literal[
        "rolling",
        "local",
        "phase",
        "phase_peak",
        "capacity_cost",
        "capacity_alert",
        "prequential",
        "seasonal_single",
        "seasonal_pair",
        "seasonal_fixed",
    ] = "rolling"
    forecast_members: (
        list[
            Literal[
                "last",
                "seasonal_naive",
                "seasonal_median",
                "level_transfer",
                "history_median",
            ]
        ]
        | None
    ) = Field(default=None, min_length=1, max_length=2)
    alert_costs: AlertCosts | None = None
    alert_selector: Literal["cost", "brier"] | None = None
    alert_scenarios: list[AlertCosts] = Field(default_factory=list, max_length=3)
    video_seconds: int = Field(default=180, ge=1, le=300)
    media_window_ms: tuple[MediaMillis, MediaMillis] | None = None
    acoustic_segment_ms: int | None = Field(
        default=None, ge=50, le=5000, multiple_of=10, strict=True
    )
    acoustic_gap_policy: Literal["reject", "report"] = "reject"
    acoustic_representation: Literal["texture", "encoder_mean"] = "texture"
    video_sampling: Literal["adaptive", "uniform", "scene"] = "adaptive"
    video_cut_mode: Literal["standard", "sensitive"] = "standard"
    video_ocr_region: (
        tuple[
            NormalizedCoordinate,
            NormalizedCoordinate,
            NormalizedCoordinate,
            NormalizedCoordinate,
        ]
        | None
    ) = None
    video_embeddings: bool = False
    video_deduplicate: bool = False
    horizon: int = Field(default=3, ge=1, le=30)

    @model_validator(mode="after")
    def bound_items(self):
        if self.media_window_ms is not None:
            start, end = self.media_window_ms
            if not 0 < end - start <= 300000:
                raise ValueError("A media window must contain 1 to 300000 milliseconds")
        if self.acoustic_gap_policy == "report" and self.acoustic_segment_ms is None:
            raise ValueError("Gap reporting requires a segmented acoustic request")
        if self.acoustic_representation == "encoder_mean":
            width = self.acoustic_segment_ms
            if width is None and self.media_window_ms:
                start, end = self.media_window_ms
                width = end - start
            if width is not None and width != 5000:
                raise ValueError("Encoder mean requires complete five-second windows")
        if self.acoustic_segment_ms is not None:
            if self.media_window_ms is None:
                raise ValueError("An acoustic batch needs an explicit interval")
            width = self.acoustic_segment_ms
            start, end = self.media_window_ms
            if (end - start) % width or (end - start) // width > 32:
                raise ValueError("Select 1–32 complete acoustic segments")
        if self.video_ocr_region is not None:
            left, top, right, bottom = self.video_ocr_region
            if left >= right or top >= bottom:
                raise ValueError("Video OCR region must have positive width and height")
        if self.claim_pairs:
            if (
                any(
                    x is not None
                    for x in (
                        self.claim,
                        self.evidence,
                        self.query,
                        self.text,
                        self.file_b64,
                        self.file_type,
                    )
                )
                or self.passages
                or self.texts
                or self.evidence_mode != "adaptive"
            ):
                raise ValueError(
                    "Use direct claim pairs without another evidence source"
                )
            if sum(len(p.claim) + len(p.evidence) for p in self.claim_pairs) > 120000:
                raise ValueError("Claim pairs exceed the text budget")
        if (self.forecast_mode == "seasonal_fixed") != (
            self.forecast_members is not None
        ):
            raise ValueError(
                "Supply forecast_members only and always for seasonal_fixed"
            )
        if self.forecast_members and len(set(self.forecast_members)) != len(
            self.forecast_members
        ):
            raise ValueError("Choose distinct seasonal rules")
        if (self.retrieval_mode == "rank_fusion") != (self.rank_fusion is not None):
            raise ValueError("Rank fusion requires supplied rankings and explicit mode")
        if self.rank_fusion and any(
            k not in ("retrieval_mode", "rank_fusion")
            for k in self.model_dump(exclude_defaults=True)
        ):
            raise ValueError("Supply only private rankings for rank fusion")
        literals = self.retrieval_literals
        if literals is not None and (
            self.retrieval_support_limit is None or not distinct_references(literals)
        ):
            raise ValueError(
                "Supply distinct, printable, trimmed literals with a support limit"
            )
        if self.text_recount and self.model_dump(exclude_defaults=True).keys() - {
            "text",
            "query",
            "text_recount",
        }:
            raise ValueError(
                "Text recount accepts only plain text and an optional literal query"
            )
        if self.literal_with is not None and (
            not self.query
            or len(self.query) > 160
            or not distinct_references([self.query, *self.literal_with])
            or self.model_dump(exclude_defaults=True).keys()
            - {"text", "query", "literal_with"}
        ):
            raise ValueError(
                "Supply query and literal_with as distinct printable references with text or a text grant"
            )
        if self.retrieval_candidate_limit is not None and (
            self.retrieval_support_limit is None
            or self.retrieval_support_limit > self.retrieval_candidate_limit
        ):
            raise ValueError(
                "A candidate limit requires a support limit no larger than itself"
            )
        if self.retrieval_support_limit is not None and (
            self.retrieval_mode != "cooperative"
            or self.retrieval_stop
            or (self.context_anchors or 1) != 1
        ):
            raise ValueError(
                "Confirmation requires cooperative retrieval with one anchor and no lexical stopping"
            )
        if self.retrieval_stop and (
            self.retrieval_mode != "cooperative" or (self.context_anchors or 1) != 1
        ):
            raise ValueError(
                "Lexical stopping requires cooperative retrieval and one anchor"
            )
        if self.retrieval_overflow == "pool" and self.retrieval_mode != "cooperative":
            raise ValueError("Retrieval pooling requires cooperative mode")
        if self.context_anchors and self.context_anchors > (self.context_size or 0):
            raise ValueError("Set context_size at least as large as context_anchors")
        if self.speech_recovery and (
            self.speech_decoding != "fixed" or not self.speech_repetition_guard
        ):
            raise ValueError(
                "Speech recovery requires fixed decoding and the repetition guard"
            )
        if self.alignment_mode == "centered":
            if self.alignment_unit != "line" or self.alignment_records:
                raise ValueError("Centered alignment requires individual lines")
        elif self.alignment_mode == "record_review":
            if not self.alignment_records or self.alignment_unit != "line":
                raise ValueError(
                    "Record review requires line units and alignment_records"
                )
        elif (
            self.alignment_records or self.alignment_unit == "line"
        ) and self.alignment_mode not in (
            "reciprocal",
            "consensus",
        ):
            raise ValueError(
                "Record and line matching require reciprocal or consensus alignment"
            )
        if self.alignment_guard == "quantities":
            if self.alignment_unit != "line" or (
                self.alignment_mode != "record_review" and self.alignment_records
            ):
                raise ValueError("Check quantities on whole lines or record headings")
        elif self.alignment_guard is not None and self.alignment_mode != "adaptive":
            raise ValueError("The overlap guard requires adaptive alignment")
        if (self.alignment_mode == "adaptive") != (
            self.alignment_error_cost is not None
        ):
            raise ValueError(
                "Supply alignment_error_cost only and always for adaptive alignment"
            )
        if (self.forecast_mode in ("capacity_cost", "capacity_alert")) != (
            self.alert_costs is not None
        ):
            raise ValueError(
                "Supply alert_costs only and always for capacity_cost or capacity_alert"
            )
        if self.alert_selector is not None and self.forecast_mode != "capacity_alert":
            raise ValueError("Alert selector requires capacity_alert")
        if self.alert_scenarios:
            if self.forecast_mode != "capacity_alert":
                raise ValueError("Alert scenarios require capacity_alert")
            from fractions import Fraction

            ratios = {
                Fraction(c.miss, c.false_alarm)
                for c in [self.alert_costs, *self.alert_scenarios]
            }
            if len(ratios) != 1 + len(self.alert_scenarios):
                raise ValueError("Supply distinct relative costs")
        if self.alert_costs and self.capacity is None:
            raise ValueError("Alert costs require a capacity")
        if self.anomaly_windows:
            if self.matrix or self.values or self.forecast_history:
                raise ValueError("Supply only independent windows")
            if sum(len(r) for w in self.anomaly_windows for r in w) > 32768:
                raise ValueError("Window collection exceeds 32768 values")
            if any(len(r) != len(w[0]) for w in self.anomaly_windows for r in w):
                raise ValueError("Each observation window must be rectangular")
        if self.scenario_bounds is not None:
            low, high = self.scenario_bounds
            if low is not None and high is not None and low > high:
                raise ValueError("Inverted scenario bounds")
        if self.forecast_history and self.values:
            raise ValueError("Supply either values or forecast_history")
        if self.embedding_batches and (
            self.entity_batches or self.passages or self.query or self.anomaly_windows
        ):
            raise ValueError("Conflicting embedding sources")
        if self.entity_batches or self.embedding_batches:
            groups = self.entity_batches or self.embedding_batches
            items = [text for batch in groups for text in batch]
            if (
                self.text
                or self.texts
                or self.code
                or self.file_type
                or self.file_b64
                or sum(map(len, items)) > 192000
                or any(not item.strip() or len(item) > 12000 for item in items)
            ):
                kind = "entity" if self.entity_batches else "embedding"
                raise ValueError(f"Invalid or conflicting {kind} batches")
        for name in ("passages", "labels", "texts"):
            limit = 160 if name == "labels" else 12000
            if any(
                not item.strip() or len(item) > limit for item in getattr(self, name)
            ):
                raise ValueError(f"{name}: empty or oversized item")
        return self


FileRef = Annotated[str, Field(pattern=r"^local:[0-9a-f]{64}$")]


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid")
    version: Literal[1] = 1
    risk: Literal["standard", "critical"] = "standard"
    minimum_quality: Literal["experimental", "qualified", "preferred"] = "experimental"
    profile: Literal["adaptive", "reproducible"] = "adaptive"
    fingerprint: str | None = Field(default=None, pattern=r"^[a-f0-9]{64}$")
    exclude: list[Capability] = Field(default_factory=list, max_length=40)
    exclude_models: list[
        Annotated[str, Field(pattern=r"^[a-zA-Z0-9][a-zA-Z0-9._-]{0,95}$")]
    ] = Field(default_factory=list, max_length=64)
    max_seconds: int = Field(default=1200, ge=1, le=1200)
    max_mib: int = Field(default=65536, ge=1, le=65536)
    max_threads: int = Field(default=16, ge=1, le=16)
    max_steps: int = Field(default=64, ge=1, le=64)
    max_vram_mib: int = Field(default=0, ge=0, le=65536)
    include_intermediate: bool = False
    include_image_text: bool = False

    @model_validator(mode="after")
    def pin(self):
        if (self.profile == "reproducible") != bool(self.fingerprint):
            raise ValueError("Supply a fingerprint exactly for reproducible requests")
        return self


class Envelope(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal[1] = 1
    policy: Policy = Field(default_factory=Policy)
    file_ref: FileRef | None = None
    file_refs: list[FileRef] = Field(default_factory=list, max_length=4)
    preview: bool = False

    @model_validator(mode="after")
    def distinct_sources(self):
        if (self.file_refs and self.file_ref) or len(set(self.file_refs)) != len(
            self.file_refs
        ):
            raise ValueError("Use distinct grants and one source syntax")
        return self


class Request(Envelope):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(default="", max_length=4000)
    capabilities: list[Capability] = Field(default_factory=list, max_length=4)
    language: Literal["pt", "en", "multilingual"] = "multilingual"
    inputs: Inputs
    assistance: Literal["off", "auto", "synthesize"] = "off"
    allow_partial: bool = False

    @model_validator(mode="after")
    def unique(self):
        if len(set(self.capabilities)) != len(self.capabilities):
            raise ValueError("Duplicate capabilities")
        return self


class AskRequest(Envelope):
    instruction: str = Field(min_length=1, max_length=4000)
    inputs: Inputs = Field(default_factory=Inputs)
    presentation: Literal["normal", "structured", "diagnostic"] = "structured"
