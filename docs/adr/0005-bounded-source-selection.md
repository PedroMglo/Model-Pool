# Bounded selection of structured records and timed media

This decision is experimental. It extends [the v1 contracts](0001-document-knowledge-contracts.md)
and [multimodal evidence](0003-multimodal-evidence.md).

## Context

A Markdown conversion can reach its character budget before the end of a
workbook. A multiline CSV record may span several physical lines. Trimming
a long video at the beginning of each request can return the first frames
repeatedly. These errors affect downstream embeddings even when the encoder
performs its job correctly.

## Decision

* Keep the existing file grant and the operator's execution policy. The MCP
  examines one explicitly selected input per bounded request. Consumers own
  iteration, immutable input revisions, retention, retries and indexing.
* Use named CSV fields. Preserve both the record index and its original
  physical lines. A continuation always points to the first whole matching
  record that did not fit. The filter and selection must remain unchanged.
  An ambiguous heading, malformed covered row or unsplittable first result
  fails the operation. Consumers must finish pagination before claiming
  complete coverage. A cursor can require rescanning the file.
* Project sparse XLSX cells with a sheet index and rectangular row bounds.
  Preserve types, locations and formulas as inert expressions. Never
  evaluate formulas or follow external relationships. Stop at a whole row
  and return an explicit next window. Do not equate converted values with
  displayed formatting. Charts, drawings and recalculation remain outside
  this contract.
* Preserve native page text and positions. The optional grid needs regular
  repeated column starts. It can abstain while keeping the original rows.
  Every cell maps to the returned text and a source box. Retain the
  structured Docling path for general document layout.
* Measure media time from the source clock and keep request windows half
  open. Seek and decode with a bounded preroll. Check actual presentation
  timestamps, coverage and skipped probes. Explicit acoustic batches may
  report intervals with unusable signal. Each such interval must have a
  position and a reason. Return no vector for it. Truncated decoding still
  fails.
* Distinguish original evidence, computed representations and links between
  observations. An exact shared timestamp can establish temporal proximity.
  It cannot identify a speaker, authenticate a source or establish that a
  transcript describes the visible object.

## Acceptance

Test selectors and cursor progress, character and cell budgets, duplicate
headers, sparse rows, untrusted workbook contents and grant lifecycle.
Compare individual and batched embeddings in the same representation. Check
all available audio intervals against the requested duration, including
silence, and test that a different source revision cannot inherit a time
link. Any unresolved window remains visible. This decision adds no persistent
cache, ingestion pipeline or network client to the service.
