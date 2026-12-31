# HPC MCP

HPC MCP is a separate stdio process for clients that delegate GPU workloads.
Its versioned tool contract is independent of the Model Pool MCP. The default
deployment is a trusted caller launching the process from this checkout on the
same host. It can run on a CPU-only VPS.

## Launch

With the project's Python environment installed, use the checkout as the working
directory and launch `.venv/bin/python -m scripts.hpc_mcp`. An MCP client
can apply the same command, arguments and working directory to its stdio
transport. Start with `hpc_capabilities` to validate the connection without
credentials. The live providers are disabled by default.

## Tools

| Tool | Contract |
| --- | --- |
| `hpc_capabilities` | Returns the contract version, supported workloads and local provider configuration. A configured provider still needs fresh admission evidence. |
| `hpc_run` | Takes a caller-generated UUIDv4, a reviewed workload name and an optional provider. The default is `google-colab`. Returns a structured job result after the attempt. |
| `hpc_status` | Reads the retained job result by the same UUID without a provider call. |
| `hpc_batch_submit` | Saves ordered vector chunks and the list of providers authorized to receive them. A repeated submission must match the saved plan. |
| `hpc_batch_step` | Runs one unfinished chunk. An explicit `retry=true` can resume it on the original provider or another provider approved in the batch plan. |
| `hpc_batch_status` | Reads completed chunks, current attempts and unresolved assignments from a separate client or process. |
| `hpc_batches` | Lists durable batch IDs after a caller or service restart. |
| `hpc_reconcile` | Checks the exact GPU assignment for a job. Pass `release=true` to request release and verify the outcome. |
| `hpc_usage_report` | Reports the recorded GPU time, unresolved releases, account checks and provider-native quota data. |
| `hpc_refresh_limits` | Updates the checked Colab eligibility or the Kaggle quota using already configured credentials. |

`t4-classifier-v1` and `t4-matrix-capacity-v1` generate synthetic inputs.
The capacity workload prepares a local NumPy reference before requesting a GPU.
`t4-vector-similarity-v1` takes `batch.vectors`, a set of 2 to 32 L2-normalized
vectors with the same width of 2 to 64 components. It returns the cosine
similarity matrix after comparing it with a CPU reference. Only numeric vectors
are sent to the provider. Retries must use the same vector batch and job ID.
Provider credentials, account settings and caller files stay on the HPC host.

`e5-near-limit-passages-v1` runs the existing fixed synthetic E5 Small
embedding probe on Colab Free T4. Submit it with `hpc_run` and your UUIDv4
without a `batch`. The HPC host needs the pinned E5 CPU snapshot and parity
runtime described by the fixture. The HPC deployment lock supplies the
CPU packages. The probe verifies the existing snapshot in
`MODEL_POOL_HOME` (default `~/.local/share/model-pool-mcp`). Colab also
needs the matching CUDA runtime and Python packages. The probe checks
those versions before downloading the model artifacts. The existing
dispatch applies eligibility and local hour gates, checks the remote
representation against the CPU reference and verifies release before
returning the measurement. Check
`hpc_capabilities` for availability on the deployed version. Only fixture
data goes to Colab. The job reports timing and parity metadata.

On the CPU coordinator, `python -m scripts.hpc_mcp e5-cpu-reference`
uses the installed snapshot and the same reference that gates dispatch.
It prints input and parity digests, token counts, setup and embedding times,
throughput and worker RSS. It loads no provider credentials and sends no
request. Run it on Contabo for a matched CPU baseline. A Fedora observation
only describes the developer workstation.

The T4 probe checks that the pinned GPU ONNX Runtime can load its native
dependencies before fetching model artifacts. A successful receipt can include
process peak RSS and three whole-device VRAM observations taken before model
acquisition, after session setup and after inference. These are point
observations, so transient VRAM allocations between samples can be missed.

An operator can set `HPC_E5_COLAB_BOOTSTRAP=1` for one candidate process
when the reviewed Colab image lacks the pinned Python wheels. The bootstrap
accepts Linux x86_64 and CPython 3.12 or 3.13, verifies the fixed wheel hashes
and installs into a private temporary directory. It uses the hosted CUDA 13
libraries, verifies that the provider can load them and measures the
bootstrap time in the job receipt. It leaves the hosted Python environment
and the Contabo installation untouched. An ineligible account or an
exhausted budget still blocks the existing runner before allocation.
Known bootstrap failures are recorded by phase without saving raw provider
output. The bootstrap and memory observations extend the existing attempt
details. The core receipt remains readable by the previously deployed HPC
while the candidate is tested against its ledger.

Use the same job ID after a timeout. Matching requests read the existing
receipt, including during allocation. A request that reuses the ID with a
different workload, provider or account is refused. Allow at least 330 seconds
for the run RPC, or query `hpc_status` before deciding how to continue.
`completed` requires verified resource release. A job that needs recovery
returns `reconciliation-required` and further allocations in that account
scope are blocked by the existing ledger.

`receipt_duration_ms` covers the recorded provider attempt through release.
The client can measure full RPC latency including credentials and local
reference preparation. Computation remains separately reported in the workload
measurement.

The existing placement simulation can exclude a local candidate with a
declared host-memory requirement when a fresh host observation shows that
the working set does not fit. In that case a slower eligible external
resource may be selected for capacity. The same account, visibility,
quota, price, latency and release checks still apply to the external
candidate. Production dispatch keeps using the existing workload allowlist
and provider admission.

## Restart and provider handoff

For video sampling, decode frames on the HPC host and submit bounded groups of
normalized descriptors as chunks. The private ledger saves the descriptors,
the client batch ID and each dispatch ID before any allocation. The inference
result for each validated chunk is saved with its own attempt receipt. The
next step skips chunks that already completed.

Poll `hpc_batch_status` from a separate client while a step is running. An
attempt with confirmed release and a failed outcome becomes retryable. If a
process disappears while allocation or release is unconfirmed, the batch
reports `reconciliation-required` and the exact job UUID. The original
provider is blocked for that chunk until recovery. With explicit retry on
another provider already approved in the plan, the pending chunk can be
recomputed while the original assignment remains listed for reconciliation.
The batch then reports `completed-with-recovery-pending` until all earlier
assignments are reconciled.
An active worker beyond its recorded deadline is shown as `overdue`.
The checkpoint is the completed chunk. Progress inside a lost GPU process
cannot be recovered from GPU memory.

Set `auto_failover=true` on a step to try the next provider authorized in the
batch plan after a definitive capacity or credit refusal with no allocation,
or an interruption or timeout whose GPU release has been confirmed.
The attempt history retains both providers and the reason for the transfer.
If the worker stops after recording that refusal, a new step with
`auto_failover=true` resumes with an approved provider not yet tried on
the chunk. Allow up to 630 seconds for a step that can try two providers.
Unconfirmed allocations are handled through reconciliation or an explicit
retry to a different authorized provider.

## Usage and limits

`hpc_usage_report` distinguishes allocation wall time observed by HPC from
measured computation time and the provider's entitlement. The confirmed
allocation totals cover only HPC's recorded, released T4 jobs. Outstanding
allocations are listed separately. A truncated time window omits totals.

With the same `HPC_HOME` used for dispatch, these commands read the existing
ledger from the HPC checkout:

```sh
.venv/bin/python -m scripts.hpc_mcp usage --provider google-colab --days 7
.venv/bin/python -m scripts.hpc_mcp usage --provider modal --days 7
.venv/bin/python -m scripts.hpc_mcp batch-status BATCH_UUID
.venv/bin/python -m scripts.hpc_mcp dashboard --port 8890
```

Open `http://127.0.0.1:8890/` for the GPU dashboard. It shows a circular
balance chart per account, recorded GPU usage over seven days and the last
30 days of task launches. Each row has an expandable task ID, the provider,
the start time, the allocated GPU time and the state. The chart labels
estimates, missing observations and expired balances. Use `refresh-limits --provider google-colab`
or `refresh-limits --provider kaggle` for a fresh read without allocating a GPU.

- **Colab Free** exposes subscription and T4 eligibility checks. Official
  personal remaining GPU hours are unknown. An eligible T4 can still be
  refused at allocation. [Colab runtime quotas](https://developers.google.com/colab/api/reference/rest/v1beta/runtimes/create)
- **Modal Starter** uses a fresh workspace billing observation and deducts
  outstanding HPC reservations. The admission balance is in USD cents. The
  public billing export API is available for Team and Enterprise.
  [Modal billing](https://modal.com/docs/guide/billing)
- **Kaggle** reports GPU and TPU hours separately when its quota tool returns
  the authenticated values. Set `HPC_KAGGLE_ACCOUNT` and `KAGGLE_API_TOKEN`
  for the read-only refresh. Missing or expired evidence leaves balances
  unknown. [Kaggle MCP](https://www.kaggle.com/docs/mcp)

For Modal Starter, use `record-modal-usage --workspace WORKSPACE` with the
cycle dates and monetary values just observed in that workspace dashboard.
Select the account alias with `--account` when recording for a configured
profile. The command requires the workspace to match the selected alias and
accepts integer USD cents. The dispatch gate accepts the same workspace and
an observation less than 15 minutes old. Record a fresh observation after
upgrading from a release that recorded balances without workspace identity.
The previous release can still read the ledger.

### Local estimates

The Colab account report uses a **30-hour rolling seven-day HPC budget** by
default. Set `HPC_COLAB_BUDGET_HOURS` to change this local operating limit.
The estimate deducts the ledger interval from allocation request through
confirmed release and reserves time for an open attempt. Earlier activity
outside this ledger is outside the estimate. Colab's official limit remains
unknown and can cause a refusal before the local budget is exhausted.

For Modal, the report shows the documented **30 USD monthly Starter credit**.
It projects the last workspace balance using recorded T4 lease time and
open reservations. The equivalent hours use the estimated full T4, CPU and
memory rate for this workload. Actual charges and the admission check remain
in USD. Kaggle's documented **30 hours per week** is a reference that can
change with demand. Its account quota needs an authenticated observation.
[Colab limits](https://research.google.com/colaboratory/faq.html) · [Modal pricing](https://modal.com/pricing) · [Kaggle GPU quota](https://www.kaggle.com/docs/efficient-gpu-usage)

### Account scope

On submission, the batch records one approved account alias per provider.
Setting `accounts` explicitly allows an operator-managed profile to be
selected. A later change of the default account does not redirect an existing
batch to that account.

Set `HPC_ACCOUNT_PROFILES` to a mode-0600 JSON file keyed by the 32-character
account aliases. Each value has `provider`, `project_or_workspace` and
`credentials_file`. The latter points to a mode-0600 Google authorized-user
JSON file or a Modal JSON file containing `token_id` and `token_secret`.
The Modal client authenticates explicitly with the selected profile and checks
the workspace before allocation. Use a stable alias for each provider account.

Automatic handoff selects another authorized provider when its admission checks
pass. Colab prohibits using multiple accounts to work around access or resource
restrictions, so this service does not rotate Colab accounts to recover quota.
Use Free Colab for workloads permitted by its usage rules. A dedicated VPS
worker pool requires a provider and plan that allow that usage.
[Colab usage rules](https://research.google.com/colaboratory/faq.html)

## Operator settings

Set `HPC_HOME` to a persistent, existing directory for this HPC instance. If
omitted, the dedicated default is `~/.local/share/hpc-mcp`. All processes that
should share the job and allocation history must use the same directory.
Use `HPC_ENABLE_CLOUD=1` to allow live dispatch.

- **Colab** uses its official remote MCP. Set `HPC_COLAB_ACCOUNT` to a stable
  32-character lowercase hexadecimal account alias and
  `HPC_COLAB_BILLING_DISABLED_PROJECT` to the approved project with the Colab
  API enabled and billing disabled. The runner checks the account's Free plan
  and exact T4 eligibility on every attempt. A billing-disabled project is an
  operator prerequisite. [Official Colab MCP](https://developers.google.com/colab/api/reference/mcp)
- **Colab credentials** can be a private Google authorized-user credentials
  file set via `HPC_COLAB_CREDENTIALS`. Install `google-auth[requests]` in the
  HPC environment. After initial consent for `cloud-platform` and
  `colaboratory`, HPC obtains short-lived access tokens with the refresh grant
  without further interaction. The same grant can reconcile an allocation
  after an access-token renewal. Store the file with mode `0600`. If Google
  revokes the grant or it expires, the operator must renew consent. Google's
  testing mode for external OAuth apps can limit refresh grants to seven days.
  `HPC_COLAB_ACCESS_TOKEN` is suitable for supervised short-lived tests.
  [Google OAuth token expiration](https://developers.google.com/identity/protocols/oauth2#expiration)
- **Modal** uses the official Python SDK with its workspace credentials. Install
  `modal` in the HPC environment and set `HPC_MODAL_ACCOUNT` and
  `HPC_MODAL_WORKSPACE`. Before starting, the existing gate requires a fresh
  Starter billing observation, available credits and a zero net-spend limit.
  For unattended use, provision credentials with at least 30 days of validity
  under the workspace's token policy. `modal token new --expires-in 30d`
  issues a member token during a one-time operator approval. Modal also supports
  service user tokens. Schedule rotation before the selected token expires.
  [Modal token CLI](https://modal.com/docs/cli/latest/token) · [Modal service users](https://modal.com/docs/guide/service-users)

Set `MODEL_POOL_HOME` to the same directory as `HPC_HOME` when running the
existing operator `model-pool compute-report` and `model-pool compute-reconcile`
commands against these receipts. The reconcile CLI uses the job UUID without
hyphens. Keep the process under a dedicated operational identity and treat the
ledger and provider configuration as private.

See [HPC operational readiness](issue-45-readiness.md) for the candidate
policy, account evidence, compatibility and release gates.
