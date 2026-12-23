# Synthetic document and knowledge pilot v1

The Fedora workstation ran with the existing local artifacts, Python 3.12.13,
CPU only, two threads per worker and a 6,144 MiB admission budget per request.
The measured peak is the worker tree RSS. The retrieval pilot uses the same
12 synthetic passages and eight queries, repeated twice. Reported ranking
statistics include the six answerable queries per repetition at K=3. NLI
also covers the two unanswerable cases. Latency is nearest-rank p50/p95
over all 16 observations per stage. The hybrid timing combines the measured
lexical and dense components with composition in the same trial.

[Recorded samples, revisions and configuration](results/document-knowledge-pilot-v1.json)
· [Reproduction and PostgreSQL fixture](../docs/knowledge.md#reproduce-the-pilot).

## Document results

| Capability | Evidence | p50 / p95 | Peak worker tree RSS |
| --- | --- | ---: | ---: |
| PDFium/Tesseract page reading | 10/10 readable requests had 0 CER and WER after whitespace normalization. Both blank requests returned `empty_document`. | 472 / 1,144 ms | 157 MiB |
| Heron/TableFormer structure | All four requests preserved the original page references. The scanned page had 0 CER/WER. The native table returned a 3×3 structure with 3 of 9 exact position/text matches. | 5,379 / 6,096 ms | 1,035 MiB |
| GLiNER entity spans | Four requests, six unique labeled spans per PT/EN pair. Exact span and label precision and recall were 1.00 on these fixtures. | 8,073 / 8,267 ms | 2,875 MiB |

The native page used PDFium alone. The scanned and hybrid pages used Tesseract,
the rotated sample was corrected by 90°, and the induced 3° skew was flagged.
Short samples lacked a strong orientation estimate. The structured table
result needs independent checks against the source. Entity smoke and these
clean document fixtures do not establish production accuracy. Paperless
comparison remains pending an export aligned with extracted pages and labels.

## Retrieval and evidence

| Stage | Recall@3 | Precision@3 | MRR@3 | nDCG@3 | p50 / p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| Local BM25 | 0.500 | 0.500 | 1.000 | 0.855 | 0.15 / 0.27 ms |
| Dense E5 Small | 0.708 | 0.667 | 1.000 | 0.940 | 955 / 1,059 ms |
| Hybrid RRF | 0.583 | 0.556 | 1.000 | 0.896 | 955 / 1,059 ms |
| Hybrid + cross-encoder | 0.875 | 0.833 | 1.000 | 0.935 | 1,985 / 2,281 ms |
| Hybrid + cross-encoder + NLI | 0.875 | 0.833 | 1.000 | 0.935 | 2,956 / 3,256 ms |
| Existing BM25 early-stop control | 0.500 | 0.500 | 1.000 | 0.855 | 928 / 1,059 ms |

Dense E5 led nDCG on this set. Adding the cross-encoder to hybrid improved
coverage and precision, with about 1,030 ms incremental p50. NLI added about
971 ms and kept the ranking. The early-stop rule skipped six modeled dense
calls but had lower recall than always running hybrid. It remains a research
control. Peak worker tree RSS across dense, reranking and NLI was approximately
1,159 MiB. The lexical baseline is in-process and has no separate worker RSS.

Across 18 claim evaluations, NLI found 18 of 28 labeled support references
and made 20 support judgments. It found 2 of 8 labeled contradiction references
and made six contradiction judgments. It surfaced a conflict at the claim
level in four of four labeled conflict evaluations and accepted zero of the
four unanswerable claims. Claim-level conflict detection can still cite the
wrong excerpt. Review the underlying references as well as the verdict.
External generated-answer factuality was outside this CPU pilot.

Encoding the same 12 passages produced identical vectors. One worker load
took 1,070 ms and three loads of four passages took 2,901 ms in one comparison.
This motivates using the existing batching interface and should be repeated
on representative workloads before changing resource defaults.

## PostgreSQL and resources

The PostgreSQL 17.12 and pgvector 1.0.0 fixture exercises database FTS, dense cosine,
hybrid fusion, metadata filters, original page/offset references and the
read-only role. The synthetic lexical/dense reference uses deterministic
three-dimensional test vectors. A second fixture exercises actual E5
vectors from an extracted PDF and the existing reranker and NLI.
The local RTX 4060 inventory reported 8,188 MiB and 2 MiB allocated in one
post-run snapshot. GPU inference, attributable peak VRAM, concurrent-load
interference, independently labeled documents, larger corpora, additional
languages and owner-authorized real PostgreSQL data remain qualification
work. The snapshots support an experimental status only.

## Verification

The project suite ran 702 tests with five skips, including live PostgreSQL
and the E5 PDF-to-evidence fixture. The benchmark suite passed all 1,000
tests. The three document integration tests also passed inside an isolated
Linux network namespace with only an inactive loopback interface.
