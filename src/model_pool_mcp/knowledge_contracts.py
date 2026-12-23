"""Storage-neutral v1 contracts for chunks, search and evidence."""

import math
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    FiniteFloat,
    StringConstraints,
    field_validator,
    model_validator,
)

from .contracts import Policy

Identifier = Annotated[
    str, StringConstraints(min_length=1, max_length=256, pattern=r"^\S+$")
]
Label = Annotated[str, StringConstraints(min_length=1, max_length=256)]
Excerpt = Annotated[str, StringConstraints(min_length=1, max_length=1200)]
Metadata = Annotated[dict[Identifier, Label], Field(max_length=16)]
Language = Literal["pt", "en", "multilingual"]
Strategy = Literal["lexical", "dense", "hybrid"]
Channel = Literal["provided", "lexical", "dense"]
Page = Annotated[int, Field(ge=1, le=100000, strict=True)]
Modality = Literal["text", "code", "image", "audio", "video", "structured"]
MEDIA_MODALITIES = frozenset({"image", "audio", "video"})
Derivation = Literal[
    "native_text",
    "ocr",
    "transcript",
    "structured_record",
    "translated_text",
    "direct_observation",
    "human_annotation",
    "detection",
    "model_inference",
]
TEXT_DERIVATIONS = frozenset({"native_text", "ocr", "transcript", "structured_record"})
Seconds = Annotated[FiniteFloat, Field(ge=0, le=10**10)]
Coordinate = Annotated[FiniteFloat, Field(ge=0, le=1)]


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Region(Contract):
    coordinate_space: Literal["normalized_top_left"] = "normalized_top_left"
    xyxy: tuple[Coordinate, Coordinate, Coordinate, Coordinate]

    @model_validator(mode="after")
    def check_bounds(self):
        left, top, right, bottom = self.xyxy
        if not (left < right and top < bottom):
            raise ValueError("Region must have positive width and height")
        return self


class SourceReference(Contract):
    source_id: Identifier | None = None
    document_id: Identifier | None = None
    page: Page | None = None
    section: Label | None = None
    parent_id: Identifier | None = None
    revision: Label | None = None
    locator: Label | None = None
    modality: Modality | None = None
    timestamp_start: Seconds | None = None
    timestamp_end: Seconds | None = None
    segment_id: Identifier | None = None
    region: Region | None = None
    provenance: Metadata = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_time(self):
        if self.timestamp_end is not None and (
            self.timestamp_start is None or self.timestamp_end <= self.timestamp_start
        ):
            raise ValueError("Temporal interval requires ordered start and end")
        if self.timestamp_start is not None and self.modality not in ("audio", "video"):
            raise ValueError("Temporal position requires an audio or video source")
        return self


class Representation(Contract):
    representation_id: Label
    revision: Label
    dimension: int = Field(ge=1, le=4096, strict=True)

    @field_validator("representation_id", "revision")
    @classmethod
    def identified(cls, value):
        if not value.strip():
            raise ValueError(
                "A representation requires a nonblank identity and revision"
            )
        return value


class VectorRoute(Contract):
    modality: Modality
    processing: Label


class VectorProfile(Contract):
    """Allowed query and source projections for one exact vector space."""

    queries: list[VectorRoute] = Field(min_length=1, max_length=16)
    indexed: list[VectorRoute] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def unique_routes(self):
        for routes in (self.queries, self.indexed):
            if len({(r.modality, r.processing) for r in routes}) != len(routes):
                raise ValueError("Vector routes must be distinct")
            if any(not r.processing.strip() for r in routes):
                raise ValueError("Processing names cannot be blank")
        return self

    def accepts_query(self, query):
        return any(
            route.modality == query.modality and route.processing == query.processing
            for route in self.queries
        )

    def accepts_item(self, candidate):
        return any(
            route.modality == candidate.source.modality
            and route.processing == candidate.embedding_processing
            for route in self.indexed
        )


VectorValues = Annotated[list[FiniteFloat], Field(min_length=1, max_length=4096)]


def check_vector(values, representation):
    if representation is None or len(values) != representation.dimension:
        raise ValueError("Vector must match the declared dimension")
    if (
        any(not math.isfinite(value) or abs(value) > 1e10 for value in values)
        or max(map(abs, values)) < 1e-30
    ):
        raise ValueError("Expected a nonzero vector within the supported numeric range")


class QueryVector(Contract):
    representation: Representation
    role: Literal["query"] = "query"
    modality: Modality | None = None
    processing: Label | None = None
    values: VectorValues

    @model_validator(mode="after")
    def check_dimension(self):
        check_vector(self.values, self.representation)
        return self


class EvidenceAnnotations(Contract):
    derivation: Derivation | None = None
    model: Label | None = None
    model_revision: Label | None = None
    quality: Metadata = Field(default_factory=dict)
    related_ids: list[Identifier] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def check_annotations(self):
        if (self.model is None) != (self.model_revision is None):
            raise ValueError("Model provenance requires both identity and revision")
        if len(set(self.related_ids)) != len(self.related_ids):
            raise ValueError("Related evidence IDs must be unique")
        return self


class Segment(EvidenceAnnotations):
    id: Identifier
    text: str = Field(min_length=1, max_length=100000)
    source: SourceReference = Field(default_factory=SourceReference)
    offset: int = Field(default=0, ge=0, le=10**12, strict=True)
    metadata: Metadata = Field(default_factory=dict)

    @model_validator(mode="after")
    def check_media_derivation(self):
        if (
            self.source.modality in MEDIA_MODALITIES
            and self.derivation is None
            and self.text.strip()
        ):
            raise ValueError(
                "A multimedia excerpt must declare how its text was derived"
            )
        return self


class ChunkRequest(Contract):
    schema_version: Literal[1] = 1
    segments: list[Segment] = Field(min_length=1, max_length=64)
    strategy: Literal["fixed", "recursive"] = "recursive"
    size: int = Field(default=480, ge=64, le=1200, strict=True)
    overlap: int = Field(default=64, ge=0, le=400, strict=True)

    @model_validator(mode="after")
    def bounds(self):
        if self.overlap * 2 > self.size:
            raise ValueError("Overlap must be at most half the chunk size")
        if len({s.id for s in self.segments}) != len(self.segments):
            raise ValueError("Segment identifiers must be unique")
        if sum(len(s.text) for s in self.segments) > 192000:
            raise ValueError("Segments exceed the text budget")
        return self


class SourceLink(Contract):
    """A literal mention and a versioned target within the same retrieval scope."""

    source_id: Identifier
    revision: Label
    document_id: Identifier | None = None
    start: int = Field(ge=0, lt=1200, strict=True)
    quote: Label

    @model_validator(mode="after")
    def identified(self):
        if not self.revision.strip() or not self.quote.strip():
            raise ValueError("A link needs a revision and a nonblank mention")
        return self


class CandidateAnnotations(EvidenceAnnotations):
    embedding_processing: Label | None = None
    source_links: list[SourceLink] | None = Field(
        default=None, min_length=1, max_length=5
    )


class Candidate(CandidateAnnotations):
    id: Identifier
    text: Excerpt | None = None
    source: SourceReference
    start: int | None = Field(default=None, ge=0, le=10**12, strict=True)
    end: int | None = Field(default=None, ge=1, le=10**12 + 1200, strict=True)
    metadata: Metadata = Field(default_factory=dict)
    representation: Representation | None = None

    @model_validator(mode="after")
    def check_offsets(self):
        if self.text is not None and not self.text.strip():
            raise ValueError("Candidate text must contain content")
        if self.text is None and (
            self.source.source_id is None
            or self.source.modality not in MEDIA_MODALITIES
        ):
            raise ValueError(
                "Non-textual evidence requires an identified multimedia source"
            )
        if self.derivation in TEXT_DERIVATIONS and self.text is None:
            raise ValueError("A textual derivative requires text")
        if (
            self.text is not None
            and self.source.modality in MEDIA_MODALITIES
            and self.derivation is None
        ):
            raise ValueError(
                "A multimedia excerpt must declare how its text was derived"
            )
        if self.embedding_processing and self.representation is None:
            raise ValueError(
                "Embedding processing requires an identified representation"
            )
        if self.id in self.related_ids:
            raise ValueError("Related evidence IDs cannot include the candidate")
        if self.source_links:
            if (
                not self.source.source_id
                or not (self.source.revision or "").strip()
                or not self.text
                or any(
                    self.text[link.start : link.start + len(link.quote)] != link.quote
                    for link in self.source_links
                )
            ):
                raise ValueError("Links need literal mentions in a versioned excerpt")
            targets = {
                (link.source_id, link.document_id, link.revision)
                for link in self.source_links
            }
            if len(targets) != len(self.source_links):
                raise ValueError("Supply at most one mention per target")
        if (self.start is None) != (self.end is None) or (
            self.start is not None
            and (self.text is None or self.end - self.start != len(self.text))
        ):
            raise ValueError(
                "Offsets must bound the exact excerpt in Unicode characters"
            )
        return self


class EncodeChunksRequest(Contract):
    schema_version: Literal[1] = 1
    chunks: list[Candidate] = Field(min_length=1, max_length=64)
    expected_representation: Representation | None = None
    language: Language = "multilingual"
    policy: Policy = Field(default_factory=Policy)

    @model_validator(mode="after")
    def distinct(self):
        if any(chunk.text is None for chunk in self.chunks):
            raise ValueError("Text encoder needs textual chunks")
        if len({chunk.id for chunk in self.chunks}) != len(self.chunks):
            raise ValueError("Chunk identifiers must be unique")
        return self


class TimeWindow(Contract):
    start: Seconds
    end: Seconds

    @model_validator(mode="after")
    def ordered(self):
        if self.end <= self.start:
            raise ValueError("A time window requires start < end")
        return self

    def matches(self, source: SourceReference):
        start, end = source.timestamp_start, source.timestamp_end
        if start is None or start >= self.end:
            return False
        return end > self.start if end is not None else start >= self.start


class SearchFilter(Contract):
    modality: Modality | None = None
    source_id: Identifier | None = None
    document_id: Identifier | None = None
    section: Label | None = None
    parent_id: Identifier | None = None
    segment_id: Identifier | None = None
    revision: Label | None = None
    derivation: Derivation | None = None
    page: Page | None = None
    metadata: Metadata = Field(default_factory=dict)
    time_window: TimeWindow | None = None

    def matches(self, candidate):
        return (
            all(
                getattr(self, field) is None
                or getattr(self, field) == getattr(candidate.source, field)
                for field in SOURCE_FILTER_FIELDS
            )
            and (self.derivation is None or candidate.derivation == self.derivation)
            and all(candidate.metadata.get(k) == v for k, v in self.metadata.items())
            and (self.time_window is None or self.time_window.matches(candidate.source))
        )


SOURCE_FILTER_FIELDS = (
    "source_id",
    "document_id",
    "section",
    "page",
    "modality",
    "parent_id",
    "segment_id",
    "revision",
)


class EncodedItem(Contract):
    candidate: Candidate
    vector: VectorValues

    @model_validator(mode="after")
    def check_dimension(self):
        check_vector(self.vector, self.candidate.representation)
        return self


class VectorCollection(Contract):
    """An ephemeral, caller-supplied collection in a single declared space."""

    id: Identifier
    query: QueryVector
    vector_profile: VectorProfile
    items: list[EncodedItem] = Field(min_length=1, max_length=64)

    @model_validator(mode="after")
    def check_space(self):
        if not self.vector_profile.accepts_query(self.query):
            raise ValueError("Query has an undeclared vector route")
        if len({i.candidate.id for i in self.items}) != len(self.items):
            raise ValueError("Duplicate collection candidate")
        for item in self.items:
            if (
                item.candidate.representation != self.query.representation
                or not self.vector_profile.accepts_item(item.candidate)
            ):
                raise ValueError("Collection contains an incompatible vector")
        return self


class Hit(Contract):
    candidate: Candidate
    raw_score: FiniteFloat | None = None


class Ranking(Contract):
    id: Identifier
    channel: Channel
    hits: list[Hit] = Field(max_length=64)
    representation: Representation | None = None

    @model_validator(mode="after")
    def check_rank(self):
        ids = {hit.candidate.id for hit in self.hits}
        if len(ids) != len(self.hits):
            raise ValueError("A ranking cannot repeat a candidate")
        if self.channel == "dense":
            if self.representation is None or any(
                hit.candidate.representation != self.representation for hit in self.hits
            ):
                raise ValueError(
                    "Dense ranking requires matching representation for every hit"
                )
        elif self.representation is not None:
            raise ValueError("Only dense rankings declare a representation")
        return self


class SearchRequest(Contract):
    query: Excerpt | None = None
    strategy: Strategy
    vector: QueryVector | None = None
    filters: SearchFilter = Field(default_factory=SearchFilter)
    pool_size: int = Field(default=16, ge=1, le=64, strict=True)
    timeout_seconds: int = Field(default=8, ge=1, le=30, strict=True)

    @model_validator(mode="after")
    def check_vector(self):
        if self.query is not None and not self.query.strip():
            raise ValueError("Search text must be nonblank")
        if self.strategy != "dense" and self.query is None:
            raise ValueError("Lexical and hybrid search require query text")
        if (self.strategy == "lexical") != (self.vector is None):
            raise ValueError("Dense and hybrid search require a query vector")
        return self


class ProviderDescription(Contract):
    id: Identifier
    strategies: list[Strategy] = Field(min_length=1, max_length=3)
    representation: Representation | None = None
    vector_profile: VectorProfile | None = None

    @model_validator(mode="after")
    def check_profile(self):
        if self.vector_profile and self.representation is None:
            raise ValueError("A vector profile requires a representation")
        return self


class Citation(Contract):
    """An exact quote with a zero-based offset into one candidate's text."""

    candidate_id: Identifier
    start: int = Field(ge=0, lt=1200, strict=True)
    quote: Excerpt
    revision: Label | None = None

    @model_validator(mode="after")
    def bounded(self):
        if not self.quote.strip() or self.start + len(self.quote) > 1200:
            raise ValueError("A citation must be a nonblank slice of one excerpt")
        return self


class CoverageRequirement(Contract):
    id: Identifier
    filters: SearchFilter
    minimum_sources: int = Field(default=1, ge=1, le=16, strict=True)


class QuantityComparison(Contract):
    """Caller-selected observations of a single field in a single unit."""

    id: Identifier
    unit: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z%]{1,12}$")]
    decimal_separator: Literal[".", ","]
    citations: list[Citation] = Field(min_length=1, max_length=16)

    @model_validator(mode="after")
    def scoped(self):
        if any(not (cite.revision or "").strip() for cite in self.citations):
            raise ValueError("A quantity needs a versioned citation")
        if len({c.candidate_id for c in self.citations}) != len(self.citations):
            raise ValueError("Compare at most one field per excerpt")
        return self


class Claim(Contract):
    id: Identifier
    text: Excerpt
    citations: list[Citation] = Field(default_factory=list, max_length=16)

    @model_validator(mode="after")
    def distinct_citations(self):
        if len({c.candidate_id for c in self.citations}) != len(self.citations):
            raise ValueError("Supply at most one citation per excerpt per claim")
        return self


class ProviderSearch(Contract):
    id: Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^\S+$")]
    provider_id: Identifier
    search: SearchRequest


class ReferenceExpansion(Contract):
    """Reserve part of one dense candidate pool for a single reference hop."""

    seeds: int = Field(default=2, ge=1, le=2, strict=True)
    targets: int = Field(default=4, ge=1, le=4, strict=True)
    per_target: int = Field(default=2, ge=1, le=2, strict=True)

    def primary_slots(self, pool_size):
        return pool_size - self.targets * self.per_target


class KnowledgeRequest(Contract):
    schema_version: Literal[1] = 1
    query: Excerpt | None = None
    fusion: Literal["same_space", "independent_rankings"] = "same_space"
    rankings: list[Ranking] = Field(default_factory=list, max_length=8)
    collections: list[VectorCollection] = Field(default_factory=list, max_length=4)
    provider_id: Identifier | None = None
    search: SearchRequest | None = None
    searches: list[ProviderSearch] = Field(default_factory=list, max_length=4)
    filters: SearchFilter = Field(default_factory=SearchFilter)
    limit: int = Field(default=8, ge=1, le=16, strict=True)
    selection: Literal["ranked", "distinct_parents"] = "ranked"
    follow_references: ReferenceExpansion | None = None
    temporal_alignment: bool = Field(default=False, strict=True)
    rerank: bool = False
    claims: list[Claim] = Field(default_factory=list, max_length=4)
    quantities: list[QuantityComparison] = Field(default_factory=list, max_length=8)
    requirements: list[CoverageRequirement] = Field(default_factory=list, max_length=8)
    entity_labels: list[
        Annotated[str, StringConstraints(min_length=1, max_length=160)]
    ] = Field(default_factory=list, max_length=16)
    language: Language = "multilingual"
    policy: Policy = Field(default_factory=Policy)

    @field_validator("query")
    @classmethod
    def nonblank(cls, value):
        if value is not None and not value.strip():
            raise ValueError("Query must contain text")
        return value

    @model_validator(mode="after")
    def check_mode(self):
        if self.follow_references:
            if (
                self.rankings
                or self.searches
                or (self.search is None and len(self.collections) != 1)
                or (self.search is not None and self.search.strategy != "dense")
            ):
                raise ValueError(
                    "Reference expansion requires one dense search or one collection"
                )
            pool = self.search.pool_size if self.search is not None else 16
            if (
                self.follow_references.primary_slots(pool)
                < self.follow_references.seeds
            ):
                raise ValueError(
                    "Insufficient candidate budget for seeds and linked evidence"
                )
        if self.collections:
            if self.provider_id is not None or self.search is not None or self.searches:
                raise ValueError("Vector collections are consumer-only")
            if sum(len(i.vector) for c in self.collections for i in c.items) > 65536:
                raise ValueError("Collection vectors exceed the value budget")
            if len(self.rankings) + len(self.collections) > 8:
                raise ValueError("Supply at most eight consumer rankings in total")
        if self.rerank and self.query is None:
            raise ValueError("The textual cross-encoder requires query text")
        if self.searches:
            if self.rankings or self.search is not None or self.provider_id is not None:
                raise ValueError("Multiple searches require the searches field alone")
            if len(self.searches) < 2:
                raise ValueError("Use search for a single provider search")
            if len({item.id for item in self.searches}) != len(self.searches):
                raise ValueError("Search identifiers must be unique")
        elif self.provider_id is None:
            if self.search is not None or not (self.rankings or self.collections):
                raise ValueError(
                    "Supply at least one consumer ranking or one provider search"
                )
        elif self.rankings or self.search is None or self.query != self.search.query:
            raise ValueError(
                "Provider mode requires one matching search and no consumer rankings"
            )
        if (
            self.search is not None or self.searches
        ) and self.filters != SearchFilter():
            raise ValueError("Supply provider filters inside search")
        if self.search is not None and self.limit > self.search.pool_size:
            raise ValueError("Result limit cannot exceed the provider candidate pool")
        lists = [*self.rankings, *self.collections]
        if len({rank.id for rank in lists}) != len(lists):
            raise ValueError("Ranking identifiers must be unique")
        if len({claim.id for claim in self.claims}) != len(self.claims) or any(
            not claim.text.strip() for claim in self.claims
        ):
            raise ValueError("Claims require unique identifiers and nonblank text")
        if len({item.id for item in self.requirements}) != len(self.requirements):
            raise ValueError("Coverage requirement identifiers must be unique")
        if len({item.id for item in self.quantities}) != len(self.quantities):
            raise ValueError("Quantity comparison identifiers must be unique")
        if any(not label.strip() for label in self.entity_labels) or len(
            {label.strip().casefold() for label in self.entity_labels}
        ) != len(self.entity_labels):
            raise ValueError("Specify distinct nonblank entity labels")
        return self
