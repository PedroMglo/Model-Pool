# Model Pool MCP

Standalone, local-first intelligence service for applications and AI agents. Consumers request **capabilities**, not model names. The service resolves specialized providers behind a stable MCP/CLI contract. This is not a new LLM router, chatbot, knowledge store, or inference engine.

**Experimental profile 0.3.0** for Python 3.11–3.13 on Linux. See the [local evaluation](docs/evaluation.md) for measured results and failed cases. The full catalog contains twelve artifacts. Optional local Ollama synthesis stays disabled unless both the operator and the caller opt in.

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

`analyze` does not interpret arbitrary prompts like a chat LLM; unknown intent or missing fields returns an explicit error. Matching capabilities execute sequentially. A claim accompanied by a query and passages can use a reranker to select evidence. If no rule matches, the new experimental NLI planner may classify the prompt among input-compatible capabilities; it abstains on low or marginal scores. The model pool selects providers without a consumer model override.

## Additional operations

```bash
.venv/bin/model-pool run < examples/extended/evidence.json
.venv/bin/model-pool run < examples/extended/bayesian.json
.venv/bin/model-pool file analyze_video film.mp4 --query "yellow background" --seconds 60
.venv/bin/model-pool file embed_image photo.jpg --query "an astronaut"
.venv/bin/model-pool file detect_objects photo.jpg
```

For an existing full 0.2.1 store, run `bash scripts/setup.sh` to refresh the project environment and add the two vision models. The `vision` profile alone supports CLIP and YOLOS. Use `full` for video with OCR and speech. FFmpeg CLI and espeak-ng are needed only to generate benchmark fixtures. Video decoding uses PyAV.

The [operation contract](docs/operations.md) describes selection, evidence provenance, partial failures, file limits, Bayesian rates, seasonal forecasting and local assistance.

## Resource policy
Default CPU-only, one isolated operation at a time per MODEL_POOL_HOME, one process per capability. The operating system releases worker memory at exit. Admission checks estimated peak memory, host RAM and visible cgroup v2 limits. A watchdog samples process-tree RSS and remaining headroom every 80 ms. The worker group is killed on timeout or detected excess. These estimates are **not measured limits** or a guarantee against OOM (other processes, cgroups and download overhead can change availability). Each operation has a timeout. No automatic fallback across incompatible embedding representations.

| Environment variable | Default |
| --- | --- |
| MODEL_POOL_HOME | ~/.local/share/model-pool-mcp |
| MODEL_POOL_MAX_ESTIMATED_MIB | 6000 |
| MODEL_POOL_RESERVE_MIB | 2048 |
| MODEL_POOL_THREADS | 2 |
| MODEL_POOL_TIMEOUT_SECONDS | 60 per core operation, 180 for documents/NER/audio, video 60 + twice the requested seconds capped at 600 |

Inputs are bounded and models reject sequences over 512 tokens rather than silently truncating. NLI and reranking scores are not calibrated truth probabilities. Embedding representation identity includes model revision; rebuild indexes if identity changes.

## Development

```bash
uv venv --python 3.12
uv pip install --python .venv/bin/python -e .
.venv/bin/python -m unittest discover -s tests -v
```

Core tests use no model weights or network. Install extras are optional. See [architecture](docs/architecture.md), [catalog](docs/models.md), [roadmap](docs/roadmap.md) and [local acceptance](docs/local-validation.md).
