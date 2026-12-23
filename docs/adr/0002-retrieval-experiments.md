# Incremental retrieval experiments

Status: baselines implemented, promotion criteria open.

Reciprocal Rank Fusion is the first hybrid baseline because it combines
ordinal lists with different score scales. Evaluate quality alongside its
incremental query-encoding and candidate costs. Include the existing BM25
lexical early-stop rule as a measured adaptive control. A stage may proceed
when paired independent queries show a measurable quality gain for the
target task without violating its resource or abstention target.
[RRF paper](https://cormack.uwaterloo.ca/cormack/cormacksigir09-rrf.pdf).

| Strategy | Compare with | Positive result required |
| --- | --- | --- |
| Fixed/recursive vs layout, hierarchical and table chunks | Same encoder and source corpus, fixed character budget | Improve reference completeness and Recall@K, including table row and header reconstruction. Report duplicated tokens and index size. |
| Parent-child and semantic deduplication | Flat RRF and exact duplicate annotations | Improve evidence coverage at the same delivered-text budget. Keep conflicting versions and all source identities visible. |
| Deterministic decomposition and multi-query | Single query with same candidate budget | Improve complete coverage on multi-part questions without increasing unsupported high-ranked evidence on ambiguous or unanswerable cases. |
| Iterative, adaptive or corrective retrieval | Fixed hybrid and lexical early-stop | Improve coverage or abstention after charging every additional query and inference. Confine correction to approved sources. |
| Knowledge graph and GraphRAG | A deterministic relationship or adjacency baseline | Establish new evidence coverage on actual relationship or corpus-wide tasks. Keep generated summaries optional and external. |
| Structured SQL plus semantic retrieval | The reference adapter's static FTS/vector queries | Demonstrate a gain on a bounded relational question set using predefined, read-only named queries. |

Self-RAG and CRAG provide research comparisons for adaptive and corrective
generation. Their original designs include generation and, for CRAG, web
expansion. Here an experiment can use explicit abstention, deterministic
query decomposition and approved collections. The published GraphRAG
experiment concerns global corpus-level sensemaking, which warrants a
different benchmark from single-document lookup.
[Self-RAG](https://proceedings.iclr.cc/paper_files/paper/2024/file/25f7be9694d7b32d5cc670927b8091e1-Paper-Conference.pdf),
[CRAG](https://arxiv.org/abs/2401.15884),
[GraphRAG](https://www.microsoft.com/en-us/research/publication/from-local-to-global-a-graph-rag-approach-to-query-focused-summarization/).

Freeze corpus splits, queries, metadata, source permissions, label rubric and
K before comparison. Report paired per-query deltas and uncertainty by
language and task. Include abstentions, timeouts and token limits. Treat model
scores as outputs for analysis. Use owner-supplied error costs, never a
threshold optimized only on the synthetic fixtures. A Paperless comparison
requires aligned ground truth and a comparable export. External generative
correctness requires separately supplied final answers and reference judgments.
