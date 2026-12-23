# Document and knowledge contracts

Status: accepted for experimental implementation.

Add versioned interfaces alongside the established MCP tools. Keep PDFium,
Tesseract, Docling and GLiNER in the supervised offline worker. PDFium is the
native-first page reader. Docling represents layouts in a separate opt-in
projection with bounded ranges and original page numbers. Consumers decide how
to persist and connect these outputs.

A source reference carries opaque IDs and optional position and provenance.
Source handles are returned as data. The service never resolves them as paths,
URLs or credentials. Chunk boundaries are half-open Unicode character offsets
in supplied text. Keep layout regions explicit so a chunk never merges two
source regions without their provenance. Reuse the existing embedding worker
and its representation IDs. Query role and passage role share a space only
under the same representation ID, revision and dimension.

The knowledge contract accepts consumer-ranked candidates and optional named
providers. Registration belongs to the operator. Adapters return bounded
rankings and candidates to a common validation and fusion path. The reference
PostgreSQL adapter reads one explicitly configured relation and uses
parameterized queries in a read-only transaction. Credentials and relation
configuration stay outside MCP. Any optional reranking or NLI returns its own
provenance and failure status. Evidence judgments are scoped to supplied
excerpts and approved references. The service returns results without requiring
a generative model.

Baseline selection is explicit. Measure lexical, dense, RRF, rerank and NLI in
that order with paired fixtures. Avoid new dependencies in the core, new
models, worker residency, and promotion without an independent measured gain.
