# HPC roadmap evidence for issue #18

## Recovery and costs

Colab and Modal save creation intent before calling the provider, record exact
assignment evidence in the private SQLite ledger, and checkpoint the outcome
before cleanup. Mock restarts verified late assignments, an inconclusive empty
lookup, mismatched identities and a duplicate release. Tests also cover timeouts,
cancellation, a failed outcome write and an interruption during cleanup after
successful execution. The affected provider account stays blocked while the
resource is ambiguous.

Modal admits a bounded pilot only against current USD billing evidence.
Reservations account for pending credits and survive confirmed termination.
They are closed by attributable billing evidence or proof that Sandbox creation
was never submitted. A simulated stale observation, oversize usage cap and
insufficient unreserved balance all prevented Sandbox creation. A later
read-only Starter workspace check showed USD 30.00 in credits, USD 0.00
in displayed aggregate usage and a USD 0.00 net spend limit. Usage and
resource breakdowns supplied no exact cost for the historical sandbox.
The ledger therefore retains the workspace observation and leaves the
cost of that execution unknown.

## Benchmark evidence

Five cold local CPU samples per size used PyTorch 2.9.1+cpu, seed 18, FP32
and the versioned T4 fixture. The input and prediction digests were consistent
within every size. End-to-end includes launching and waiting for the local
fixture process. The computation column is the timed fixture computation.

| Size | Training / held-out | CPU samples | Median compute | Median end-to-end | Comparable Colab / Modal |
| --- | ---: | ---: | ---: | ---: | ---: |
| Small | 2,048 / 512 | 5 | 13.90 ms | 2,852.17 ms | 0 / 0 |
| Medium | 8,192 / 2,048 | 5 | 34.59 ms | 2,914.28 ms | 0 / 0 |
| Large | 32,768 / 8,192 | 5 | 132.71 ms | 3,246.40 ms | 0 / 0 |

The earlier headless Colab observations for the small workload were 18.611 s
and 16.853 s through confirmed release. The earlier Modal observation was
70.047 s. Those receipts predate the digest checks and provide screening
context.

A subsequent pass measured one cold CPU worker and one independent Colab
runtime per size with the current fixture. All input and prediction digests
matched the corresponding CPU result. The request-to-release measurement
includes the provider preflight for Colab and process exit for the CPU.

| Size | Held-out accuracy | CPU compute | Colab compute | CPU end-to-end | Colab end-to-end |
| --- | ---: | ---: | ---: | ---: | ---: |
| Small | 98.44% | 16 ms | 311 ms | 2.423 s | 19.888 s |
| Medium | 99.61% | 17 ms | 476 ms | 2.044 s | 26.861 s |
| Large | 99.69% | 95 ms | 387 ms | 2.377 s | 21.326 s |

PyTorch versions were 2.9.1+cpu and 2.14.1+cu130. All three Colab
runtimes were independently confirmed released and Google Cloud reported
billing disabled before and after the pass. The measured result supports
keeping this fixture on the CPU. The series has one remote sample per size
and leaves p95 and current Colab quota unknown.

A supervised Modal Starter T4 pilot completed the large workload in
10.958 s, including 343 ms of computation and 1.327 s to terminate the
sandbox and confirm its exit. Input and prediction digests matched the five
CPU samples and held-out accuracy was 99.69%. The CPU median was 3.246 s
end to end with 133 ms of computation. Modal used PyTorch 2.14.1+cu130.
The pilot used included credits under a verified USD 0 spend limit. After
the hourly window closed, the provider matched a metered charge of
USD 0.00068820 to the pilot and reported USD 0 billed for the workspace.
The ledger closed the reservation as covered. The temporary token was
revoked and a fresh client confirmed it could no longer authenticate.

The local `embed` baseline used the installed E5 model, short synthetic
passages and a cold worker per request. All five calls per batch size
completed. Median wall times were 1.865 s for one passage, 2.340 s for four
and 2.157 s for sixteen. Peak worker RSS was 1,174 MiB across the three
batches. These are local service timings for small inputs. They leave the
accelerated adapter and its representation parity to a separate test.

### Colab control path

Five uncredentialed calls to the public Colab MCP catalogue returned HTTP
200 in 0.807–0.934 s with a new connection per call. The median was 0.840 s.
The DNS-to-TCP phase was 22–23 ms and TCP-to-TLS was 88–113 ms. The interval
from TLS completion to the first response byte was 622–705 ms and includes
provider work. Five calls after the first request with the same HTTP client
took 173–205 ms, with a median of 175 ms. The control accessed only the
public tool catalogue. It excludes runtime allocation or execution.
[Colab MCP catalogue](https://developers.google.com/colab/api/reference/mcp#get_mcp_tool_specifications) · [curl timing definitions](https://curl.se/docs/manpage.html#-w)

The three existing T4 receipts record 2.66–2.92 s before submitting the
allocation, 3.76–4.14 s from the allocation request to observed assignment,
and 0.53–0.78 s from assignment to execution submission. The execution call
and result validation took 11.06–18.05 s, including 5.67–7.71 s measured in
the fixture. The remaining 5.39–10.34 s can include kernel startup, imports,
server handling, serialization and transport. The 2.5–4.6 ms fixture
transfer was input staging to the device. Provider calls and unattributed
time now appear separately in the CLI and dashboard. Neither the catalogue
control nor the unattributed time establishes a network-only execution cost.

A second public control used 20 sequential pairs. Each curl process sent
the first `tools/list` request over a new connection and reused that
connection for the second request. All 40 responses were HTTP 200.

| Client interval | Fresh p50 | Fresh p95 | Reused p50 | Reused p95 |
| --- | ---: | ---: | ---: | ---: |
| DNS lookup | 1.7 ms | 2.2 ms | — | — |
| TCP connect after lookup | 22.2 ms | 22.6 ms | — | — |
| TLS after TCP connect | 102.6 ms | 105.3 ms | — | — |
| Pre-transfer to first response byte | 653.3 ms | 722.1 ms | 148.4 ms | 157.3 ms |
| Whole public catalogue request | 822.7 ms | 877.4 ms | 170.5 ms | 179.7 ms |

These intervals are client observations for the public catalogue. The
first-byte interval includes request transit and provider response work.
The catalogue cannot substitute for an authenticated runtime call,
and its latency is kept out of the pilot performance cohort.
[Colab MCP catalogue](https://developers.google.com/colab/api/reference/mcp#get_mcp_tool_specifications) · [curl timing definitions](https://curl.se/docs/manpage.html#-w)

One separate anonymous run through the repository's MCP client recorded
847 ms for protocol initialization and 958 ms for tool listing, using
protocol version 2025-11-25. This checked the instrumentation against the
live endpoint. The curl series and the single client run measure different
call sequences.

New Colab receipts record client wall time and outcome for each reviewed
MCP operation. The preflight includes protocol initialization, catalogue
and account queries, and the initial runtime lookup. Allocation, kernel
session creation, execution and release have their own entries. Durable
recovery records its observed lookup and verified release separately.
An error reply on the release lookup can be the expected proof of absence.
The RPC view contains operation names and timings. It discards request
arguments, reply payloads and credentials. History predating this
instrumentation continues to show its broader measured intervals. The
execute RPC interval outside the fixture remains unattributed.

### Local JAX tensor screen

The optional `scripts.jax_tensor_study` probe requires JAX only in its
qualification environment. It uses three fixed square FP32 matrix sizes,
an explicit backend, seed 18 and the same XLA precision setting. It
fingerprints the two inputs and validates 17 output cells against a host
float64 reference. Compilation, synchronized iterations, input staging
and output staging are separate. The GPU run reused the host CUDA 13.3
installation with JAX 0.11.2, cuDNN and NCCL in a temporary environment.
No project dependency or host configuration changed. [JAX benchmarking](https://docs.jax.dev/en/latest/benchmarking.html)

| Matrix | CPU compile | RTX 4060 compile | CPU median compute | RTX 4060 median compute |
| --- | ---: | ---: | ---: | ---: |
| 512 × 512 | 87 ms | 4,522 ms | 0.95 ms | 0.14 ms |
| 2048 × 2048 | 9 ms | 3,950 ms | 17.27 ms | 2.42 ms |
| 4096 × 4096 | 9 ms | 5,465 ms | 189.06 ms | 18.75 ms |

A separate cold process per backend ran `--size 4096 --iterations 64`.
CPU wall time was 14.975 s and RTX 4060 wall time was 10.050 s, a 32.9%
reduction including import, compile, staging, execution, validation and
process exit. Input fingerprints matched and the sampled cells showed zero
absolute error on both backends. The local GPU process exited and the NVIDIA
compute process list returned empty. A single process per backend establishes
screening evidence. The 64 iterations reuse device-resident inputs and do not
count as independent end-to-end trials.

### Colab TPU qualification

The operator probe reuses the fixed 4096 × 4096, 64-iteration JAX fixture
and the Colab runtime lifecycle used by the T4 pilot. It requires a fresh
Free subscription observation, an eligible standard V5E1 spec and all five
lifecycle tools. The ledger records initialization, compilation, synchronized
computation and input/result staging separately from the MCP call. The same
runtime identity is used for deletion and for the independent absence check.
Elapsed time outside the timed fixture includes remote and local handling.
The host/device timings come from inside the runtime. Neither interval measures
network transfer alone.

Three supervised Colab Free attempts confirmed eligibility for the standard
V5E1 spec. Each create call reached its deadline. Exact runtime lookup or
reconciliation identified the owned instances after 101.035 s, 151.080 s
and 151.677 s from the allocation request. The final recovery used a fresh
MCP connection after a transport timeout. All three releases were confirmed
independently. No kernel executed, so TPU compute time, version parity and
effective available hours remain unknown. Google Cloud billing stayed
disabled. The observed provisioning time alone exceeded the complete local
execution time for this fixture.
[Colab runtime creation](https://developers.google.com/colab/api/reference/mcp/tools_list/create_runtime)

### Comparable matrix receipts

The same reviewed JAX fixture can be used by the separately approved
Colab Free T4 and v5e-1 profiles. Each profile requires current eligibility
for its standard spec and still uses the shared runtime ownership and
release verification. The existing PyTorch T4 classifier remains a separate
benchmark. Modal has no comparable matrix receipt.

`python -m scripts.tensor_benchmark --local cpu --local gpu --repeat 3`
collects alternating local samples in the existing ledger. Each sample
starts a new JAX process. The RTX process is reaped and independently checked
through NVIDIA's compute process list. Pass `--receipt ATTEMPT_ID` for each
existing receipt to produce a comparison without performing an execution.
Use the same model home to collect and read the benchmark. The comparison
checks the input fingerprint, shape, precision, iteration count, JAX,
jaxlib and NumPy versions, reference error and confirmed release.

| Backend | Comparable runs | Median synchronized computation | Median end-to-end |
| --- | ---: | ---: | ---: |
| Local CPU | 3 | 16.217 s | 19.923 s |
| Local RTX 4060 Laptop GPU | 3 | 1.104 s | 11.386 s |

These six launches used JAX and jaxlib 0.11.2, NumPy 2.5.5, the same
4096 × 4096 FP32 inputs and 64 synchronized iterations. All six confirmed
release. The table is screening evidence. The report keeps p95 absent until
there are at least 20 comparable, independently released runs in a series.
A faster local arm still under screening prevents the report from proposing
a p95 comparison against a slower baseline. The latency gate supplies no
quota, billing or authorization evidence for provider activation.

A second comparison used the exact Colab T4 software versions on all three
backends (JAX and jaxlib 0.11.1, NumPy 2.4.6). Input fingerprints matched,
the 17 reference cells had zero absolute error, and all releases were
confirmed. The local values are medians. Colab has one comparable run.

| Backend | Comparable runs | Synchronized computation | End-to-end |
| --- | ---: | ---: | ---: |
| Local CPU | 3 | 14.807 s | 19.379 s |
| Local RTX 4060 Laptop GPU | 3 | 1.260 s | 10.406 s |
| Colab Free T4 | 1 | 1.805 s | 18.057 s |

The Colab run took 2.672 s for preflight, 4.037 s for provisioning,
0.595 s for session creation and 1.400 s for release. Within its 9.326 s
execution call, measured initialization took 4.261 s, compilation 0.631 s
and input staging 0.236 s. The remaining 1.747 s of the execution call is
unattributed and may include client, service and transport work. The T4
accelerated computation relative to the CPU, but the complete run took
73.5% longer than the best local baseline. The screen does not warrant a
20-run remote qualification campaign for this workload.

### Local E5 CUDA screen

`scripts.e5_cuda_study` used ONNX Runtime 1.32.0 with the same verified
E5 revision `614241f622f53c4eeff9890bdc4f31cfecc418b3`, FP32 arithmetic,
tokenizer, ordered inputs and masked mean plus L2 normalization on both
providers. The CUDA session disabled TF32 and confirmed MatMul, FusedMatMul,
and other nodes on the RTX 4060 through a separate profile. Query and passage
vectors preserved their 384 dimensions. Across the tested shapes, the maximum
absolute CPU–CUDA vector difference was 8.15e-8. Both padded implementations
also passed parity against ordinary per-input CPU execution. The release
worker still uses its default CPU provider and per-input path.
[ONNX Runtime CUDA provider](https://onnxruntime.ai/docs/execution-providers/CUDA-ExecutionProvider)

| Input and worker strategy | CPU request | CUDA request | CPU process | CUDA process |
| --- | ---: | ---: | ---: | ---: |
| 1 short passage, per-input | 12.7 ms | 81.4 ms | 1.390 s | 1.892 s |
| 4 short passages, per-input | 53.8 ms | 87.9 ms | 1.379 s | 2.046 s |
| 16 short passages, per-input | 197.7 ms | 125.9 ms | 1.702 s | 2.463 s |
| 16 short passages, padded batch | 178.5 ms | 79.5 ms | 1.621 s | 1.917 s |
| 16 longer passages, padded batch | 1,425.2 ms | 170.5 ms | 3.190 s | 2.734 s |

These are medians of three independent cold processes per backend and shape.
Process time includes import, model and provider initialization, prediction,
response serialization and exit. The long batch was 14.3% faster end to end
on CUDA. That screening estimate falls short of the 20% decision threshold.
Comparative p95 remains unmeasured for those shapes. Keep those requests on
the CPU. The CUDA provider was installed only in the temporary qualification
environment. Model files were reused from the local verified snapshot.

The largest allowed E5 request holds 16 passages. A separate synthetic fixture
uses the same bilingual text profiles at 477–499 tokens per passage including
the role prefix and special tokens, below the 512-token worker bound. Run it
with `python -m scripts.e5_cuda_study --size 16 --batch --text-repetitions 11
--repeat 20` in the prepared CPU/CUDA qualification environment. Each pair
launches fresh processes, alternating CPU-first and CUDA-first. End-to-end
timings include the CUDA device and occupancy check, child process startup
and exit, and decoding the result. The process interval and the CUDA check
are also recorded separately. A separate profiling invocation verifies CUDA
operators and is excluded from timed samples. Query vectors and every batch
are checked for parity with per-input CPU results. The p95 calculation uses
the same nearest-rank method as the compute ledger.

| Backend | Median setup | Median request | Median process | Median end-to-end | End-to-end p95 |
| --- | ---: | ---: | ---: | ---: | ---: |
| CPU | 1.242 s | 4.136 s | 6.395 s | 6.397 s | 6.636 s |
| RTX 4060 Laptop GPU | 1.575 s | 0.283 s | 3.101 s | 3.147 s | 3.528 s |

Across 20 paired runs, the RTX p95 was 46.8% lower. All 20 pairs favored the
RTX and 19 cut end-to-end time by at least 20%. The largest absolute CPU–CUDA
vector difference was 5.38e-8. The CUDA availability check
took 44 ms at the median and 1.962 s at the maximum. All timed processes
exited, and the final NVIDIA compute process list was empty. These measurements
justify a local CUDA candidate for this near-limit input shape. Batch count
alone is insufficient to identify it because the short and medium 16-item
fixtures have different costs. The reported intervals cover the study harness.
They leave full MCP delivery latency, device memory peaks and energy unmeasured.

### Local CUDA shadow recommendation

A separate set of 20 paired cold processes compared the per-input CPU worker
algorithm with padded CUDA using the same near-limit fixture. End-to-end p95
was **5.038 s on CPU and 2.975 s on the RTX**, a **41.0% reduction** including
the CUDA availability check. The largest absolute vector difference was
5.38e-8. Before each CUDA run the single RTX 4060 Laptop GPU was idle and
reported 7,856 MiB free with NVIDIA driver 620.85.02.

With `MODEL_POOL_SHADOW_ROUTING=1`, the existing CPU worker reports the
embedding role, sorted input token counts, runtime version and thread count
in its private receipt. The shadow router requires a matching profile and
model revision, paired timing and parity evidence, the qualified hardware
and driver, and an idle GPU with at least the free memory observed during
qualification. This is a read-only device probe. The CUDA recommendation
appears in Routing Intelligence with the timing evidence and the separately
measured device check. Reported free memory is an admission observation.
[NVIDIA device query reference](https://docs.nvidia.com/deploy/nvidia-smi/index.html)

To produce an evidence entry, run `python -m scripts.e5_cuda_study --size 16
--batch --cpu-per-input --text-repetitions 11 --repeat 20`, then pass the
result JSON to `python -m scripts.e5_cuda_study --shadow-report <study.json>`.
The converter prints the existing snapshot format for operator review. Store
the reviewed entry in `$MODEL_POOL_HOME/.compute/shadow-v1.json` with mode
0600, preserving other snapshot entries.

Two actual local MCP calls exercised the same shadow path in an isolated
model home. The 477–499-token fixture recorded a GPU shadow recommendation
and a 1.983 s availability check. The 47–49-token fixture recorded a CPU
recommendation and skipped the device query. Both executed on the CPU and
their workers exited.

### Opt-in CUDA through MCP

`MODEL_POOL_LOCAL_CUDA=1` permits the E5 worker to use the qualified local CUDA
profile. The server requires an installed CUDA-enabled ONNX Runtime and the
same reviewed snapshot, role, token counts, runtime, thread count, model
revision, hardware, driver and observed memory headroom as the shadow policy.
The parent sends the approved token arrays directly to its ephemeral worker.
The CUDA worker validates the shape and runs the same padded implementation
as the qualification study. Its E5 representation ID is identical to the CPU
worker's. The receipt records the actual engine and the CUDA admission,
session setup, embedding and release-check intervals.

After reaping the worker, the server independently checks that the worker PID
has no NVIDIA compute context. A recoverable CUDA failure can retry once on
CPU within the original timeout after verified release. The attempts have
separate receipts for the same job. Requests outside the qualified shape
use the CPU. The opt-in expects a pre-existing, compatible local CUDA
environment and installs no providers, drivers or dependencies.

The local stdio MCP comparison used 20 alternating CPU/CUDA pairs of the
same 16 passages at 477–499 tokens. Each call started a new inference
worker. The timer covered the complete MCP call, including admission,
worker teardown and result decoding.

| Backend | Median MCP call | MCP p95 |
| --- | ---: | ---: |
| Per-input CPU | 4.088 s | 5.236 s |
| Padded RTX 4060 Laptop GPU | 2.394 s | 2.960 s |

CUDA reduced p95 by **43.5%** in this series. It preserved the representation
ID and the largest absolute vector difference was 5.38e-8. All 20 CUDA
receipts confirmed release. Median CUDA admission, session setup, embedding
and release checks took 419 ms, 757 ms, 239 ms and 21 ms respectively. The
embedding interval includes the synchronized ONNX call, its host/device
copies and pooling. Those components were not timed independently.

The short 47–49-token request with opt-in still used CPU. In a separate
screen one CUDA call spent 2.346 s in admission and took 4.024 s end to end,
versus 3.014 s on CPU for its pair. The measured p95 qualifies consecutive
requests of the studied shape. Waking a suspended GPU can change the
comparison for isolated requests. The production CPU default is retained.

### Suspended CUDA device

Three additional paired MCP calls began the GPU leg with the RTX confirmed
in runtime suspension. The CPU median was 3.316 s and the CUDA median was
4.116 s. CUDA admission took 2.264–2.400 s and CUDA lost two of three pairs.
This screen leaves cold-start p95 unmeasured.

Local admission and shadow routing now consult the single NVIDIA display or
compute PCI device's runtime power state before querying the NVIDIA driver.
Known suspended, transitional or error states keep the request on CPU.
Active placement checks early enough to skip the routing tokenizer as well.
The receipt records the state used by active placement. The shadow GPU
alternative records the corresponding rejection reason. An absent, unsupported
or ambiguous power reading leaves the existing live device checks in charge.
The passive observation is instantaneous and a later power transition remains
possible. [Linux runtime power status reference](https://www.kernel.org/doc/Documentation/ABI/testing/sysfs-devices-power)

After the guard, three real long requests with CUDA opt-in completed on CPU
at a median of 2.977 s. Admission took 0.928–2.043 ms. The GPU remained
suspended and the kernel's accumulated active-time counter did not change
during any of those requests. A real request in shadow mode also recorded
the suspension rejection while the device stayed suspended.
A separate request starting with the GPU active still executed through CUDA
with verified release and a maximum absolute CPU–CUDA vector difference of
5.38e-8.

### External E5 qualification fixture

A supervised Colab Free T4 probe now prepares the same 16 synthetic
passages used by the near-limit local fixture. Its reviewed code includes
the existing E5 adapter, padded CUDA implementation and profiling helpers.
It requires the qualified ONNX Runtime, NumPy and tokenizer versions before
fetching the public model assets. The three artifacts total 487,351,893 bytes.
The fixture pulls the pinned revision into a temporary directory, verifies
each byte count and digest, and removes the files with the fixture's directory.
The existing pilot lifecycle owns and verifies release of the runtime.
[Multilingual E5 small model card](https://huggingface.co/intfloat/multilingual-e5-small)

The HPC server computes a fresh CPU reference before authenticating to Colab.
If the reviewed local runtime, fixture or weights are unavailable, it returns
`e5-reference-unavailable`. The client may retry the same job ID after restoring
the prerequisite. For each of the 16 vectors, the
provider returns four ordered fingerprints of shifted component bins. A
matching fingerprint for each vector bounds the component differences by
1/16,384. This preserves order, shape and the FP32 representation ID without
returning the full vectors. The probe checks vector normalization and profiles
at least one CUDA matrix or attention operator. The ledger records the CPU
reference fingerprint, artifact acquisition, session setup, embedding pass,
client calls and verified release. The embedding pass includes tokenization,
the ONNX call, copies and pooling. Artifact acquisition includes response
handling and file verification.

The bundled source was exercised offline on the local RTX using the
installed public snapshot. All 16 vectors matched the local CPU bin
reference, and profiling observed CUDA MatMul and FusedMatMul. Simulated
Colab replies covered accepted parity, rejected output order and verified
release in both cases. The supervised Free T4 run used the official MCP and
confirmed release in 9.620 s after a missing dependency interrupted the
fixture before artifact acquisition. Preflight, allocation, session and
verified release already totalled 8.155 s, above the local CPU and RTX p95
of 5.236 s and 2.960 s for this workload. Remote E5 compute time and
numerical parity remain unmeasured. The observed overhead does not warrant
installing the dependencies and downloading the artifacts for this shape.

## Accounting and routing

The read model exposes per-attempt phases, credit reservations and confirmed
usage, quota observations and the backlog beyond the current date window.
The CLI and five loopback dashboard views consume the same projections.
Incomplete intervals, overlapping device measurements and duplicate receipt
sequences are covered by the compute tests.

Local real-weight shadow validation checked query and passage vectors with
the installed E5 revision, English and Portuguese MiniLM label rankings and
scores, and four exact SymPy solve forms. Both Portuguese fixtures ranked the
unexpected label in both modes. The English fixture matched its expected top
label. The worker remained local in every case. The five-call median was
205 ms with the dashboard off and 218 ms with it idle. Across twelve loopback
GETs, dashboard latency was 7.84 ms at p50 and 12.53 ms at p95. These samples
screen for overhead and do not establish a regression threshold.

## Kaggle and activation

The public official MCP catalogue advertised GPU quota and notebook-session
operations. Status can be queried by notebook and version while cancellation
takes a kernel session ID. An authenticated quota read remains unresolved
after the earlier OAuth tool response. GPU quota, exact request-to-session
correlation and terminal resource release are required before scheduling the
T4 ×2 fixture. The TPU remains deferred.

## Current routing decisions

| Workload and resource | Decision | Evidence |
| --- | --- | --- |
| E5 near-limit 16-passage fixture, active local RTX 4060 | Qualified for explicit local CUDA opt-in | 43.5% lower MCP p95 across 20 pairs, with embedding parity and confirmed release |
| E5 other tested shapes or runtime-suspended local RTX | CPU | Smaller shapes showed insufficient benefit. Suspended-device screening favored CPU in two of three pairs. |
| Fixed classifier at all three tested sizes, Colab T4 | CPU | Comparable prediction fingerprints and confirmed release. The Colab run was slower at every size. |
| E5 near-limit 16-passage fixture, Colab T4 | Local | Missing hosted dependency. Remote control operations alone exceeded both local p95 values. |
| JAX 4096 × 4096 matrix workload, Colab T4 | Local | Matched versions and validated results. The T4 end-to-end sample was 73.5% slower than the local RTX median. |
| JAX 4096 × 4096 matrix workload, Colab TPU v5e-1 | Local | Three allocation deadlines and confirmed release. TPU compute remains unknown. |
| Large fixed classifier, Modal T4 | CPU | Matching predictions and confirmed release. Modal took 10.958 s versus a local median of 3.246 s. |
| Kaggle accelerators | GPU pending, TPU deferred | The authenticated GPU quota check is unresolved. |

## Offline routing with imperfect arrival forecasts

The offline study compares five policies on 19 held-out traces of 24 arrivals
each. It keeps the original four-arrival perfect-forecast replay as a
regression check. The new traces include sparse traffic, bursts, a sustained
queue, abrupt drift, cold start, incompatible revisions, cancellations, and
early and late arrivals. Phase timing shocks include one shared term and
independent residuals for queue, initialization, transfer, compute and
teardown. Calibration, held-out arrivals and held-out timings use seeds 18,
19 and 20 respectively. Pending arrivals and realized durations are hidden
from placement and release decisions. A regression test changes a hidden
arrival and compares the decisions before it occurs.

```sh
PYTHONPATH=src python -m scripts.lease_replay --offline
store=$(mktemp -d)
PYTHONPATH=src python -m scripts.lease_replay --offline --case periodic-low-error --mode automatic --ledger-home "$store"
PYTHONPATH=src python -m model_pool_mcp.cli --home "$store" compute-dashboard --port 8890
```

The synthetic receipts use 2026-12-19 UTC. In the dashboard, choose that date
and open Routing or Lifecycle to see selected and rejected alternatives,
successors and teardown evidence. The report accounts for one allocation and
one teardown per lease. Unknown release retains a reservation and excludes
the allocation from confirmed time. The replay uses one serialized dispatch
slot. A separate CP-SAT fixture exercises concurrent placement across device
scopes.

| Synthetic traffic | Matched completions | Batch p95 | Automatic p95 | Batch allocated | Automatic allocated | Decision |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| Periodic, low error | 24 | 8.868 s | 8.648 s | 180.376 s | 164.251 s | Eleven fewer cold starts. The 2.5% p95 gain misses the latency gate. |
| Periodic, high error | 24 | 10.312 s | 10.312 s | 170.998 s | 171.714 s | Prefer ready batching. The automatic confidence gate limits failed holds to 0.716 s, versus 10.016 s with ungated median forecasts. |
| Sparse | 24 | 8.868 s | 8.868 s | 180.376 s | 182.833 s | Release when the queue empties. Unguarded retention spent 9.201 s holding for requests that did not arrive in time. |
| Burst | 24 | 15.767 s | 15.767 s | 90.329 s | 90.329 s | Ready batching completed all 24 jobs. Ephemeral completed 14. |
| Mixed revisions and cancellation | 20 | 8.698 s | 8.698 s | 153.672 s | 156.272 s | Prefer ready batching. Four requests were cancelled. |
| Sustained queue | 10 | — | — | 43.322 s | 43.322 s | Ten completed, twelve deferred and two timed out. The latency sample gate is unmet. |

For the periodic matrix profile, the assumed billed setup saved by successful
reuse is 4.7 s of initialization plus 0.5 s of teardown. With the same task
work and flat metering, the expected saved allocated time breaks even when
the expected hold costs 5.2 s times the probability of successful reuse. For
example, a 3 s mean hold needs a reuse probability above about 58% under
these assumptions. Queue latency enters request timing separately. The study
reports matched p95s only with at least 20 clean pairs and exposes the 20%
latency screen against local, ephemeral and batching baselines.

The small classifier stays on CPU. E5 keeps its existing qualified RTX opt-in
when the device is active and uses CPU when it is suspended. The 10 GiB
capacity-only fixture completed 24 mock jobs within 20 s each under a
synthetic limit of USD 0.06 for the trace. Its local candidates were
infeasible. In the separate 10 s CP-SAT study, the mock RTX had 1 GiB available
after a resident model and the reserve, and the mock T4 had 14 GiB available.
The solver placed the 1 GiB task on the RTX and the 10 GiB task on the T4
concurrently. The overflow task was deferred under the one-lease account
limit. These figures describe simulated capacity with independent device
scopes.

The 95 replay combinations respected the modeled lease limit, covered
budget and provider idle rules. Stale entitlement, unknown quota or price,
and fully reserved credit blocked external placement. Unresolved release
blocked a second allocation. The existing mock lifecycle suite covers late
assignment, cancellation and ownership-specific restart reconciliation.
The latency gain over ready batching and the capacity evidence are
insufficient to propose a live pilot.

### Local CPU workload screening

JAX and jaxlib 0.11.1 and NumPy 2.4.6 were reused offline. Precision was
FP32 with the highest matmul precision setting. Each row is a single
process or case with repeated synchronized kernels. All checked cells
matched the FP64 reference.

| Workload | Kernel repetitions | Median synchronized compute | Compilation | Input staging | Compiled buffers |
| --- | ---: | ---: | ---: | ---: | ---: |
| 512 × 512 matrix | 5 | 0.96 ms | 155.80 ms | 6.40 ms | 3 MiB |
| 2048 × 2048 matrix | 5 | 28.23 ms | 14.22 ms | 7.39 ms | 48 MiB |
| 4096 × 4096 matrix | 5 | 242.82 ms | 14.82 ms | 51.40 ms | 192 MiB |
| 4096 × 4096 matrix, fresh process | 64 | 259.18 ms | 127.79 ms | 60.68 ms | 192 MiB |
| Four 2048 × 2048 matrices | 5 | 124.91 ms | 141.71 ms | 58.29 ms | 192 MiB |
| Four 2048 matrix-vector products | 64 | 1.21 ms | 197.76 ms | 31.35 ms | 64.09 MiB |

```sh
JAX_PLATFORMS=cpu CUDA_VISIBLE_DEVICES="" python -m scripts.jax_capacity_study --iterations 5
JAX_PLATFORMS=cpu CUDA_VISIBLE_DEVICES="" python -m scripts.jax_capacity_study --size 4096 --iterations 64
JAX_PLATFORMS=cpu CUDA_VISIBLE_DEVICES="" python -m scripts.jax_capacity_study --size 2048 --batch 4
JAX_PLATFORMS=cpu CUDA_VISIBLE_DEVICES="" python -m scripts.jax_capacity_study --size 2048 --batch 4 --operation matvec --iterations 64
```

Compiled-buffer estimates and process peak RSS are recorded separately. Peak
CPU RSS across these screens was 684 MiB, and result staging was below 0.06 ms.
The small CPU classifier reproduced the same held-out accuracy and prediction
digest in three launches, with a median of 2.869 s through process exit. Three
long E5 CPU launches with 16 passages of 477–499 tokens had a median of
5.933 s including process launch, initialization and exit. The RTX was
passively observed suspended. This round has no current per-device peak VRAM
or interference measurement. The previously qualified RTX runs are the
historical comparator. Local rendering could not be screened because no
supported renderer was found in the existing environment.

## Scientific workload qualification, initial CPU controls

The first tests address the [scientific workload milestone](https://github.com/PedroMglo/Model-Pool-MCP-/issues/18#issuecomment-7875853218).
Both fixtures generate their inputs locally and check results against
independently specified references. They exercise the XS band on the local
Fedora host. The larger duration bands and the 100-task portfolio still need
calibration. The study makes no requests to external compute services.

### Monte Carlo transmission through an absorbing slab

The control samples independent unit-rate exponential free paths with
NumPy 2.5.5, PCG64 and FP64. A photon is counted as transmitted when its path
is at least one optical-depth unit. The analytical transmitted fraction is
exp(−1) = 0.367879441171. The reported uncertainty is a pointwise 95%
Wilson binomial interval. The predeclared validation threshold is six
theoretical binomial standard errors at the final checkpoint of one million
photons, an absolute error of at most 0.002893370. The reference can fall
outside an intermediate 95% interval by chance, as it did at 10,000 photons
in the seed 18 run. [NIST Wilson interval reference](https://www.itl.nist.gov/div898/handbook/prc/section2/prc241.htm)

| Seed | Transmitted / simulated | Measured fraction | Pointwise 95% interval | Absolute error |
| --- | ---: | ---: | --- | ---: |
| 18 | 368,546 / 1,000,000 | 0.368546 | [0.367601, 0.369492] | 0.000667 |
| 19 | 367,596 / 1,000,000 | 0.367596 | [0.366652, 0.368542] | 0.000283 |
| 20 | 367,984 / 1,000,000 | 0.367984 | [0.367039, 0.368930] | 0.000105 |

All three runs passed the threshold. The sample standard deviation across
the three estimates was 0.000478. Seed 18 sampled about 33.1 million
photons/s, used approximately 59.3 MiB peak worker RSS and took about 0.50 s
through verified worker exit. This is a purely absorbing slab control with
dimensionless output. An MCX cube60 fluence result requires the matching
scattering scene and reference.

```sh
export PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
store=$(mktemp -d)
python -m scripts.scientific_study --home "$store" --seed 18
python -m model_pool_mcp.cli --home "$store" compute-dashboard --port 8890
```

In **Execution Analytics → Benchmark Results**, open the slab attempt to
inspect the estimate, analytical reference, convergence chart, all five
cumulative checkpoints and the routing receipt. The **Evidence source**
filter accepts `local-worker`. The JSON, CSV and SVG exports read the same
stored counts and identify the attempt and checksum. The chart and exports
were checked against two separate dashboard instances reading the same
ledger. To export without the dashboard, use the attempt ID printed by the
study.

```sh
python -m scripts.scientific_study --home "$store" --attempt "$attempt" --export json
python -m scripts.scientific_study --home "$store" --attempt "$attempt" --export csv
python -m scripts.scientific_study --home "$store" --attempt "$attempt" --export svg
```

### Tensor contraction CPU screen

The synthetic `ab,bc,cd->ad` control uses axis sizes (32, 256, 4096, 256),
seed 18, FP32 inputs, a single BLAS thread and five synchronous repeats per
path. Both paths use identical input bytes and passed the predeclared
relative residual limit of 5 × 10⁻⁶ against the FP64 reference.

| Path objective | Median compute | Planning | Logical intermediate | Peak process RSS before reference | Relative residual |
| --- | ---: | ---: | ---: | ---: | ---: |
| Fewer arithmetic operations | 3.885 ms | 0.212 ms | 512 KiB | 60.75 MiB | 4.669 × 10⁻⁷ |
| Smaller logical intermediate | 9.775 ms | 0.215 ms | 256 KiB | 60.94 MiB | 4.658 × 10⁻⁷ |

The smaller intermediate did not produce a lower process RSS in this
screen. Initialization, input preparation, planning and verification are
available separately in the JSON record. This CPU fixture has no device
transfer or explicit compilation phase.

```sh
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m scripts.tensor_contraction_study --home "$store" --path compute
OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 python -m scripts.tensor_contraction_study --home "$store" --path memory
```

The Einsum Benchmark contraction cases and verified PosteriorDB artifacts
have yet to be selected and pinned. The installed project environment lacks
MCX/PMCX, a PosteriorDB-compatible Stan or PyMC installation, and Blender.
The RTX was passively observed suspended. The initial result records
therefore cover the local slab and synthetic tensor controls. The MCX,
PosteriorDB, Cycles and 100-task comparisons were still open after the
initial controls.

## RTX resume and first 100-task scientific portfolio

The RTX 4060 was passively observed active before qualifying work. The
initial observation showed 7,856 MiB free and no CUDA compute process.
The portfolio deducted 2,048 MiB from that preflight value. The sustained
trace separately models a resident workload leaving 1 GiB available.
There was no deliberate eviction or device wake.

| Measured fixture | Local result | Validation |
| --- | --- | --- |
| E5, 16 passages of 477–499 tokens | 6.528 s CPU and 4.487 s CUDA in one paired run | Maximum component difference 5.38 × 10⁻⁸ |
| JAX 4096 matrix FP32, 64 iterations, JAX/jaxlib 0.11.1 | 21.743 s CPU and 14.997 s RTX through verified release. Synchronized work totaled 17.387 s and 0.986 s, respectively. | Same input digest, zero error at 17 reference cells, both owned processes released |
| Published Einsum instance `qc_maxcut_n28_r3_p3` | 1.811 s median for the FLOP-oriented path and 0.298 s for the smaller-intermediate path, five kernel repeats per path | Complex64 relative residuals 2.32 × 10⁻⁶ and 3.80 × 10⁻⁶ against Complex128. Both sums matched the published result within 7.19 × 10⁻¹² relative error. |
| PosteriorDB `radon_mn-radon_pooled` | Four independent chains of 5,000 direct conditional draws from a model-specific numerical marginal | Measured posterior means (1.36250, −0.58655, 0.79091), reference means (1.36277, −0.58704, 0.79098), max split R-hat 1.00003. The intervals met the predeclared comparison. |
| Classroom, 320 × 180, frame 1, 4 spp | 1.856 s CPU, 1.360 s CUDA and 2.487 s OptiX, through PNG write. Sampled renderer VRAM peaked at 618 MiB CUDA and 590 MiB OptiX. | Same scene and camera. Normalized RGB RMSE against the matching CPU frame was 0.01666 for CUDA and 0.01617 for OptiX. Both GPU contexts were confirmed released. |
| Classroom, 640 × 360, 64 spp | 58.258 s CPU, near the lower edge of the S band. Peak process RSS 793 MiB. | Actual PNG from the same scene, camera and seed. Larger-band schedules are projections. |

The Einsum instance was obtained through ranged reads of the official
552 MB archive. Its SHA-256 is
`78dafff81d0a6ed54c4f7c35c9f678a45f784aa86aa41fdd3aae62573072e3a3`.
The pinned instance accepts only the NumPy array constructors required by
its file. Candidate paths that exceeded the local memory or operation bounds
were screened out. [Einsum Benchmark dataset](https://zenodo.org/records/11477304)

The pooled radon model, data and reference draws use PosteriorDB commit
`91027f9cdd13b7e76283fec3f2898f59d4b83ec4`. Its conditional Gaussian and
numerically integrated scale marginal give independent draws with no
Markov-chain warm-up. Divergence diagnostics do not apply to this sampler.
The posterior report includes the reference intervals and four downsampled
traces for each parameter. [Pinned PosteriorDB](https://github.com/stan-dev/posteriordb/tree/91027f9cdd13b7e76283fec3f2898f59d4b83ec4)

Classroom uses the CC0 scene distributed by Blender and the verified
portable Blender 4.5.3 archive. The project extracted the archive locally.
The standard Open Data launcher score remains pending.
[Classroom scene and licence](https://www.blender.org/download/demo-files/)

The two PMCX 0.7.1 attempts timed out before returning cube60 fluence.
PMCX 0.8.1 was downloaded and verified in the project directory. Its
bounded passive admission window ended with the GPU suspended. The
slab result remains a separate CPU control. A cube60 measurement and
calibration are still unavailable.

### Portfolio replay and result access

`scripts.scientific_portfolio` generates 25 tasks for each of the four
scientific families. Four arrival traces share the same 100 IDs, versions,
parameters and seeds across nine strategy configurations. The variants
cover CPU, CPU and RTX, individual simulated T4/TPU resources, fixed and
automatic placement. The replay records unsupported adapters, competing
requests, deadlines, cancellation, single-device headroom and the last
simulated release. The simulated scheduling result is separate from the
measured calibration embedded for each workload family. The 10–14 GiB
working sets were evaluated in simulation.

| Trace | Automatic scheduled completions / 100 | Best other strategy | Common subset elapsed, automatic / baseline |
| --- | ---: | --- | --- |
| Regular | 56 | CPU + RTX, 56 | 173.068 s / 173.068 s across 56 IDs |
| Sparse | 48 | CPU, 48 | 353.432 s / 353.432 s across 48 IDs |
| Burst | 53 | CPU + RTX, 52 | 100.463 s / 97.068 s across 50 IDs |
| Sustained | 45 | CPU + RTX, 47 | 69.618 s / 81.305 s across 42 IDs |

Every configuration reconciles all 100 tasks. None produced 100 validated
scientific results, so full makespan is absent. Simulated release timing is
available separately. CUDA benefits the measured E5, JAX and Classroom
cases locally. CPU remains suitable for the direct radon sampler.
The replay supports keeping latency routing local. Real interference with
a resident model, M–XL bands and comparable qualified provider timings
still need evidence.

```sh
export PYTHONPATH=src HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
store=benchmark-results/scientific-20261219
python -m scripts.posterior_study --fixtures "$store/research-dependencies/posteriordb-radon"
OPENBLAS_NUM_THREADS=4 python -m scripts.einsum_public_study --fixture "$store/research-dependencies/qc_maxcut_n28_r3_p3.pkl" --strategy memory
python -m scripts.scientific_portfolio --store "$store" --rtx-free-mib 5808 --host-available-mib 17612 --record --csv "$store/replay.csv"
python -m model_pool_mcp.cli --home "$store" compute-dashboard --port 8890
```

In the dashboard use **Execution Analytics → Benchmark Results →
Scientific portfolios** and choose a trace and strategy. Select a task to
inspect its inputs, expected validation, placement exclusions and the tagged
measured calibration for its family. The PNG preview and Bayesian traces
are read-only views of bounded data in the existing SQLite ledger. Two
dashboard instances read the same stored portfolio and reproduced the JSON
and CSV exports. The generated benchmark files and portable dependencies
are project-local and stay outside Git. Their owner is the scientific
research study. Review the portable artefacts after 14 days. The source
commit and stored receipts are the recovery reference.

Public execution uses local resources. Issue #18 remains open for external
measurements, cost and availability evidence, and workload-specific
provider review. [Issue #18](https://github.com/PedroMglo/Model-Pool-MCP-/issues/18)

## Longer local runs and portfolio phase accounting

### Measured results

The fixed-frame Classroom study uses Blender Cycles 4.5.3, the same
CC0 scene, `renderCam`, frame 1, seed 18, four CPU render threads and
adaptive sampling and denoising disabled. Times include PNG write.
Peak process RSS includes the renderer and its scene data.

| Band | Image | Spp | Frame time | Peak process RSS | Samples per pixel per minute |
| --- | --- | ---: | ---: | ---: | ---: |
| M | 1280 × 720 | 128 | 436.051 s | 1,160,900 KiB | 17.613 |
| L | 2048 × 1152 | 128 | 954.403 s | 1,799,160 KiB | 8.047 |
| XL | 2816 × 1584 | 128 | 1,880.544 s | 2,890,352 KiB | 4.084 |

The PNGs were checked for their expected dimensions, RGB variation and
receipt digests. Both use the same scene checksum, camera, frame, seed
and quality settings. The M render overlapped the bounded PMCX retry.
The L and XL renders started together on the same host, pinned to
distinct physical core groups (0–3 and 4–7, respectively).

| Receipt | PNG SHA-256 |
| --- | --- |
| `classroom-cpu-1280-128.json` | `5dbb9df16f433a8be8ccb52582b3ca832d123cbd9832ad834b6db2896bf24d01` |
| `classroom-L-cpu-2048-128.json` | `d10c690837d3a49e697fa9e21a271d8f4bc066e7db6f30c5020b4a3548b649e9` |
| `classroom-XL-cpu-2816-128.json` | `ee24a6c5e9f31457a5fd745ac220779b588b0f0fdd4cfc47163db76c87a23fd4` |

The official Open Data launcher 3.3.0 with Blender 4.5.0 and benchmark
script 3.1.2 scored **25.0473 samples/minute** for the Classroom CPU
scene. It measured 13 samples in 31.141 s and reported 648.57 MB of device
memory for the render. This is the single-scene score from
`classroom-open-data-cpu.json`. The benchmark ran from the verified
local cache without submission. The RTX was suspended at the admission
check for the official GPU run and that score is unavailable. The fixed
scene CPU, CUDA and OptiX image comparison above is separate.
[Blender Open Data](https://opendata.blender.org/about/)

The launcher archive SHA-256 is
`a15e062179e7bf5cd20d58081f3c84cf87d56df3f596ffb0a11383638139324a`.
The launcher's output records these official checksums.

| Artifact | SHA-256 |
| --- | --- |
| Launcher 3.3.0 | `c52cd088936d7cd8fac9b72f0d14055744e5d4ddd40f85ba299892350c494515` |
| Benchmark script 3.1.2 | `2881a9f160a24ccd4282e43b861bd727e33562a4a230401343b590d10e890272` |
| Open Data Classroom scene | `936f0a528f03eba291c67ea87743a0ebde58938fb87471b262721b89b46b875d` |
| Official Blender 4.5.0 | `1188b95cc12321c770b631939f7c25a096910b6f884a990bf9c0f62d52b38aec` |

The small CPU classifier took **4.476 s isolated** and **5.889 s** with
an owned E5 CUDA session active, a 1.412 s increase (31.6%) in one pair.
The 36 E5 batches ran in 5.290 s, with 5.208 s overlapping the classifier.
The data and prediction digests agreed. The check during the burst found
6,713 MiB free and the CUDA context was confirmed released. This was one
pair with the concurrent condition first. Its free-memory sample is a
point observation. `e5-resident-interference-pair.json` holds the phases
and validation.

PMCX 0.8.1 enumerated the local RTX 4060 and started the one-million-photon
`cube60` case. The bounded worker timed out after 25 s without returning
a fluence field. Its exit and context release were confirmed. The trace
is `pmcx-v081/gpuinfo-and-cube60.log` and the separate CPU slab control
remains available as a measured result. The portfolio leaves `cube60`
unsupported without a usable calibration. [MCX upstream](https://github.com/fangq/mcx)

Run the bounded resident test only when the RTX is already active. The
Open Data command below expects the official launcher and its cached
scene and Blender package in the project store.

```sh
store="$PWD/benchmark-results/scientific-20261219"
deps="$store/research-dependencies"
blender="$deps/blender-4.5.3-linux-x64/blender"
scene="$deps/classroom/classroom.blend"
timeout -k 5s 30m taskset -c 0-3 "$blender" -b "$scene" --python-exit-code 1 \
  --python scripts/cycles_classroom_study.py -- --backend cpu --width 2048 \
  --samples 128 --output "$store/classroom-L-repeat.png"
timeout -k 5s 60m taskset -c 4-7 "$blender" -b "$scene" --python-exit-code 1 \
  --python scripts/cycles_classroom_study.py -- --backend cpu --width 2816 \
  --samples 128 --output "$store/classroom-XL-repeat.png"
PYTHONPATH=src python -m scripts.resident_interference_study --store "$store" \
  --output "$store/e5-resident-interference-repeat.json"
XDG_CACHE_HOME="$deps/open-data-cache" XDG_CONFIG_HOME="$deps/open-data-config" \
  XDG_DATA_HOME="$deps/open-data-data" \
  "$deps/open-data-cli/benchmark-launcher-cli" benchmark classroom \
  --blender-version 4.5.0 --device-type CPU --json
```

### Offline comparison and provider decision

The v2 portfolio uses the same manifest and arrival trace for every
strategy. It fits the CPU rendering estimate to the measured XS and M
renders. The timing model has a fixed component and a per-pixel-sample
component. The larger CPU runs belong to the measured calibration
table. Their timings include concurrent work on the same host.
The automatic simulation evaluates ready batching and Modal retention
through the existing lease policy. The forecast sees only arrivals
already observed at the decision time. Queue, setup, staging, active
compute, validation, teardown and idle time are reported by resource.
Allocated time excludes the queue. The simulated cost per scheduled
Modal result uses the configured rate. Cost per validated result is
unavailable because the replay creates no scientific output.

| Trace | Automatic scheduled / 100 | Baseline scheduled / 100 | Shared task IDs | Shared elapsed, automatic / baseline | Shared p95, automatic / baseline |
| --- | ---: | --- | ---: | --- | --- |
| Regular | 56 | CPU only, 55 | 55 | 173.068 s / 176.647 s | 14.777 s / 20.739 s |
| Sparse | 48 | CPU only, 48 | 48 | 353.432 s / 353.432 s | 14.777 s / 14.777 s |
| Burst | 53 | CPU + RTX, 50 | 49 | 98.500 s / 104.245 s | 14.903 s / 28.554 s |
| Sustained | 44 | CPU + RTX, 47 | 42 | 69.618 s / 108.188 s | 46.764 s / 78.225 s |

The baseline is selected by scheduled completions in each trace. The
matched columns use its intersection with the automatic schedule. The
automatic strategy matched the sparse baseline with no warm holds and
scheduled fewer sustained tasks despite faster results on the shared
subset. Across the 36 combinations, all 3,600 logical task entries
reconcile. Modeled lease expiry, uncovered credit and prohibited idle
violations were zero. Full validated makespan is unavailable.

The local exports are `portfolio-v2-calibrated.json` and
`portfolio-v2-calibrated.csv`. The dashboard exposes the calibrated
study under **Execution Analytics → Benchmark Results → Scientific
portfolios**. Select a rendering task for the CPU preview and M–XL
measurements, or a Bayesian task for the measured traces. A fresh seed-18
CPU slab run reproduced 368,546 transmitted photons out of 1,000,000.
Its estimate was 0.368546 and its 95% Wilson interval was
[0.367601, 0.369492], against the analytical reference 0.367879441.
Two dashboard instances reproduced the same exports and convergence
plot. The full offline suite passed all 128 tests with installed
weights enabled.

Reproduce the v2 replay from the same artifacts with
`PYTHONPATH=src python -m scripts.scientific_portfolio --store "$store" --rtx-free-mib 5808 --host-available-mib 17612 --record`.

Under the regular cold-path assumptions for the tensor fixture, Modal
has 7.515 s of modeled overhead to result versus 0.175 s on CPU. With the
assumed T4 compute time of 45% of CPU compute, equal response time occurs
at about 13.35 s of CPU compute. The modeled 20% gain starts at about
21.07 s. These estimates assume both slots are available, exclude
teardown and have no claim on observed p95. The small classifier, local
E5 and local JAX results continue to support the qualified local routes.
The direct radon sampler stays on CPU, and Cycles and `cube60` have no
validated provider path in this portfolio.

The modeled oversized tensor cases suggest a capacity experiment for
a single T4 while an independent workload runs locally. The declared
10–14 GiB footprint and T4 timing ratios are scenario inputs. The
published fixtures have yet to demonstrate that actual working set,
provider headroom or a bounded request through confirmed release. A
capacity pilot needs a fixed validated shape, a deadline, and a covered
cost ceiling before owner review. The separate latency criterion
requires at least 20 clean matched samples and a 20% p95 improvement
against the best eligible baseline. The current issue milestone
allows only offline provider evaluation.
[Issue #18 scientific milestone](https://github.com/PedroMglo/Model-Pool-MCP-/issues/18#issuecomment-7875853218)

## Supervised Modal T4 capacity pilot

The owner approved a live measurement of the heavy synthetic tensor
fixture. The pilot used one ephemeral Modal Starter Sandbox, one T4,
one CPU core, 4 GiB host RAM, a 180 s lifetime, a 60 s execution limit
and a USD 0.10 credit reservation. The workspace showed USD 30.00 of
credits and a USD 0.00 net spend limit before submission. The previously
verified PyTorch image digest was reused. The Sandbox had no mounted
volume and blocked outbound traffic.

The fixed fixture ran eight FP32 products over a batch of 54 pairs of
4096 × 4096 matrices. Seed 18 generated synthetic inputs. PyTorch reused
the same preallocated output buffer. The matrices and result occupy
10.125 GiB across three buffers. The T4 admission check required a
further 2 GiB free before allocation. The initial free-memory reading
was 14.473 GiB on a device with 14.576 GiB reported in total. A 14 GiB
working set would have failed that guard on this device.

| Metric | Measurement |
| --- | ---: |
| Peak live PyTorch tensors | 10.133 GiB |
| Peak PyTorch allocator reservation | 10.146 GiB |
| CUDA events, eight products | 12.405 s |
| Median CUDA event per batched product | 1.556 s |
| Approximate FP32 throughput from CUDA events | 4.786 TFLOP/s |
| Initialization | 3.935 s |
| Input staging, including generation and CPU checks | 20.585 s |
| Host-to-device copies, within staging | 1.313 s |
| Verification of the final result | 0.054 s |
| Provider execution call | 39.323 s |
| Allocation request to observed assignment | 0.967 s |
| Teardown and independent release verification | 1.503 s |
| Request to confirmed release | 43.077 s |
| Metered cost for the exact Sandbox tag | USD 0.00619425, covered by credits |

PyTorch was 2.14.1+cu130 with CUDA 13.0 and NumPy 2.5.3. The final result
matched all 918 independently calculated reference cells exactly.
The host validated both input and output-sample SHA-256 digests, and
the smaller CPU control checked the same implementation. The full
working set exceeds the local RTX 4060's physical memory, so there is no
local GPU timing for this shape. This one allocation establishes
feasibility on the observed Modal T4. Request p95 and cross-provider
timings remain unavailable.

The fixture is `scripts/t4_capacity_fixture.py`. The supervised entry
point is `scripts.modal_t4_pilot.run_capacity`, using the existing
workspace credit gate and receipt store. The local copies are
`benchmark-results/scientific-20261219/cloud-capacity-20261220/modal-t4-capacity.json`
and `modal-t4-capacity-billing.json` in the same directory. The private
Execution Analytics receipt keeps the measured phases and exact release
status. The temporary Modal credential was revoked and a fresh
authentication attempt confirmed the revocation.
[Modal Sandbox pricing and cost attribution](https://modal.com/docs/guide/sandbox-resources)

The Colab entry point `scripts.colab_t4_pilot.run_capacity` shares the
same checked payload and local reference. The initial `cloud-platform`
credential was insufficient for the protected Colab tools. After the
owner approved `colaboratory`, the temporary credential and a fresh
eligible Free T4 specification passed preflight. The approved quota
project had billing disabled before and after the pilot.
[Colab runtime authorization](https://developers.google.com/colab/api/reference/rest/v1beta/runtimes/create)

### Matched live T4 capacity comparison

Colab ran one ephemeral Free T4 on the identical 54 × 4096 × 4096 FP32
fixture and eight repetitions. Both providers used PyTorch 2.14.1+cu130
and CUDA 13.0. NumPy was 2.4.6 in Colab and 2.5.3 in Modal. Both input
and sampled-output fingerprints matched across providers. All 918
sampled cells matched the local reference exactly on both runs.

| Metric | Modal Starter T4 | Colab Free T4 |
| --- | ---: | ---: |
| Peak live tensors | 10.133 GiB | 10.133 GiB |
| Peak PyTorch allocator reservation | 10.146 GiB | 10.146 GiB |
| Free device memory before the workload | 14.473 GiB | 14.461 GiB |
| CUDA events, eight products | 12.405 s | 12.692 s |
| Median CUDA event per batched product | 1.556 s | 1.581 s |
| Input staging, including host generation | 20.585 s | 23.839 s |
| Provider preflight to allocation request | 1.261 s | 19.195 s |
| Allocation request to observed assignment | 0.967 s | 5.674 s |
| Provider execution call | 39.323 s | 41.889 s |
| Teardown and independent release verification | 1.503 s | 1.345 s |
| Request to confirmed release | 43.077 s | 68.822 s |
| Metering | USD 0.00619425, covered | Billing disabled, quota use unavailable |

The Colab GPU took 0.287 s more across the eight products. The request
through verified release took 25.745 s longer in the Colab observation,
including 17.933 s more in preflight. Each provider contributed one
allocation. These observations establish capacity on both T4s. A
provider latency distribution requires further matched requests.

Both receipts show confirmed release and were independently read back
through the local dashboard. The pilot's isolated local OAuth credential
was removed after release. The Colab copy is
`benchmark-results/scientific-20261219/cloud-capacity-20261220/colab-t4-capacity.json`.
