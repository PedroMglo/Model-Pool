# Compute resource intelligence

The [research and acceptance issue](https://github.com/PedroMglo/Model-Pool-MCP-/issues/18) governs this work. The [provider and observation contracts](compute-contracts/README.md) from [PR #19](https://github.com/PedroMglo/Model-Pool-MCP-/pull/19) now accept v1.0.0 and v1.1.0. The package ships the original Colab Free declaration and the new Kaggle Free declaration. The CLI and dashboard read the same catalogue.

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
- Account entitlement, provider quotas and operator budgets have distinct scopes. The operational Colab Free remaining quota and reset remain unknown. The interactive pilot contributes measurements to the ledger. Only synthetic cases supply external placement evidence.

## Placement and lifecycle policy

Single-operation routing is deterministic with hard gates for capability, exact semantics, representation, precision, hardware compatibility, memory headroom, account scope, observation freshness, cost, timeout and quota. A synthetic external decision needs one explicitly selected account, a reviewed fixture implementation, synthetic or public data classification, requested resource and workload allowlists, and comparable end-to-end evidence. The simulation requires known quota and a verified zero incremental EUR rate. External timing comparisons use conservative p95; a feasible local choice wins unless the synthetic alternative clears the configured gain. Any fallback must be explicitly permitted and preserve implementation semantics, precision and representation.

The bounded CP-SAT study runs on the local CPU with one solver worker. It compares with deterministic greedy on identical already-admitted options, models deadlines, dependencies, memory, capacity windows, serial resource and shared scope usage, and supports deferral. It retains solver status, objective and bound. Import and solving overhead matter for tiny batches, so the public single-job path uses deterministic filtering. Z3 remains the existing integer solver and simple admission uses direct comparisons. Regression and anomaly research use sklearn and timestamped held-out synthetic data. Those scores do not change eligibility.

The simulator records allocation intent and then verified ownership before processing. It attempts release on successful completion, failed result persistence, exceptions, interruption, cancellation and timeout. It confirms release independently of the release acknowledgement and retries cleanup at most twice. A refusal ends that attempt. Lost allocation acknowledgements and unresolved cleanup visibly block further activity in the same scope. A restart can reconcile an exact recorded assignment or queue ticket. Simulator deadlines depend on cooperative test doubles, and there is no live transport. Local cleanup targets only the subprocess group created for the operation and confirms observed worker exit.

### Synthetic lease reuse

The simulator releases after one task by default. A versioned, account-scoped
lease policy can group already-ready synthetic tasks for the same target and
implementation revision. At each task boundary, the simulator considers the
earliest deadlines first and checks the successor's admission, expected timing
benefit, evidence lifetime, quota, cost and available time for execution and
cleanup. Each task retains its request, operation, job, attempt and outcome.
If a successor fails or is cancelled, the simulator releases the assignment
and leaves the remaining jobs untouched. Restart reconciliation targets only
the recorded assignment and marks an unfinished successor as interrupted.

The lease receipt owns the allocation interval and release evidence. Reused
tasks count as logical attempts in the report, and allocation time is recorded
once. Request, job and attempt filters can find the containing lease. The
dashboard shows the lease decisions and task records. The existing latency
percentiles continue to use single-attempt timings. The linked reuse records
include their own readiness and completion timestamps.

```sh
PYTHONPATH=src python -m scripts.lease_replay
```

The fixed replay compares release after each task, ready-task batching and
bounded idle reuse with a deliberately perfect synthetic forecast. It reports
request-to-result time, allocated time, useful work, idle time and estimated
cost for identical inputs and arrivals. The sample contains four tasks and
reports medians. Adaptive idle retention is evaluated in the replay for Modal
Starter and is eligible for simulation on local workers. Colab Free and Kaggle
remain restricted to ready work. The Provider pilots and public MCP continue
to use their existing entry points. Live retention and provider costs require
independent qualification.

## Restart recovery and Modal credits

```sh
model-pool compute-reconcile --attempt ATTEMPT_ID
model-pool compute-reconcile --attempt ATTEMPT_ID --account ACCOUNT_ALIAS
model-pool compute-reconcile --attempt ATTEMPT_ID --account ACCOUNT_ALIAS --release
model-pool compute-confirm-billing --attempt ATTEMPT_ID --usage-usd-cents 5 --observed-at UTC_TIMESTAMP
```

The first command reads the private ledger locally. An account alias requests an
authenticated check and may update the ledger with observed ownership or release
evidence. Only `--release` permits a provider teardown call. For Colab, supply the
approved `--colab-quota-project` and an existing access token. For Modal, use the
same approved SDK workspace. Exact runtime and Sandbox handles are kept in a
private table in the receipts database. Reports expose opaque attempt IDs.
Historical receipts created before this change can be inspected locally.

A lost creation response remains unresolved when lookup returns no resource.
The corresponding provider account stays blocked until a late exact assignment
is found and released or its termination is verified. For Colab, the authenticated
lookup is scoped to the requesting user. An empty lookup after restart confirms
release only with the credential scope recorded on the attempt. When the original
token has expired, a fresh credential can still look up and release a present,
exactly matching runtime. An unidentified or absent runtime remains pending
when the original credential scope cannot be verified. [Colab runtime lookup](https://developers.google.com/colab/api/reference/rest/v1beta/runtimes/get)

Modal requires a fresh Starter billing observation, a configured USD 30.00 or
lower usage cap and a USD 0.00 net spend cap. The usable ceiling is USD 27.00.
Admission deducts observed usage and pending reservations before starting an App,
then rechecks before sending Sandbox creation. The T4 reservation rounds up the
estimated GPU, CPU and memory cost across the entire creation, lifetime and
cleanup budgets. A reservation remains pending after confirmed release until the
operator records billing evidence that covers the exact attempt. Usage remains
reserved against aggregate observations that predate billing confirmation.
Use the billing command only with verified, attributable provider usage. An
unavailable itemized value stays unknown. [Modal pricing](https://modal.com/pricing)

The capacity view uses the same ledger as `compute-report` for credit
reservations, confirmed usage and expired account observations. Confirmed
usage follows the receipt's reporting window. Pending reservations and provider
reconciliation include older attempts. Colab Free remaining quota stays
unknown. Device and CPU hours, provider quotas and monetary values retain
their own units. Allocation and phase times are observations. Queue time can
fall within allocation latency, and observed release time can include delay
before a restart check.

## Fixed benchmark and shadow mode

```sh
python -m scripts.t4_benchmark --repeat 5
python scripts/compute_study.py --repeat 5 --shadow
MODEL_POOL_SHADOW_ROUTING=1 model-pool run < examples/extended/math.json
```

The T4 study uses the checked-in notebook as its fixture source. Small, medium
and large cases use 2,048/512, 8,192/2,048 and 32,768/8,192 training/held-out
examples with seed 18 and FP32. Data and prediction digests check that each
measured GPU result matches the CPU reference. Incomplete runs and refusals
remain visible. Medians support screening. Comparative p95 requires at
least twenty comparable samples per configuration. An external alternative
with a local comparator must clear the 20% p95 gain threshold for activation
review. The older supervised T4 pilots used the small workload before the
digest instrumentation and remain historical screening evidence.

The study reads existing benchmark receipts. Supervised live collection is
opt-in via `--live google-colab --account ACCOUNT_ALIAS
--colab-billing-disabled-project PROJECT` or `--live modal --account ACCOUNT_ALIAS
--modal-workspace WORKSPACE`. Colab uses the approved billing-disabled project
and a Free T4 specification. Modal verifies the authenticated workspace and
uses the reserved-credit gate. The live sweep stops with a nonzero exit status
after a failed CPU reference, a failed admission check, an incomplete result,
a parity mismatch or unconfirmed release. The report retains the attempted
sizes and the local reference for the rest. The study uses synthetic inputs
and ephemeral resources.

Shadow mode is enabled only with `MODEL_POOL_SHADOW_ROUTING=1`. Every operation
still follows its actual local decision. The Routing view displays the shadow
decision alongside it, including refusals. By default the shadow projection
lists the declared GPU resources with missing evidence. For supervised replay,
place a mode-0600 `shadow-v1.json` in the selected store's `.compute` directory.
Provide a JSON array of `ShadowSnapshot` records defined in
`model_pool_mcp.compute.shadow`. Each snapshot binds a workload and language to
its local implementation and candidate alternatives. Each alternative can carry
dated fixture parity evidence and an account-scoped availability observation.
`MODEL_POOL_SHADOW_ACCOUNT` selects the one account evaluated by the existing
external admission policy. The worker keeps caller content private.

Embedding parity checks the artifact revision, 384 dimensions, masked-mean L2
normalization, representation and vectors. Classification compares ranked
labels and scores in English and Portuguese. Exact linear solves compare
unique, inconsistent, underdetermined and fractional solutions. Shadow
observations never authorize a live external operation. Each capability,
implementation and provider combination requires owner review of parity,
comparable latency, covered cost and verified teardown.

## Colab readiness

There are two official interfaces. The local browser bridge opens a scratch Colab notebook on operator request. It advertises notebook tools through a tool-list-change notification. On Fedora, the bridge subprocess receives only the desktop session variables it needs when the operator requests the browser connection. The optional Model Pool check uses the official `v1.0.2` release in an isolated uv environment with the host's Python 3.13. It refreshes the tool list after notification and recognises the execution names `run_code_cell` and `execute_cell`. The bridge version and the remote tool surface are reported independently. The host can list tools without opening a browser, and the connection check calls only the bridge bootstrap tool. [Official browser-connected Colab MCP](https://github.com/googlecolab/colab-mcp)

```sh
python -m model_pool_mcp.compute.colab_bridge
python -m model_pool_mcp.compute.colab_bridge --connect
python -m model_pool_mcp.compute.provider_mcp google-colab
```

The remote MCP uses Google Cloud authentication. Public catalogue discovery succeeded with protocol `2025-11-25`. Isolated ADC with `cloud-platform` and `colaboratory.readonly` issued a temporary credential. The protected call required an explicit quota project. An approved dedicated project with billing disabled and the Colab API enabled returned the Free subscription and T4 Standard eligibility. [Colab MCP reference](https://developers.google.com/colab/api/reference/mcp) · [Google Cloud MCP authentication](https://docs.cloud.google.com/mcp/set-up-authentication-mcp-servers)

For an approved project with the Colab API available, the optional flag passes that project through `x-goog-user-project` on this invocation. Supply the existing access token in `MODEL_POOL_COLAB_ACCESS_TOKEN`. The probe queries only subscription and runtime-spec eligibility. The report excludes project identifiers, credentials, connection details and notebook metadata. Project and service administration happen outside this probe. Runtime creation and deletion require the separate `colaboratory` write scope. [Google Cloud MCP configuration](https://docs.cloud.google.com/mcp/configure-mcp-ai-application) · [Colab REST API](https://developers.google.com/colab/api/reference/rest)

```sh
python -m model_pool_mcp.compute.provider_mcp google-colab --existing-token --colab-quota-project PROJECT_ID
```

The operator-supervised browserless pilot accepts only a freshly checked Free account and an explicitly eligible `VARIANT_GPU / T4 / SHAPE_STANDARD` key. It fixes request, runtime and execution IDs before dispatch and records intent in the ledger. The ownership check validates the exact name and spec returned by creation. Cleanup addresses only that runtime and verifies its absence with a separate lookup. Unresolved attempts block additional pilots. The pilot loads the reviewed fixed fixture and remains outside the public worker and routing entry points. [Colab runtime creation](https://developers.google.com/colab/api/reference/rest/v1beta/runtimes/create) · [Colab runtime deletion](https://developers.google.com/colab/api/reference/rest/v1beta/runtimes/delete)

Several Kaggle consent pages opened during earlier independent attempts. Those were Kaggle OAuth attempts. The preflight now allows one consent page per invocation, builds a fresh authenticated MCP session afterwards, and keeps browser output out of the JSON result. It never prompts for Colab authorization. The Colab Free interactive TPU smoke evidence remains in the declaration and issue. A new owner-approved Colab Free T4 pilot used the `colab-t4` profile of the same [reviewed synthetic fixture](../examples/compute/kaggle-t4-qualification.ipynb). The browser bridge exposed `run_code_cell` and staged the fixed fixture. The operator selected the T4, triggered the cell in the notebook and used **Disconnect and delete runtime**. The UI returned to **Reconnect** and disabled the deletion action. The private ledger contains the pilot's receipt and timestamped measurements.

| Pilot measurement | Observed value |
| --- | ---: |
| Request to first assigned observation | 19.60 s |
| Observed assignment to first release confirmation | 83.16 s |
| Request to first release confirmation | 102.76 s |
| Worker pipeline | 7.732 s |
| Setup | 7.406 s |
| Synchronized computation wall time | 0.323 s |
| GPU stream elapsed time | 0.323 s |
| PyTorch peak tensor allocation | 17,274,880 B |
| Held-out accuracy on 512 synthetic samples | 98.44% |

The browserless pilot completed the same fixture via the official remote MCP on one T4. Observed assignment took 4.017 s. Setup took 5.768 s, computation wall time 0.336 s, CUDA stream time 0.336 s, and the fixture pipeline 6.106 s. The full execution tool call took 12.269 s. Accuracy was 98.44% and peak PyTorch tensors were 17,274,880 B. Delete and independent absence verification took 1.315 s, for 18.611 s from request to confirmed release. The MCP SDK reported an invalid progress notification with a missing token. Its final execution result contained the complete measurement. The billing-disabled project stayed in use for this one supervised pilot.

The second remote MCP pilot used the same image versions, fixture and Free tier. Assignment took 3.667 s. Setup took 5.499 s, synchronized computation wall time 0.319 s, CUDA stream time 0.318 s, and the fixture pipeline 5.820 s. The execution tool call took 11.299 s. Accuracy was 98.44% with a peak PyTorch tensor allocation of 17,274,880 B. Delete and independent verification took 1.337 s, for 16.853 s from request to confirmed release.

The UI and MCP timestamps bound observed lifecycle intervals. GPU stream time and process timing are independent from provider-metered consumption. Two remote MCP samples support a repeatability check, with placement p95 and current Free quota still unknown. [Colab FAQ](https://research.google.com/colaboratory/faq.html)

## Modal Starter readiness

On 2026-12-19 the official workspace UI showed the Starter plan, displayed credits of USD 30.00, usage of USD 0.00, a USD 30.00 usage limit and a USD 0.00 net spend limit for the December cycle. The private ledger records the observed monetary values under an opaque workspace alias. These observations expire after 15 minutes. Accelerator-hour allowance and live availability are unknown. Modal supports billing export on Team and Enterprise. Its Starter workspace UI distinguishes the compute usage cap from the net spend cap, and its GPU documentation requires a valid payment method. [Modal billing](https://modal.com/docs/guide/billing) · [Modal budgets](https://modal.com/docs/guide/budgets) · [Modal GPU acceleration](https://modal.com/docs/guide/gpu)

The supervised pilot rechecked USD 30.00 of remaining credits and the USD 0.00 net spend cap before creating one Sandbox in a non-detached App. It used the official Modal Python SDK 1.7.1, a public PyTorch image pinned by digest, one T4, one CPU core and 4 GiB of host memory. The Sandbox had a 180 s lifetime, blocked outbound networking and used no volumes. The workload and output validation are shared with the Colab pilot. The one-hour token was revoked after confirming termination, a repeat authentication request was rejected, and the temporary credential file was removed. [Modal Sandbox lifecycle](https://modal.com/docs/guide/sandbox-lifecycle)

The SDK returned the assigned Sandbox after 59.953 s, including provisioning and image preparation. Setup took 1.800 s, synchronized computation took 0.337 s, the CUDA stream elapsed 0.337 s and the fixture pipeline took 2.145 s. The execution call took 8.518 s. Accuracy was 98.44% and peak PyTorch tensors were 17,274,880 B. Termination and an independent terminal-state query took 1.559 s, for 70.047 s from request to confirmed termination. Billing ingestion and actual metered spend for the run have not been independently observed. This single sample remains pilot evidence. Both providers used PyTorch 2.14.1+cu130 and 13.0 CUDA builds. The different provisioning and setup timings leave production placement and percentile estimates open.

## Kaggle Free readiness

PR #19 records independent computations on both T4s as owner-reported historical evidence. TPU v5e-8 eligibility and queue entry were observed without assignment. The owner removed the notebook associated with the TPU request and deferred TPU testing. There is no provider-side cancellation or deallocation observation for that request. The next qualification fixture targets T4 ×2 only.

Run `python -m model_pool_mcp.compute.provider_mcp kaggle` for the public catalogue check. The catalogue exposes notebook info, creation, session status, cancellation, output retrieval, and `get_accelerator_quota`. The latter returned `authentication-required` as a provider-tool response after OAuth and a fresh authenticated MCP handshake. HTTPS requests reached the service and the consent callback obtained a token. Current GPU quota remains unknown. The advertised status request identifies notebook plus optional version label, while cancellation takes `kernelSessionId`. Verify exact ownership and the reported terminal runtime state before enabling placement. [Official Kaggle MCP](https://www.kaggle.com/docs/mcp)

```sh
python -m model_pool_mcp.compute.provider_mcp kaggle --kaggle-oauth
python -m model_pool_mcp.compute.provider_mcp kaggle --existing-token --record-account OPAQUE_32_HEX_ALIAS
model-pool compute-report --provider kaggle
```

Use the official access token supplied to the probe process through `KAGGLE_API_TOKEN` or `MODEL_POOL_COLAB_ACCESS_TOKEN`, as applicable. Set the same model store for the probe and report. The optional account alias is local and opaque. The latest redacted observation is stored in the private ledger. GPU and TPU quota scopes remain separate, provider duration fields retain seconds internally, remaining quota is provided only when explicitly reported, and displayed account evidence expires after 15 minutes. A newer failed check supersedes an older successful reading. The report distinguishes provider-tool, HTTP, transport, protocol and timeout errors.


The queue simulator applies an allocation wait budget of up to 120 seconds by default, a separate execution timeout and an end-to-end deadline. At timeout the simulator cancels the exact owned ticket and checks terminal evidence. A late assignment is released without execution. An ambiguous cancellation blocks the account scope and is visible in the receipts and dashboard. Restart can reconcile a recorded owned ticket or lease. The queue runs outside the existing local worker lock. Queue time, owned allocation, execution and confirmed teardown are recorded separately. A queued or cancelled observation contributes to censored waits rather than assigned-device consumption. Transport authentication, provider polling behavior and confirmation of actual deallocation remain part of the live acceptance gate.

[The reviewed Kaggle fixture](../examples/compute/kaggle-t4-qualification.ipynb) is a private interactive notebook candidate. It trains a fixed synthetic classifier sequentially on each T4, without external data or network access from the workload. It captures held-out accuracy, pipeline wall time, CUDA build and per-device tensor allocator peak. The CPU reference achieved 98.44% held-out accuracy. For the live test, verify current Free GPU quota, confirm the private notebook and exact owned session, and measure queue and release separately. Kaggle documents manual management through Active Events; use it for owner-supervised inspection where session identity or terminal release cannot be verified through MCP. [Kaggle notebook session management](https://www.kaggle.com/docs/efficient-gpu-usage)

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

The local hardware inventory identified an RTX 4060 Laptop GPU with 8,188 MiB nominal driver-visible memory. The installed ONNX worker environment exposes CPU inference and its PyTorch build has no CUDA support. This inventory establishes hardware presence. It leaves local accelerator qualification, combined qualification-branch compatibility, production-size workloads and remote release verification open under issue #18.
