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
