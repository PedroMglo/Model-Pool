# Document and knowledge intelligence v1

The standalone MCP exposes the experimental tools below. Use
`capabilities().knowledge` for tool and provider discovery and MCP
`tools/list` for the request schemas. The established `analyze` and `embed`
contracts still work with their existing defaults.

| Tool | Request and result |
| --- | --- |
| `analyze` | `read_page` with `page_order: "scan"` inspects a single PDF page. `count_pages` returns the total for bounded page iteration. |
| `analyze` | `analyze_document` with `document_pages: [first, last]` requests an inclusive PDF range, up to 30 pages. Read the `result.layout` schema v1 and its continuation pointer. |
| `chunk_v1` | `segments` with exact text, opaque ID and optional source reference. Returns fixed or recursive character slices with half-open offsets. |
| `embed_chunks_v1` | Up to 64 chunks. Returns ordered candidate/vector pairs, passage role, representation ID, revision, dimension and encoder provenance. |
| `knowledge_v1` | Supplied rankings and vector collections, or up to four registered searches. Returns attributed hits, optional coverage checks, references, reranking and claim review. |
| `observe_media_v1` | One granted or inline source. Returns the specialist observations and any actual vectors with source-local references. |
| `ask_sources_v1` | One question and one to four granted sources. Returns located excerpts, independent visual leads, coverage and unresolved gaps. |

## Questions over granted sources

Pass filenames only to the local CLI. The examples below show how to
choose whole files, a time interval, an exact record or different regions
of two documents.

```bash
model-pool ask-sources 'What does the announcement say about London and what appears on the board?' --file arrivals.mp4 --file radio.wav --file manifest.csv --language en --json
model-pool ask-sources 'Em que momento aparece o horário?' --file noticias.webm --media-window-ms 30000 60000 --json
model-pool ask-sources 'Onde consulto o arquivo A17?' --file examples/knowledge-sample.csv --strategy lexical --require 1 A17 --unique 1
model-pool ask-sources 'Qual a regra de fevereiro que se aplica ao aviso?' --file aviso.pdf --file taxas.xlsx \
  --scope 1 '{"pages":[2,4]}' --scope 2 '{"sheet_window":{"sheet":2,"first_row":1,"row_count":40}}' --selection per_source
```

For several files, repeat `--scope` with a one-based file number and one
selector per file. A file with no selector is considered in full within
the published limits. The individual `--pages`, `--media-window-ms`,
`--record-window` and `--sheet-window` options select a region when only
one file is supplied.

For MCP, a trusted local client grants each selected file. Revoke those
grants in a finally block. The server only accepts opaque file references.
Use one call with the following argument shape. Replace both placeholders.

```json
{
  "request": {
    "question": "O aviso de crédito corresponde à tabela de fevereiro?",
    "sources": [
      {"file_ref": "GRANT_FOR_NOTICE"},
      {"file_ref": "GRANT_FOR_WORKBOOK", "sheet_window": {"sheet": 2, "first_row": 1, "row_count": 40}}
    ],
    "selection": "per_source",
    "language": "multilingual",
    "limit": 5
  }
}
```

* Source IDs follow input order. The revision is SHA-256 of the selected
  file. Each repeated digest points to its first occurrence. Grant validity
  and identity are checked across the request, including after ranking.
* `pages` selects inclusive one-based PDF pages. `record_window` and
  `sheet_window` use the existing bounded selectors. Without a selector,
  CSV and TSV use a named header of up to 32 unique columns and automatic
  continuation. Use a record selector for other delimiters or for a subset.
  Spreadsheet formulas are returned unevaluated. Check the visibility of
  each sheet. Offsets in projections refer to the displayed JSON or Markdown
  view. Use the record and physical lines, sheet and cell coordinates, or
  PDF page to find the original. `docx` and `pptx` use the bounded document
  converter. Plain text inputs are UTF-8. See `capabilities().knowledge.source_questions`.
* `media_window_ms` is a half-open interval on the original timeline. In
  its absence this entry uses the declared duration. Up to 300 seconds
  are processed in 30-second windows. A final fraction under a second
  stays in the preceding window, including the last video frame.
  Video uses uniform sampling up to
  24 frames per window. Speech can cross a boundary. The original source
  timestamps appear in hits. Window coverage and gaps remain explicit.
  Select a smaller interval when duration is unknown or the source is
  longer. Video, audio and scanned inputs require their local specialists.
* The outer request shares time, admission, cancellation and step limits.
  Input is capped at 1 GiB in total, 32 PDF pages per source, 192,000
  projected text characters, 512 text excerpts and 256 visual candidates.
  Existing per-format limits still apply. An oversized scope fails explicitly.
  Use the lower-level tools for segmented analysis of larger collections.
* `hybrid` combines lexical retrieval with a compatible passage and query
  encoder. `lexical` skips the embedding models. The default `shared`
  selection takes up to 64 candidates per ranking and prioritizes distinct
  sources in the delivered shortlist. The opt-in `per_source` selection
  reserves equal candidate quotas before fusion and includes the actual
  worksheet title in lexical search. It preserves compound identifiers
  such as EX-6101. This option is experimental and can reduce depth.
* Use `sources[i].required_terms` to constrain text before ranking. Up to
  eight distinct terms of 96 characters each must appear together in one
  chunk or its own section title. Matching ignores case and diacritics.
  These are literal strings. A code in one source cannot witness a required
  code elsewhere. Use `require_unique: true` only with terms, to require a
  single matching chunk before the result limit. Overlapping chunks can
  produce an ambiguity even within a single paragraph. Inspect
  `sources[i].text_requirement` for `matched`, `not_observed`, `ambiguous` or
  `outside_limit`. All but `matched` trigger abstention. Each required source
  needs at least one result slot. Visual leads stay separate. A match in a
  serialized field name or title is a literal match. Verify the actual field
  before using any value. These requirements constrain evidence selection and
  do not restrict access to a subset of a file. Use grants for authorization.
  The local equivalent of `{"required_terms":["Stone","2026-03"],"require_unique":true}`
  on the second file is `--require 2 Stone --require 2 2026-03 --unique 2`.
* `hits` are possible textual evidence. Visual similarities and detector
  labels stay separate in `visual_hits` and `detections`. A linked observation
  can fall outside the returned shortlist. `contact` measures literal
  overlap and missing identifiers or quoted terms across the hits. Even an
  exact term can appear in the wrong field, in a negation or on another
  date. `ok` indicates successful evidence retrieval. It gives no guarantee
  that a question was answered or that all required sources agree.
  In a [matched SQuAD 2.0 test](../benchmarks/complex-report.md#quando-o-parágrafo-contém-as-palavras-mas-falta-a-resposta),
  910 of 984 Portuguese questions without an answer still had lexical contact.
  `partial` or `insufficient_evidence` sets `abstained`. The CLI uses exit
  codes 0 for matches, 2 for abstention and 1 for a request error. Use
  `--json` for full source order, costs and candidates. For explicit
  comparison or verification use `knowledge_v1` with citations and requirements.
* Pass `literal_field` in an MCP request with `strategy: lexical` to look
  for one exact case-sensitive label on a complete native-text line of the
  form `label: value`. The tool checks all selected sources before
  limiting returned citations. `literal_field.status` distinguishes a
  verified value, conflicting values and insufficient coverage. Each
  match retains the source revision, quote and source-view character
  offsets. A match verifies what was written in the selected file view.

No grants, model vectors or sources are persisted by this question interface.
The CLI revokes grants it created. A client passing a previously issued
reference retains control over its lifetime.

## Document ranges and chunking

For page reading use a granted PDF or a bounded base64 PDF through
`analyze`. OCR uses the admitted Portuguese or English Tesseract data, or
both in multilingual mode. The `scan` profile uses native text first. Images
covering at least 8% of the page, absent native text or suspect characters
can trigger OCR. Page classifications are hints. Estimated source image DPI,
orientation and possible skew are returned with quality flags. Sparse pages
may have uncertain orientation. The reader can correct a high-scoring
quarter turn. Small skew is reported for review. A failed OCR command,
a blank page and an oversized result have distinct error codes.

For Docling, `layout.pages` lists dimensions and original page numbers.
`layout.blocks` contains reading-order IDs, parent IDs, element labels, depth,
optional heading level and text. Table cells carry half-open row and column
spans and header hints. Coordinates preserve the upstream box order
`[left, top, right, bottom]` and the origin in each box. References can be
absent when upstream supplies none. Preserve `range` alongside block IDs when
combining windows because IDs are local to a conversion. Check
`pages_without_text`, errors, formula placeholders and the existing Markdown
truncation flag. Validate table reconstructions with source pages before use.

Send one segment per page, section or table row as appropriate. Chunking
never joins two supplied segments. `offset` is the segment's Unicode
character offset within its referenced text. The consumer controls document
revisions and stable source identifiers. Choose a new segment ID when an
edited source should coexist with an older revision. The recursive strategy
prefers paragraph, line, sentence and word boundaries in that order, then
falls back to a character boundary. It reports empty segments and rejects a
request exceeding the output limit. The encoder can reject a chunk on token
overflow even if it fits the character limit. Split that chunk further.

For transcripts or frame OCR, pass `derivation`, the specialist identity
and revision, and the original source locator with the segment. Chunks
preserve these fields, quality flags and related evidence IDs. Character
offsets refer to the supplied text. Each chunk retains the original
segment interval so consumers can locate the source in the recording.

For queries call the existing `embed` tool with role `query`. Take
`representation_id`, `dimension` and the operation provenance's `revision`
from that response. Require equality with the indexing representation and
re-encode or build a parallel index after a representation change.
`embed_chunks_v1.expected_representation` verifies an existing index's
space before delivering new vectors.

## Bounded records and native tables

The [local CSV example](../examples/knowledge_csv.py) grants a single file
and revokes the grant in a `finally` block. The client never parses the CSV.
It sends the MCP the names of the columns, then encodes a JSON projection of
each returned record. Character offsets point into that projection. The
original record number and physical line numbers identify the source.

```sh
python examples/knowledge_csv.py examples/knowledge-sample.csv \
  'Como posso consultar os negativos fotográficos de vidro?' \
  --columns item description room --revision demo-v1
```

The example requires local text embedding weights. It returns locators by
default. Use `--show-text` only when the excerpts may be displayed. The
example refuses to search more than 64 records or 64 chunks in one in-memory
collection. Larger datasets can use a consumer-managed index.

* `analyze` with `capabilities=["rows"]` and
  `inputs.record_window={"columns":["id","body"],"first_record":1,"record_count":50}`
  selects exact header names in a granted UTF-8 CSV or TSV. Set `equals`
  for exact filters and `delimiter` for comma, semicolon or tab. Records
  count nonempty logical rows after the header, **before** filtering.
  Follow `next_record` until null without changing the grant or selectors.
  A result holds 1–32 columns, at most 100 records and 100,000 selected
  value characters. Input limits include 64 MiB and one million records.
  Duplicate selected headers and oversized single records fail explicitly.
* `analyze` with `capabilities=["read_sheet"]` and
  `inputs.sheet_window={"sheet":1,"first_row":1,"row_count":100}`
  returns sparse XLSX cells. Install the optional `sheets` extra for this
  operation alone. Follow `next_window` across sheets until null. A window
  covers at most 200 rows, 2,048 cells and 100,000 characters, ending at
  a complete row. Sheet visibility, cell coordinate and reader type are
  explicit. Formulas remain source text. There is no recalculation, link
  lookup, chart or image interpretation.
* For regular native PDF tables use `read_page` with
  `{"page":1,"page_order":"rows","table_grid":true}`. Check `grid_status`
  and `grid_reason`. Each inferred cell has a text slice, row and column
  span and bottom-left PDF box. Irregular layouts can return an abstention
  with native text intact. Validate general layout with the structured
  document path separately.

## Consumer-provided evidence

See [example MCP arguments](../examples/knowledge-consumer.json). Pass
caller-retrieved text and identifiers as a `Ranking` per search method.
A search list is in descending relevance order. A candidate ID identifies
one excerpt across all rankings in a request. Conflicting records are
rejected. Exact duplicate text with distinct identifiers remains linked to
its respective source. Dense lists declare the same representation on
the list and every hit. RRF combines ordinal positions. Raw scores and
original rank positions remain separate. Filters require exact matches on
source ID, document ID, page, modality or metadata string pairs.

Optional `rerank` reviews up to 16 fused candidates. Consumers can inspect
`retrieval_order` and final hits. Supply up to four explicit `claims` for NLI
over the returned shortlist. Evidence status is scoped to the claim:
`documentary_support`, `conflicting_evidence`, `contradictory_evidence` or
`insufficient_evidence`. The current experimental gate uses top NLI score
0.8 and margin 0.2. Exact quote offsets refer to supplied text. Interpret
source references as claims of provenance by the source provider, and
validate them against the original document where needed. Neither NLI nor
retrieval scores are calibrated for truth. Claims skipped due to budget,
token limits or unavailable models remain unresolved. Check `stages`,
`coverage`, `abstained` and `status`.

### Typed vectors, source coverage and claim scope

A small search can pass `collections` with a `query`, `vector_profile` and
ordered `items` of the form `{candidate, vector}`. Each profile lists the
allowed `{modality, processing}` pairs separately under `queries` and
`indexed`. Each candidate carries its source modality, exact representation
and `embedding_processing`. The query must carry the same representation and
an approved query route. Example routes include `e5_query_prefix` on text
and `e5_passage_prefix` on a structured record or OCR derivative. Pass the
actual encoding metadata. An explicitly configured PostgreSQL profile also
checks these routes on every dense search. A lexical-only hit has no vector
attribution. Existing providers that advertise no profile validate vector
identity and dimensions only.

Each collection has at most 64 items. The total is limited to 65,536
stored coordinates and four collections per request. Cosine is computed
after filtering inside each space. Collections can accompany caller
rankings, with at most eight lists combined, or the request can specify
providers instead. No collection is retained. Use `selection="distinct_parents"`
to give an initial slot to each distinct source, document, revision and
parent tuple. This selection runs after any reranking.

* `requirements` apply filters and a minimum number of distinct source IDs
  to the final shortlist. Missing required coverage forces `abstained`.
  Matching metadata establishes scope only. It cannot certify relevance.
* An optional `claims[].citations` list names a candidate, exact `quote`,
  zero-based `start` in the candidate and optional source `revision`.
  An unmatched reference blocks that entire claim. NLI sees the surrounding
  excerpt, including any negation. It never uses a bare frame, a detected
  object, inferred caption, translation or truncated excerpt as a premise.
* `entity_labels` requests GLiNER observations with exact character spans,
  specialist provenance and source-relative offsets when available. They
  remain separate from the source text. A completed search with no mentions
  returns empty entity lists for the reviewed excerpts and preserves the
  retrieval status. A failed entity stage returns a partial response.
* [Cited quantities](../examples/knowledge-quantities.json) compare up to
  eight groups of up to 16 versioned citations. Use the same caller-defined
  field and measurement period, with an explicit unit and decimal separator
  per group. Quote the complete amount and unit, for example `31,50 kg`.
  Use a whole line or a delimited field. A label may precede a colon or
  equals sign. Field separators can be vertical bars or semicolons. Grouped
  thousands, scientific notation, prose fragments and conversions are
  unsupported. Read `stages.quantities.comparisons` for `equal`, `different`
  or `unresolved`. At least two distinct source IDs and valid references
  throughout the group are required. Disagreement or missing support
  forces abstention. Equality only describes the cited values.

### One optional reference hop

[Example with illustrative vectors](../examples/knowledge-links.json).
After chunking, an external indexer can add up to five `source_links` per
versioned excerpt. Each contains the exact mention and offset within the
excerpt, a target source ID, target revision and optional document ID. A
mention cannot select a provider, file, endpoint or query. Use only a
trusted mapping of mentions to authorized source IDs.

An explicit `follow_references={"seeds":2,"targets":4,"per_target":2}`
uses one dense provider search or one consumer collection. The maxima are
two seeds, four targets and two hits per target. These settings reserve
eight of the original 16 candidate slots for linked evidence. The primary
search retains the remaining slots. A smaller provider pool must accommodate
the requested seeds plus reserved slots. The collection pool is 16. The
server retains the original filters and route, adds the target restrictions
and never expands recursively. Inspect `stages.reference_expansion.paths`
for each origin, matched quote and resulting IDs. A failed secondary
provider lookup gives a partial result. A missing target gives `no_match`.
Use explicit coverage requirements for mandatory sources.

This option improved bridge-question coverage on a second title-disjoint
set. It displaced useful hits on some comparisons. See the
[measured trade-off](../benchmarks/complex-report.md).

## Provider-based evidence

The Python `RetrievalProvider` protocol exposes `describe()` and `search()`.
The operator registers approved adapters in a `ProviderRegistry`. A provider
offers lexical, dense or hybrid search over one explicitly authorized
collection. The core validates the returned channels, counts, vector space
and filter scope before composition. The optional PostgreSQL implementation
is in `model_pool_mcp.providers.postgres`.

A single registered search uses `provider_id` and `search`. To combine two
to four searches, supply a `searches` list of entries with unique `id`,
`provider_id`, and `search` fields. Each entry supplies its own query,
filters and vector. Use the top-level `query` for optional textual reranking.
The server validates every route before querying any provider and runs the
searches sequentially under the request deadline. A provider timeout or
connection/query failure leaves successful results available with status
`partial`. Inspect `stages.retrieval.searches` and the namespaced rank IDs
for attribution. Each provider controls its own read snapshot.

Install the optional project extra `.[postgres]`. Set `MODEL_POOL_PG_CONFIG`
in the MCP server launch environment to an operator-owned JSON file. Keep the
connection settings private. Supply a local read-only role and use an
external PostgreSQL passfile for real credentials. Example synthetic config:

```json
{
  "id": "manuals-reference",
  "dsn": "host=127.0.0.1 port=55432 dbname=model_pool_fixture user=fixture_reader passfile=/operator/private/pgpass",
  "schema_name": "fixture_knowledge",
  "relation": "passages",
  "vector_schema": "public",
  "representation": {"representation_id": "synthetic:v1", "revision": "r1", "dimension": 3}
}
```

Project an authorized table or view to the explicit
[reference shape](../tests/fixtures/knowledge/postgres.sql). A lexical-only
provider omits `representation`. The adapter binds search values and uses a
read-only repeatable-read transaction for both hybrid rankings. The
dense baseline is exact cosine distance. The lexical baseline uses
PostgreSQL FTS with the `simple` dictionary. Model Pool leaves schema design
and indexing to the operator. For a production pilot use a role with
CONNECT, schema USAGE and SELECT only on the approved relation. Review
permissions on any views and underlying functions. Configuration and
connection details are absent from MCP discovery.
[PostgreSQL text search](https://www.postgresql.org/docs/current/textsearch-controls.html),
[pgvector distance operators](https://github.com/pgvector/pgvector#distances),
[Psycopg query parameters](https://www.psycopg.org/psycopg3/docs/basic/params.html).

Use [example provider arguments](../examples/knowledge-postgres.json) with
the disposable fixture. For real vectors use the query encoding workflow
above. The fixture's three-dimensional vectors are deterministic test data.
The [combined reference query](../examples/knowledge-provider-searches.json)
uses the `passages` and `temporal` fixture relations.

## Reproduce the pilot

The [benchmark](../benchmarks/document_knowledge.py) expects installed project
dependencies and weights, and does no provisioning. It uses synthetic
native, scan, hybrid, rotated and skewed PDFs, a table and labeled PT/EN
passages. The optional `--paperless-export` argument accepts a JSON mapping
of the fixture filenames to previously exported text for the same pages.
A separate human-labeled dataset remains necessary for qualification.

```sh
PYTHONPATH=src:tests:. python -m benchmarks.document_knowledge \
  --repeat 2 --k 3 --output artifacts/document-knowledge-pilot.json
```

To exercise PostgreSQL, start the pinned pgvector image in a disposable
project-owned environment. The following example reserves loopback port
55432. The fixture passwords are public test values.

```sh
podman run --detach --name model-pool-knowledge-fixture \
  --publish 127.0.0.1:55432:5432 \
  --env POSTGRES_DB=model_pool_fixture --env POSTGRES_PASSWORD=fixture-admin-only \
  docker.io/pgvector/pgvector@sha256:daa6fb8da6420762abb3c120329cc5718851dc0eedff0e7cfbdbf88f0d3dd5a2
podman exec model-pool-knowledge-fixture pg_isready -U postgres -d model_pool_fixture
podman exec -i model-pool-knowledge-fixture psql -U postgres -d model_pool_fixture \
  < tests/fixtures/knowledge/postgres.sql
MODEL_POOL_TEST_PG_DSN='host=127.0.0.1 port=55432 dbname=model_pool_fixture user=fixture_reader password=fixture-reader-only' \
  python -m unittest discover -s tests -p test_knowledge_postgres.py -v
podman stop model-pool-knowledge-fixture
```

Set `MODEL_POOL_TEST_LIVE_MODELS=1` to include the real reranker and NLI in the
PostgreSQL test and enable the independent document worker tests. CI runs
the read-only synthetic reference job without model weights.

For the optional real E5 PostgreSQL test, first apply
[`postgres-e5.sql`](../tests/fixtures/knowledge/postgres-e5.sql) to the same
disposable database. Set `MODEL_POOL_TEST_PG_E5_FIXTURE=1`,
`MODEL_POOL_TEST_LIVE_MODELS=1` and an admin DSN in
`MODEL_POOL_TEST_PG_ADMIN_DSN` for that database. The test indexes the
synthetic PDF into the marked fixture relation and searches it through the
read-only role. The runtime adapter always uses that reader role.

## Multimodal evidence

`observe_media_v1` accepts one bounded `analysis` request and an opaque
`source` reference and returns typed candidates plus the vectors that were
actually produced. It shares the existing file grant and base64 paths.
Use `transcribe` for timestamped audio or video speech, `detect_speech_activity`
for voice activity intervals, and `analyze_video`
for sampled frame evidence, and `ocr`, `detect_objects` or `embed_image`
for images. Supply a stable `source_id`, source `modality`, and a revision or
document identity when available. `timestamp_start` on the source can
identify the excerpt's original origin. An explicit `timestamp_end` bounds
the requested source interval. Candidate timestamps refer to the original
source clock, in seconds. Boxes use normalized top-left `xyxy`.

For a long source use an explicit `analysis.inputs.media_window_ms` of
`[start,end]` in milliseconds within the granted file. The end is exclusive.
The maximum duration is 300 seconds, bounded further for video by
`video_seconds`. Window operations measure time from the selected start.
`observe_media_v1` adds the start and the optional source origin exactly
once. Keep the same source identity and revision across adjacent requests.
Inspect `coverage`, truncation and the first skipped probe. An interval gap
requires a new request or explicit handling by the caller.

Use `temporal_alignment=true` to relate final hits that share an identified
source, document and revision. `stages.temporal_alignment` reports overlapping
intervals, coincident points, points in half-open intervals and exclusions.
A requested alignment with no link triggers abstention. Temporal proximity
by itself gives no semantic guarantee.

With `embed_acoustic` and a media window, `acoustic_segment_ms` can select
1–32 complete intervals of 50–5,000 ms in steps of 10 ms. The batch rejects
missing signal by default. With `acoustic_gap_policy="report"`, a fully decoded
interval without usable signal appears in `coverage.gaps` with no vector.
The caller can verify that the returned items and gaps cover the window.
Incomplete decoding still fails. Use `image_signature` for a 64-dimensional
versioned difference descriptor in copy search. Compare only within that
descriptor space. A close match alone cannot identify a subject or prove
that two files are identical.

Frame IDs include sampled timestamps. Related IDs link OCR and detections to
the frame and link frames to overlapping transcripts. A model detection
carries the model revision and a score. A frame's visual embedding carries
a separate processing description. Request `video_embeddings` to return
CLIP frame vectors and `video_sampling` to compare `uniform`, `scene` and
`adaptive`. The optional `video_deduplicate` suppresses repetitions of the
downsampled thumbnail and measures how many probes it skipped. It can miss
small visual differences and leaves decoding costs in place. The scene
algorithm uses RGB differences. Its `include_scene_evidence` projection
emits inferred intervals and the first encoded keyframe as a representative
vector when one was sampled. An interval can have no sampled frame.
Scene bounds follow decoded visual coverage. Timestamps and OCR remain
available on the original evidence.

Set `video_cut_mode: "sensitive"` for the experimental lower RGB change
threshold. Set `video_ocr_region` to normalized top-left bounds
`[left, top, right, bottom]` when the region of interest is known. The region
limits OCR on sampled frames and is attached to each excerpt. A crop can omit
otherwise readable text. The model still receives the full frame for visual
embeddings and object detections.

`detect_speech_activity` uses the Silero model bundled with Faster Whisper to
find candidate voice intervals in the first audio stream. It accepts up to
300 seconds from an audio or video source. `observe_media_v1` returns the
intervals as timestamped detections. Supply `transcribe` separately to obtain
text for claim review. The activity intervals carry no speaker labels.

`embed_visual_query` accepts text and returns a CLIP text vector. It shares
the exact CLIP representation of `embed_image` and video frame vectors.
Use `QueryVector.modality` and `processing` to describe the input and route.
Dense-only requests can omit textual `query` for a native image query.
Use `filters.modality` to select images, video, audio or other inputs.
Use `filters.time_window: {"start": 10, "end": 18}` to match points in
`[10, 18)` and intervals overlapping that window. Both values are seconds on
the source clock. Pair the window with `source_id` when it applies to one
recording. PostgreSQL applies the filter before ranking and limiting results.
The E5 path indexes OCR and transcripts as text while preserving the original
source modality. E5 and CLIP occupy independent spaces.

For audio-to-audio similarity, call `observe_media_v1` with
`analysis.capabilities: ["embed_acoustic"]` and one short audio excerpt
(about 47 ms to five seconds). The returned vector describes signal
texture. Use the same capability for the index and query, preserving the
returned representation and `embedding_processing`. The output is
acoustic evidence with a source-local interval. Its labels, if supplied by
a consumer, require separate evidence for claim verification.
[Acoustic comparison and PostgreSQL test](../benchmarks/acoustic-retrieval-report.md).

The optional `inputs.acoustic_representation="encoder_mean"` uses the
installed speech encoder on complete five-second segments only. An example
of the `observe_media_v1` request body for two segments follows.

```json
{
  "source": {"source_id":"exhibit", "modality":"audio", "revision":"take-2"},
  "analysis": {
    "file_ref":"GRANT_FOR_AUDIO",
    "capabilities":["embed_acoustic"],
    "inputs":{
      "media_window_ms":[5000,15000],
      "acoustic_representation":"encoder_mean",
      "acoustic_segment_ms":5000,
      "acoustic_gap_policy":"report"
    }
  }
}
```

The 512-dimensional projection includes model revision, CTranslate2 and
faster-whisper versions, processor and pooling in the identity. The
58-dimensional `texture` route remains the default. Neither route is
interchangeable with a visual or text vector. Pin the returned processing
and modality in the provider's `vector_profile`. Use
`fusion="independent_rankings"` to combine separately ranked results for
the same observations. [Design and qualification gates](adr/0008-acoustic-projections.md).

The default `knowledge_v1` fusion gate requires compatible dense rankings.
For explicitly independent lanes set `fusion: "independent_rankings"`.
The service fuses only ordinal ranks and preserves the exact representation
on each rank. If a candidate appears in multiple spaces, each rank carries the
relevant descriptor. Reranking leaves non-text candidates in their retrieval
positions. NLI uses source text, structured text records, OCR or transcripts.
The result lists omitted visual detections, human captions and model
inferences. A frame and an aligned transcript provide different evidence.
A mention in speech does not establish visibility in a frame.

PostgreSQL providers can configure an optional public `annotations` JSONB
projection with derivation, quality, model revision and related IDs. Set
`projected_annotations: true` to activate it. To compare FTS controls, set
`lexical_query_mode: "any_terms"` for a second provider over the same relation.
With the optional `compound_terms` mode, the adapter preserves numeric
compounds such as `EX-6105`, `AA/778` and `2026-03-19` as quoted terms
before the PostgreSQL `simple` dictionary parses them. Other words are
combined as in `any_terms`. The default remains `all_terms`. Search terms
are data parameters. Full-text matching does not guarantee exact equality
of identifier fields. Use an exact metadata filter when available and
confirm the returned source field before acting on a match.
The operator file can hold one object or a list of up to eight approved
providers. Each provider declares one exact vector representation.

[Multimodal example arguments](../examples/knowledge-multimodal.json) ·
[First public-data pilot](../benchmarks/multimodal-live-report.md) ·
[Independent PT/EN media and combined retrieval](../benchmarks/independent-multimodal-report.md)
