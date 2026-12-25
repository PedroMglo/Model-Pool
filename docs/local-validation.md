# Local acceptance checklist (#8, #9)

Target: Fedora on the ASUS ProArt PX13, RTX 4060 8 GB. Confirm actual RAM, available disk, CPU and driver on the machine before tests. CPU-only in the initial adapter; preserve VRAM for Qwen or existing inference. No real model benchmarks have been run in the cloud.

1. Install the optional extras; run software and MCP tests from README.
2. Install one model at a time; save `model-pool status` with immutable revisions.
3. Disconnect network, run example requests and verify there are no external calls.
4. Verify actual model outputs. NLI: entailment/neutral/contradiction PT/EN. Classification: multi-label and ambiguity. Embeddings: query/passages, vector dimension and same representation ID, relevant pair retrieval. Reranking: expected passage ordering PT/EN. Input >512 tokens must fail explicitly.
5. Collect cold/warm p50/p95 latency (current worker loads every operation), peak RSS across process tree and GPU peak (should not allocate), CPU usage, failure rate, versioned dataset and revision. Use /usr/bin/time -v for preliminary measurements; process-tree/cgroup telemetry for complete measurements.
6. Repeat with Qwen idle and under realistic load, observe contention. Test concurrent clients sharing same home and insufficient RAM/timeout. Do not deliberately OOM important workloads.
7. Compare Qwen-only vs Qwen + Model Pool on fixed held-out questions: evidence support, contradiction detection, extraction precision/recall, code findings, latency, memory. Use blind review where possible.
8. Only after results, approve profiles and resource estimates; investigate int8 ONNX variants, persistent workers, cgroup limits and fallbacks if useful. No silent promotion.

Report measured hardware, package versions, hashes, model revisions, inputs (synthetic or approved), parameters, raw results, limitations. Store private results locally; only commit sanitized summaries.

Preliminary built-in measurement (no private text is included in the report):

```bash
mkdir -p benchmark-results
.venv/bin/model-pool benchmark --repeat 5 < examples/verify.json > benchmark-results/nli.json
```

The report contains observed worker peak RSS (Linux ru_maxrss), wall-clock percentiles and provenance. It excludes parent/other process memory and VRAM, and does not evaluate answer quality. Use it as one input to the checklist, not final qualification.

## MCP Pool consolidation on Fedora

The full-profile plan found all 12 artifacts installed. An isolated store
reused those files for digest verification inside a network namespace with
no external route. The install reserved zero
download bytes and verified the retained artifacts. The dependency doctor
passed. The real Jina control returned 768 dimensions and versioned
provenance in 422 ms with a worker peak of 290,864 KiB. Python AST inspection
completed in 29 ms on a separate benign input.

The default E5 Small and opt-in MiniLM both accepted the same bilingual
`embed` request. The launcher enabled MiniLM and excluded E5 for the second
call. Both returned 384 dimensions. Their separate representation IDs
require separate indexes. The sample took 1,302 ms on E5 and 1,065 ms on
MiniLM. These are individual requests on this host.

The 12 tests in the disposable PostgreSQL 17.12 and pgvector reference suite
passed with real E5, reranking and NLI. The PDF-to-index test used the
operator writer and scoped SELECT-only reader. It exercised reference
provenance and query compatibility. The 19 multimodal tests also passed
offline with installed weights.

The external SSD and live HPC acceptance remain open. The
[existing CPU and RTX E5 comparison](https://github.com/PedroMglo/Model-Pool/issues/18#issuecomment-7876399906)
and [T4 capacity study](https://github.com/PedroMglo/Model-Pool/issues/18#issuecomment-7888722949)
cover different measured workloads. The T4 working set was 10.125 GiB, and
the end-to-end times include provider admission and verified release.
