# Document and knowledge intelligence

## Audit and baseline

Reviewed the published 0.5.1 development head `803ec8f`, the local work in
progress, catalog, contracts, worker, benchmark ledger and open and closed issues.
The separate development worktree starts at the published head. The existing
local changes and the independent HPC branch were preserved.

| Area | Existing implementation and evidence | Gap for this phase |
| --- | --- | --- |
| OCR and reading | PDFium page count/read, Tesseract por/eng, native-first and opt-in image OCR. The worker-local TSV configuration addressed the failure described in #14. D01 records partial extraction. | Automatic PDF image detection, scan quality and coverage, rotated and blank pages, matched CER/WER. |
| Layout | Heron and TableFormer FAST, Markdown and separate grid OCR cell evidence. Incomplete conversions fail, and formula placeholders indicate gaps. | Stable structured layout with original page references, bounded page ranges, independent table and hierarchy scoring. |
| Entities | GLiNER offline backbone, batched independent spans and token/word bounds. #14/#15 record a successful PT smoke after resolving dependency issues. | Matched PT/EN span scoring, failure attribution, independent sources. |
| Encoding | E5 Small default, research MiniLM, query/passage roles, representation IDs, ONNX worker batching and explicit token overflow. | Reusable source-neutral chunking, an index/query compatibility gate and matched batching cost. |
| Ranking | BM25, reciprocal fusion, cross-encoder, optional cooperative and dual-encoder strategies already exist for supplied text. | Versioned candidates with opaque source identities and an operator-registered provider protocol. Reuse ranking kernels. |
| Evidence | Claim-pair NLI, context selection and contrastive checks. Existing benchmarks document abstention failures and domain-dependent gains. | Stable claim-level output with provenance, coverage, conflicts and explicit unresolved cases across retrieval modes. |
| Runtime | Stdio, CLI, supervised local worker, admission and offline artifacts. Existing campaigns cover selected hardware and domains. | End-to-end matched measurements for this phase. Keep model defaults and resource policy. |

Baseline software suite ran 685 tests with five skips. Real-weight smoke and
historical corpus results apply to the pinned model and task exercised. They
are distinct from promotion criteria. See [current campaign](../benchmarks/status.md)
and [capability readiness](../benchmarks/readiness.md).

## Phase gates

| Phase | Acceptance | Tracking |
| --- | --- | --- |
| 1. Audit | Record existing capabilities, overlap, dependency order and evidence gates. | This document, #21 |
| 2. OCR, Docling, GLiNER | Reproduce old failures or verify the pinned fixes against real local dependencies. Record empty/partial extraction and exact entity spans. | #6, #14, #15 |
| 3. Document Intelligence | Native, scanned, hybrid and blank fixtures. Validate ordered page coverage, structure, cells, coordinate convention and limits. Compare independent PT/EN documents, including dense tables and multiple columns. | #6, #14 |
| 4. Chunking and encoding | Reconstruct source slices, persist metadata and verify batch order, exact representation and revision. Measure batching and E5 quality before comparing alternatives. | #4, #9, #21 |
| 5. Retrieval contracts | Test both intake modes, strict limits, source references, filters, empty results and provider failure. Preserve the v1 MCP envelope. | #21 |
| 6. PostgreSQL reference | Run on synthetic pgvector with a least-privilege role and verify dense, FTS, hybrid, provenance, isolation and mismatched representations. Obtain owner authorization for the later real-data trial. | #21 |
| 7. Hybrid and reranking | Compare the same queries and cutoffs for lexical, dense, hybrid and reranked results. Preserve rank and model provenance. | #7, #21 |
| 8. Evidence Intelligence | Score supported, contradictory, neutral and missing evidence separately. Treat missing validation as unresolved. | #7, #21 |
| 9. Advanced research | Compare layout/table chunks, parent-child, semantic dedupe, query decomposition, multi-query and iterative recovery individually. Evaluate deterministic/adaptive controls before adding GraphRAG, corrective RAG or SQL composition. Advance a technique when it improves a stated metric at an acceptable incremental cost. | #8, #11, #21 |
| 10. Qualification | Independent PT/EN datasets, resource and concurrent-load measurements, reproducible CLI/MCP examples and an owner-approved real PostgreSQL pilot. | #7, #8, #14, #15, #21 |

## Scope for stable release review

- The [contract tests](../tests/test_knowledge_postgres.py) exercise
  source offsets, scoped provider discovery, exact vector identity, and
  lexical, dense and hybrid search through the read-only pgvector adapter.
- The [public retrieval comparison](../benchmarks/results/public-qualification-v1.json)
  documents the E5 CPU and reranking baseline. The
  [GNOME Help comparison](../benchmarks/results/embedding-candidates-gnome-help-v1.json)
  adds PT-PT and English source retrieval with the same API. Keep hybrid
  search and reranking explicit. Their benefit varies by corpus and task.
- Read-only code inspection, native PDF page reading and scoped literal
  retrieval have separate [bilingual evidence](../benchmarks/readiness.md).
  Preserve exact revisions and offsets when composing results.
- Broader contradiction verification, OCR and table transfer, entity
  extraction, alternate encoders, and external GPU execution still have
  open qualification gates. Keep their experimental settings opt-in where
  applicable. Acceptance at the reference database does not confer access
  to a consumer database.

Paperless data and outputs are optional evaluation inputs supplied by the
owner. Searchable PDF and PDF/A are research items pending consumer demand.
Run synthetic and independent trials separately. Keep the existing roadmap
and the ongoing 0.6 qualification campaign as dependencies for promotion.

## Initial evidence

The [synthetic pilot](../benchmarks/document-knowledge-pilot.md) records real
CPU measurements, table reconstruction errors and limitations in NLI citation
accuracy. The [research gates](adr/0002-retrieval-experiments.md) describe
the next controlled comparisons. Public data now exercises both a
[single-provider pilot](../benchmarks/multimodal-live-report.md) and
[combined searches on independent PT/EN media](../benchmarks/independent-multimodal-report.md)
on the local instance. An operator-side comparison matched original
digests with the supplied production export. Counts and text agreement
remain in a separate private receipt. A production transcription is not
ground truth. The
[public PDF qualification](../benchmarks/public-qualification-report.md)
compares the isolated OCR engine shipped in the local Paperless image,
four independent PDF sources, and three chunking methods against the same
source-page questions. Every new capability remains experimental.

The [next public campaign](../benchmarks/generic-multimodal-report.md)
adds native grids, workbook and CSV ranges, Pirá segmentation, citation
scope, concurrency and real read-only pgvector parity. The
[complex-source campaign](../benchmarks/complex-report.md) exercises
HotpotQA, TAT-QA, mixed public and constructed inputs, literal source
requirements and deterministic comparisons. Wider table reconstruction,
entity recall, calibrated abstention and independent Portuguese speech
remain open. See [the multimodal roadmap](multimodal-roadmap.md) for the
common constraints and evidence gates.
