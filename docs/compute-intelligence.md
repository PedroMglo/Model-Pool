# Compute resource intelligence

The [research and acceptance issue](https://github.com/PedroMglo/Model-Pool-MCP-/issues/18) governs this work. The [provider and observation contracts](compute-contracts/README.md) from [PR #19](https://github.com/PedroMglo/Model-Pool-MCP-/pull/19) remain v1.0.0. The package ships the original Colab Free declaration so the CLI and dashboard read the same catalogue. The declaration's bytes are unchanged.

## Architecture and compatibility

| Layer | Reused entry point | Compute extension |
| --- | --- | --- |
| Capability | Typed requests, planner, CLI and stdio MCP | Workload descriptors record only the selected capability and an input size and unit. |
| Implementation | Catalog, installed manifests, artifact dependency checks, builtin table | An internal implementation ID and revision, with the existing catalogue order as the local tie-break. |
| Placement | Existing CPU admission and existing store lock | A versioned decision records candidates, reasons and the selected implementation and target. |
| Execution | CPU-only subprocess and worker dispatch | The worker measures its pipeline wall time, process CPU time, waited-child CPU time and peak worker RSS. The parent records outcomes and observed worker exit. |
| Accounting | Existing benchmark and operation provenance | Private versioned SQLite receipts under the selected model store. Reports and dashboard use the same bounded queries and aggregates. |
| External research | PR #19 schemas and provider declaration | Account-scoped fixture projection, deterministic admission and an injected lifecycle simulator. |

| Implementation family | Local CPU | Accelerator qualification |
| --- | --- | --- |
| ONNX NLI, classification, reranking and embeddings | Existing ONNX CPU adapters and embedding representation IDs | CUDA and TPU require compatible adapters and result-equivalence measurements. |
| GLiNER, Docling, OCR and faster-whisper | Existing CPU adapters, artifact and dependency rules | Each workload needs its own correctness and end-to-end measurements. |
| AST, Tree-sitter, SQLGlot, SymPy exact, Z3 integer, OR-Tools CP-SAT and sklearn | Existing bounded CPU engines | The default remains local CPU, including the resource placement study itself. |

The implementation branch uses committed qualification revision `ba2383c` and incorporates the published PR #19 history. The primary checkout also contains independent unpublished changes, including richer worker supervision, per-phase timings, process-tree RSS, and fallback paths. Those are integration dependencies for a later combined release. At integration, emit the receipt from that supervisor and use its observed timings and peaks. Cover each retry and fallback with the same request and job IDs and distinct attempt IDs.

## Run locally

From the checkout or through the installed `model-pool` entry point, select the same existing model store as the worker.

```sh
model-pool --home /path/to/existing-model-store compute-report --capability solve_linear
model-pool --home /path/to/existing-model-store compute-dashboard --port 8890
```

Open `http://127.0.0.1:8890`. The process serves one local request at a time and exits with Ctrl-C. It has no provider dependencies, external assets or browser-side network calls. The five views share the same report model. Use UTC dates or timezone-aware timestamps, and filter by resource, account alias, hardware, capability, implementation, workload, result or an opaque receipt ID. A query reads up to 2,500 receipts over at most 90 days. The report suppresses totals when the window exceeds the row budget. Receipts are paginated.

The ledger directory and database are private to the local user. Execution writes are best effort and report storage errors to the operator independently of the capability result. Read-only reporting does not create the ledger. Stable IDs and receipt sequence numbers prevent duplicate counting and overwriting a terminal result. Synthetic reconciliation is an explicit update of release evidence. No automatic retention or data removal is configured in this phase. Unresolved local receipts after an abrupt host/process stop can be inspected without terminating unrelated processes.

## Measurements and capacity

- Worker pipeline wall time includes engine import, model setup and processing when they are part of the worker call. Per-phase values with no instrumentation remain unknown. The public elapsed and RSS fields retain their existing contract.
- CPU core-hours derive from measured user plus system CPU time for the worker and children it waited for. Worker RSS excludes other processes. Time-window queries include whole CPU measurements only when the assigned worker interval fits in the window. Counts use the operation start date; confirmed intervals are clipped to the window.
- Unique wall time is an interval union. Allocated accelerator time is a union per identified device within its resource scope. Unresolved leases and missing device identifiers contribute unknown device time. Complete measured active counters are kept separate and omitted when overlaps prevent deduplication. Different accelerator classes are reported separately.
- A verified local schedule can express an approved capacity ceiling and known blocking intervals. Remaining schedulable device-hours require known occupancy. The synthetic forecast requires at least eight complete, representative, non-overlapping one-device windows, at most 30 days since the newest observation, and a future horizon. The forecast shows its observation span, sample count and empirical p10/p90. It is never used as provider quota or as permission to dispatch.
- Account entitlement, provider quotas and operator budgets have distinct scopes. The initial operational Colab Free remaining quota and reset remain unknown. Only synthetic cases include remote timing/availability evidence.

## Placement and lifecycle policy

Single-operation routing is deterministic with hard gates for capability, exact semantics, representation, precision, hardware compatibility, memory headroom, account scope, observation freshness, cost, timeout and quota. A synthetic external decision needs one explicitly selected account, a reviewed fixture implementation, synthetic or public data classification, requested resource and workload allowlists, and comparable end-to-end evidence. The simulation requires known quota and a verified zero incremental EUR rate. External timing comparisons use conservative p95; a feasible local choice wins unless the synthetic alternative clears the configured gain. Any fallback must be explicitly permitted and preserve implementation semantics, precision and representation.

The bounded CP-SAT study runs on the local CPU with one solver worker. It compares with deterministic greedy on identical already-admitted options, models deadlines, dependencies, memory, capacity windows, serial resource and shared scope usage, and supports deferral. It retains solver status, objective and bound. Import and solving overhead matter for tiny batches, so the public single-job path uses deterministic filtering. Z3 remains the existing integer solver and simple admission uses direct comparisons. Regression and anomaly research use sklearn and timestamped held-out synthetic data. Those scores do not change eligibility.

The simulator records allocation intent and then verified ownership before processing. It attempts release on successful completion, failed result persistence, exceptions, interruption, cancellation and timeout. It confirms release independently of the release acknowledgement and retries cleanup at most twice. A refusal ends that attempt. Lost allocation acknowledgements and unresolved cleanup visibly block further activity in the same scope. A restart can reconcile only a recorded owned assignment. Simulator deadlines depend on cooperative test doubles, and there is no live transport. Local cleanup targets only the subprocess group created for the operation and confirms observed worker exit.

## Colab readiness

The browser-connected Google Colab MCP is the simplest candidate for a future owner-operated notebook experiment. Its host must run locally and handle tool-list change notifications. A host that can run both MCP servers can keep the notebook interaction separate from Model Pool's typed request interface. This phase implements the contract and lifecycle simulation without a bridge. [Official browser-connected Colab MCP](https://github.com/googlecolab/colab-mcp)

Google also documents subscription and runtime-spec discovery, runtime allocation and deletion, and execution/session tools. Free-tier limits are unpublished and dynamic. Official tool availability does not establish entitlement or terms compatibility for headless use. Closing a session or tab does not demonstrate runtime deletion. The API documentation distinguishes runtime deletion from session closing and limits when the deletion tool should be used. The FAQ identifies **Runtime → Disconnect and delete runtime** as the manual path. An owner-approved test would first have to identify the job-owned runtime and verify the resulting release. [Colab MCP reference](https://developers.google.com/colab/api/reference/mcp) · [Colab REST API](https://developers.google.com/colab/api/reference/rest) · [Colab FAQ](https://research.google.com/colaboratory/faq.html)

Colab Free's interactive TPU smoke evidence remains in the declaration and issue. There is no qualified accelerator adapter, account or execution transport here. Kaggle and Modal require access, entitlement and policy verification. Real allocation, credentials, transfer of data, concurrent notebooks and release verification remain subject to separate owner approval.

## Reproduce the evidence

```sh
python -m unittest discover -s tests -v
python scripts/compute_study.py --repeat 5 > compute-study.json
```

The study uses a temporary private model store, seven existing CPU engine fixtures, a local HTTP loopback server and deterministic statistical and solver inputs. It emits raw sanitized samples, fixture correctness, latency percentiles and worker RSS. The development suite also validates the PR #19 JSON Schemas if the `jsonschema` development package is installed. No extra production dependency is required.

One five-sample local run below measured cold worker calls. These samples cover functional fixtures and basic overhead, not production tail estimates or specialized-weight benchmarks.

| Capability | Correctness fixture | p50 ms | p95 ms | Peak worker MiB |
| --- | --- | ---: | ---: | ---: |
| inspect_python | pass | 200 | 204 | 40.08 |
| inspect_code | pass | 299 | 343 | 40.08 |
| solve_linear | pass | 609 | 646 | 63.13 |
| check_constraints | pass | 256 | 292 | 63.27 |
| optimize_selection | pass | 662 | 790 | 104.53 |
| forecast | pass | 1,477 | 1,496 | 129.16 |
| detect_anomalies | pass | 1,679 | 1,732 | 135.34 |

Twelve local dashboard GETs had p50 5.7 ms and p95 10.9 ms. Parent CPU time was 73 ms across the requests and observed parent RSS grew about 4.4 MiB. The AST fixture p50 was 216 ms with the dashboard off and 208 ms with it idle, five runs each. This short run cannot establish a regression threshold. The CP-SAT toy case improved the weighted objective from 10 to the proven optimum of 150, at about 469 ms including cold import. LinearRegression achieved MAE 0.073 on six synthetic holdouts against 9.0 for the historical median. IsolationForest gave the injected held-out anomaly the lowest score. These examples justify further experiments, with deterministic single-operation routing retained.

With existing offline weights on the internal drive, the real-weight stabilization test passed for native and scanned PDF, transcription and entity extraction. A separate local smoke run succeeded for claim verification, text and intent classification, text and code embeddings, reranking and OCR. The embedding results retained their representation identifiers. These fixtures exercise all current model-backed capability paths. Production-size and multilingual quality qualification remain separate.

Actual accelerator performance, combined qualification-branch compatibility, production-size workloads and remote release verification remain open under issue #18.
