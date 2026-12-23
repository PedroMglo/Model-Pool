# Model Pool MCP

Standalone, local-first intelligence service for applications and AI agents. Consumers request **capabilities**, not model names. The service resolves specialized providers behind a stable MCP/CLI contract. This is not a new LLM router, chatbot, knowledge store, or inference engine.

**Status: experimental full profile (0.2.1)** — software and MCP protocol smoke tests can run without model weights; the original three models passed local smoke tests; SQL, exact linear systems, selection optimization and simple forecasting also passed initial local tests; other new providers and broader hardware/quality qualification are pending. Python 3.11–3.13 on Linux, CPU-first. No changes to Coucou or Tesy.

## Quick start (Fedora / Linux)

Install Python and uv using your normal package management. From a terminal:

```bash
git clone https://github.com/PedroMglo/Model-Pool-MCP-.git
cd Model-Pool-MCP-
uv venv --python 3.12
uv pip install --python .venv/bin/python '.[onnx,install]'
.venv/bin/model-pool status
.venv/bin/model-pool install core
.venv/bin/model-pool status
.venv/bin/model-pool run < examples/verify.json
.venv/bin/model-pool run < examples/compose.json
```

Installation intentionally downloads only three selected ONNX graphs and associated files; approximately 1.4 GB of graph weights alone, plus tokenizer/config files, temporary files and dependencies. Install selectively to save disk (e.g. `model-pool install nli-minilm`). Local artifacts live under `~/.local/share/model-pool-mcp/models`, not in Git. Each download resolves and records the exact source SHA. For reproducing an installation use `model-pool install nli-minilm --revision FULL_SHA`. Do not delete or replace local weights during inference. Upgrades and publisher-signed integrity policy are future work. Run `model-pool verify nli-minilm` to compare files against the local SHA-256 manifest (integrity, not authenticity).

The install command requires internet and trusts official catalog publishers. It honors the existing Hugging Face login or HF_TOKEN; anonymous public downloads remain possible. It checks all required paths at the resolved revision before downloading large weights. Running install again skips complete installations. It downloads no pickle files or repository Python. Inference uses only local files, CPU Execution Provider, no cloud API, no model download. Do not treat untrusted local model directories as safe.

Without models you can still run a Python AST analysis:
```bash
echo '{"capabilities":["inspect_python"],"inputs":{"code":"def hello(): pass"}}' | .venv/bin/model-pool run
```

## Full experimental profile

Run `bash scripts/setup.sh /existing/model/store full` to install all optional engines and artifacts (see [full profile](docs/full-profile.md)). On Fedora the document profile needs the Tesseract executable (`sudo dnf install tesseract` if absent). The weights for Portuguese and English are managed by the catalog, not by the system package. To use the current default location, simply run `bash scripts/setup.sh`. Select an already-mounted SSD and an existing directory; alternatively set MODEL_POOL_HOME.

For a repository/package update **without any model downloads**, run `bash scripts/setup.sh --dependencies-only /existing/model/store full` (omit the path to use the default store). The same dependency-space preflight applies. Use `model-pool doctor` for installed dependency versions, and `model-pool --debug run` or `model-pool --debug file ...` for opt-in local stderr diagnostics. Debug logs can contain input contents or local paths; use synthetic fixtures and review before sharing. They are never exposed via MCP. See [full profile troubleshooting](docs/full-profile.md#troubleshooting-021).


`model-pool --home /existing/model/store plan full` checks the actual SSD free space against pending artifact sizes at immutable revisions, with staging reserve. `install full` repeats the check before any weight download and skips valid existing installations. The new providers are experimental; see the full profile for concrete examples and limitations.

## MCP

Launch `.venv/bin/model-pool-mcp` as a stdio MCP subprocess. This is a JSON-RPC server, not an interactive chat terminal: the client launches it, initializes the protocol and sends JSON-RPC requests. An empty line is invalid JSON; press Ctrl+C to exit a manually started server. To validate the actual handshake, run `.venv/bin/python -m unittest discover -s tests -p test_mcp.py -v`. See [client config example](examples/mcp-client.json); replace the absolute path and adapt it to your client schema. No public socket, no server-side access to Drive, source repos, arbitrary files or shell. The caller supplies authorized text, code or evidence.

| Tool | Purpose |
| --- | --- |
| capabilities | Discover models, status and available functions |
| analyze | Prompt + typed inputs, or explicit list of capabilities; bounded deterministic intent planning |
| verify_claim | Evaluate entailment or contradiction relative to supplied evidence |
| classify | Zero-shot classification with caller-provided labels |
| embed | Versioned E5 normalized representations, query or passage |
| rerank | Relevance ordering of supplied passages |
| inspect_python | AST syntax, imports and symbols; never executes code |

`analyze` does not interpret arbitrary prompts like a chat LLM; unknown intent or missing fields returns an explicit error. Multiple matching capabilities execute sequentially against supplied inputs, not an autonomous agent. If no rule matches, the new experimental NLI planner may classify the prompt among input-compatible capabilities; it abstains on low or marginal scores. The model pool selects providers without a consumer model override.

## HPC MCP for cloud GPUs

HPC MCP runs on a CPU-only VPS and delegates approved GPU jobs to Google Colab
or Modal. It records allocation, task state and release in `~/.local/share/hpc-mcp`.
From a client installed on the VPS, configure a separate stdio MCP server with
this absolute command and an empty argument list:

```text
/home/pmglo/.local/opt/hpc-mcp/bin/hpc-mcp
```

For a client on your PC, use `ssh` as the stdio command with these arguments:

```text
-T -F /home/pmglo/Projects/contabo-vps-base/private/ssh_config pedrolabs-prd ~/.local/opt/hpc-mcp/bin/hpc-mcp
```

Start with `hpc_capabilities`. Send `hpc_run` a UUIDv4, a reviewed workload such
as `t4-classifier-v1`, and a provider (`google-colab` or `modal`). Read progress
or the final result with `hpc_status` and the same UUID. For batches, use
`hpc_batch_submit`, `hpc_batch_step` and `hpc_batch_status`. Enable
`auto_failover` on a step to retry with another provider approved in the batch.
See [HPC tools, credentials and recovery](docs/hpc-mcp.md).

### Open the VPS dashboard on your PC

```bash
ssh -NT -o ExitOnForwardFailure=yes \
  -F ~/Projects/contabo-vps-base/private/ssh_config \
  -L 127.0.0.1:8890:127.0.0.1:8890 pedrolabs-prd
```

Keep the SSH session open and go to [the HPC dashboard](http://127.0.0.1:8890/).
The dashboard uses the VPS task history and identifies estimated balances.
Colab refreshes access automatically. Modal Starter requires a current billing
observation to admit new allocations. The [operator guide](docs/hpc-mcp.md#usage-and-limits)
documents the observation and the balance calculation.

### Deploy a version to the VPS

Use the signed Git revision you want to deploy. This command prepares a
single-job runner on `pedrolabs-prd` and pushes a deployment tag to
`PedroMglo/Model-Pool`. The [GitHub Actions workflow](.github/workflows/hpc-vps.yml)
then performs the deployment on the VPS:

```bash
bash scripts/run_hpc_actions_deploy.sh \
  ~/Projects/contabo-vps-base/private/ssh_config pedrolabs-prd HEAD
```

The operator needs GitHub repository administration access to register the
runner and permission to push the deployment tag. For a public repository,
require approval for workflow runs from all external contributors before
starting the runner. The same runner accepts one job and deregisters afterward.
Review the result in [GitHub Actions](https://github.com/PedroMglo/Model-Pool/actions/workflows/hpc-vps.yml).

Each run uses files from the tagged commit, checks the archive on the VPS and
installs the pinned dependencies into the release's Python 3.13 environment.
It activates the release, restarts the dashboard user service and checks the
MCP handshake and dashboard. A failed activation restores the previous release.
To roll back to an earlier deployable revision, rerun the same command with its
commit SHA. The VPS retains the task database and private provider credentials
outside each release.

On a new VPS, prepare Python 3.13 with `venv`, a persistent systemd user manager,
and the private SSH dashboard permission. On `pedrolabs-prd`, the host
configuration is versioned in [sysworkspace](https://github.com/PedroMglo/sysworkspace).
Use [the environment example](deploy/hpc/providers.env.example) for the private
`~/.local/share/hpc-mcp/private/providers.env` file. Keep its credentials and
configuration at mode `0600`. Enable live dispatch after reviewing the provider
credentials and spending limits.

## Resource policy
Default CPU-only, one isolated operation at a time per MODEL_POOL_HOME, one process per capability. The operating system releases worker memory at exit. Model selection checks estimated peak memory and available host RAM; estimates are **not measured limits** or a guarantee against OOM (other processes, cgroups and download overhead can change availability). Each operation has a timeout. No automatic fallback across incompatible embedding representations.

| Environment variable | Default |
| --- | --- |
| MODEL_POOL_HOME | ~/.local/share/model-pool-mcp |
| MODEL_POOL_MAX_ESTIMATED_MIB | 6000 |
| MODEL_POOL_RESERVE_MIB | 2048 |
| MODEL_POOL_THREADS | 2 |
| MODEL_POOL_TIMEOUT_SECONDS | 60 per core operation, 180 for documents/NER/audio |

Inputs are bounded and models reject sequences over 512 tokens rather than silently truncating. NLI and reranking scores are not calibrated truth probabilities. Embedding representation identity includes model revision; rebuild indexes if identity changes.

## Compute observability

Use `model-pool compute-report` for the private local ledger and `model-pool compute-dashboard` for the optional read-only loopback dashboard. See [compute resource intelligence](docs/compute-intelligence.md) for measurements and the status of external compute research.

## Development

```bash
uv venv --python 3.12
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m unittest discover -s tests -v
```

Core tests use no model weights or network. Install extras are optional. See [architecture](docs/architecture.md), [catalog](docs/models.md), [roadmap](docs/roadmap.md) and [local acceptance](docs/local-validation.md).
