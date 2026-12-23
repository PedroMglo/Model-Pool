# Optional local inference

The base install continues to provide `model-pool`, `model-pool-mcp`, and the `model_pool_mcp` import. Install the optional HTTP extra in the **project** environment and attach to an existing local runtime. The example uses an operator-chosen model label.

```sh
uv pip install --python .venv/bin/python '.[inference]'
cp examples/inference.json ./inference.local.json
# Set runtime_model to an already installed Ollama tag. Review the endpoint and RAM/VRAM estimates.
.venv/bin/model-pool serve-inference --config ./inference.local.json
curl --noproxy '*' http://127.0.0.1:8765/v1/models
curl --noproxy '*' http://127.0.0.1:8765/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"local-chat","messages":[{"role":"user","content":"Reply with OK."}],"max_tokens":24}'
```

Use the same `MODEL_POOL_HOME` for stdio, CLI and HTTP, or omit it in all three to use the original default. Configuration is read at listener startup. Point `runtime: "ollama"` at its HTTP origin, for example `http://127.0.0.1:11434`. The adapter uses `/api/tags` and `/api/ps` to check installed models and residency, and the runtime's `/v1/chat/completions` for inference. Registered Ollama models must appear in the local installed inventory. A different existing compatible server can use `runtime: "openai"`; set `discovery: false` if it lacks `/v1/models` and explicitly map the deployed model ID. That model's reachability is checked on completion. [Ollama compatibility and inventory](https://docs.ollama.com/api/openai-compatibility)

| Configuration | Meaning |
| --- | --- |
| `id`, `runtime_model`, `endpoint` | Stable client-visible name, exact runtime model name, loopback HTTP origin with an explicit port |
| `capabilities` | `chat` and the applicable subset of `coding`, `reasoning`, `tools`, `streaming` |
| `ram_mib`, `vram_mib`, `gpu` | Operator estimates of peak RAM/VRAM, including context and scratch, and the NVIDIA device index for VRAM admission |
| `context_tokens`, `output_tokens` | Backend context size for client configuration and a server-enforced output cap/default. The application forwards the supplied conversation and uses the runtime's tokenizer. |
| `timeout_seconds` | Global request deadline and optional tighter per-model runtime deadline |
| `auto_model` | Stable registered model behind the optional `auto` alias |
| `auto_source_tool` | Optional exact name of the OpenCode-exposed `ask_sources_v1` function, including its MCP server prefix |

Have the runtime enforce its local-only policy and configure OpenCode's context limits to match it. The listener binds to `127.0.0.1`, rejects browser-origin requests, and uses no upstream proxy, credentials, redirects, or cloud fallback. It is intended for trusted clients on the same host. Backend health and generation can fail independently of MCP.

## OpenCode

Copy [the OpenCode v2 example](../examples/opencode.json) into the project configuration and fill in the absolute MCP executable path and matching stable ID. Register the optional HTTP provider under `providers` and the existing stdio command under `mcp.servers`. OpenCode v1 uses `provider.<name>.npm: "@ai-sdk/openai-compatible"`, `provider.<name>.options.baseURL`, and places the local MCP server directly under `mcp`. Original Airflow and other MCP consumers can continue to use [the existing client example](../examples/mcp-client.json). [OpenCode provider configuration](https://opencode.ai/docs/providers/) · [OpenCode MCP servers](https://opencode.ai/docs/mcp-servers/) · [OpenCode v1 providers](https://opencode.ai/docs/v1/providers/)

Use the provider's stable ID throughout a session when you want to pin an
explicit model. Ordinary `auto` questions use the same configured local
model. OpenCode still controls its tools and permissions.

### Verified source turns

Set `auto_source_tool` in the inference configuration to the exact exposed
name of the existing MCP `ask_sources_v1` tool. The example uses
`model-pool_ask_sources_v1`. Set `codemode: false` on that OpenCode MCP
server to expose its native tools. The inference server proposes the matching
tool call and OpenCode applies the usual permission check.

Create a short-lived source grant with `model-pool grant /absolute/file`.
The local OpenCode session using `model-pool/auto` accepts the following forms.

- `Sources <grant>: What is the exact value of "Earliest planned launch date"?`
- `Fontes <grant>: Qual é o valor literal de "Preço estimado"?`
- `Sources <grant>#p6: Find when the Apollo 11 spacecraft was scheduled for launch.`
- `Sources <grant>: Summarize evidence for the planned Apollo 11 launch date.`

Separate up to four grants with spaces. A PDF grant can end in `#p2` or
`#p2-4` to select pages. PDF reading uses the existing optional PDFium
dependency in the environment that launches MCP. For a literal answer, the
selected native text must contain a complete line such as `Preço estimado: 44,50 EUR`. The
label is case-sensitive. Identical values can have several citations.
Missing, incomplete and conflicting coverage give insufficiency or conflict.
Revoke grants with `model-pool revoke <grant>` when finished. Keep grant
tokens within the authorized local client.

For general questions, the result contains relevant excerpts for review.
Extractive synthesis calls the LLM once to select excerpts, then renders only
the cited source text. The application preserves revision and source-view
offsets. Those citations establish what the file says within the selected
region. Arbitrary natural-language requests and wider RAG discovery retain
the normal OpenCode tool flow.

For specialized Python inspection in a streaming OpenCode session, use
`Model-Pool: Inspect Python syntax and symbols:` followed by a newline and
one fenced Python block. Ordinary instructions, tools and conversation stay
on their existing path outside the reserved forms.

Configure `"model": "model-pool/auto"` at the root of `opencode.json` for new
sessions after reviewing the deployment's benchmark. Revert that setting
to `model-pool/local-chat` to pin the same local model for new sessions.
Existing sessions retain their chosen ID. Remove `auto_source_tool` to
disable verified source turns on the listener.
[OpenCode model defaults](https://opencode.ai/docs/models/#defaults) ·
[OpenCode MCP servers](https://opencode.ai/docs/mcp-servers/) ·
[Routing benchmark](../benchmarks/auto-routing.md)

## Chat Completions subset

- `GET /v1/models` lists configured, locally available IDs and the optional alias. With discovery disabled, a configured generic ID is advertised as declared. Completion reports backend unavailability independently.
- `POST /v1/chat/completions` supports text messages and text content parts, normal JSON completions, SSE with `[DONE]`, tool declarations, tool-call deltas, assistant tool-call history and continuation messages when the configured backend supports them. Documented generation controls are `temperature`, `top_p`, `seed`, `stop`, `max_tokens` (or `max_completion_tokens`), `reasoning_effort`, `frequency_penalty`, `presence_penalty`, `n: 1` and streaming `include_usage`. Other endpoint families, multimodal inputs, and undeclared tool or reasoning features return errors rather than synthesized output.
- The client selects a stable string ID or the optional `auto` alias. A single user message with the exact prefix `Inspect Python syntax and symbols:`, a newline and one fenced `python` block can receive a structured AST result directly if there are no other messages, tools, generation controls or streaming. Other `auto` calls use the configured model and preserve history. Explicit selections always take the model path.
- A fresh `auto` request can carry an explicit `model_pool.specialized` object with the existing typed `capabilities`, `language`, and `inputs`. Up to four operations run in order, and their structured results and provenance are appended as a separate user data message for one completion. This extension uses one user message, inline inputs and a complete specialist plan. It rejects tools, stored file grants, previews and partial execution. Normal OpenCode sessions use the two interfaces independently.
- Errors use an OpenAI-style envelope. A failure after SSE headers produces an error event without a success marker. Disconnects cancel the dispatcher. It closes the runtime HTTP request and kills any Model-Pool worker that is still running. The external runtime owns when its work and allocations end.
- Response headers `X-Request-ID`, `X-Model-Pool-Route`, `X-Model-Pool-Reason`, and, for LLM calls, provider ID and observed revision describe the choice. A combined completion includes a `model_pool.operations` provenance extension in the JSON body or first streaming chunk. `MODEL_POOL_METRICS=1` enables metadata-only diagnostic timing on stderr.

For a combined request, submit a body such as:

```json
{
  "model": "auto",
  "messages": [{"role": "user", "content": "Summarize the observed Python symbols."}],
  "model_pool": {
    "specialized": {
      "capabilities": ["inspect_python"],
      "inputs": {"code": "def hello(): pass"}
    }
  }
}
```

## Migration and rollback

GitHub renamed the original repository to `PedroMglo/Model-Pool`; its history, issues, and pull requests carry forward. Update bookmarks and explicit clone URLs. In an existing clone, the reviewed remote is:

```sh
git remote set-url origin https://github.com/PedroMglo/Model-Pool.git
```

Local checkout names, executable paths, package name `model-pool-mcp`, import path, environment variables, and `~/.local/share/model-pool-mcp` are supported compatibility names. Upgrades leave installed models, manifests, revisions and data in place. Frozen reproducible profiles still identify the exact previously approved source and dependency set. Use that checkout to replay an old fingerprint and issue a new freeze through the existing approval workflow when adopting changed software. Leave their paths in existing client configurations. Any future retirement of a compatibility name needs a documented transition and a replacement.

Stop only the optional `serve-inference` process and remove its provider entry from the OpenCode config to disable inference. The stdio entry can remain. To roll back the code, revert the release change or use the earlier package with the same model store. The GitHub repository name and local runtime are independent of this rollback.
