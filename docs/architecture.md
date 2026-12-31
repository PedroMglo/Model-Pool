# Model-Pool architecture

```mermaid
flowchart TD
  Client[OpenCode or other chat client] --> API[Optional loopback inference API]
  Client --> MCP[MCP Pool over stdio]
  Other[Existing consumers] --> MCP
  CLI[Existing CLI] --> Core[Shared planner and dispatcher]
  MCP --> Core
  API --> Core
  Core --> Admission[Shared home-level reservation and resource policy]
  Core --> S[Specialized CPU workers]
  Core --> L[LLM Pool attach-only provider adapter]
  Catalog[Existing specialist catalog and artifact manifests] --> S
  Providers[Operator's local LLM declarations] --> L
  L --> Runtime[Installed loopback runtime]
```

[ADR 0001](adr/0001-independent-pools.md) records the decision and the migration boundary. [Inference API](inference.md) gives the operator contract and OpenCode setup. [Roadmap](roadmap.md) tracks the order of work.

The [Model Pool and HPC roadmap](https://github.com/PedroMglo/Model-Pool/issues/42)
keeps specialist resolution, host admission and external capacity as separate
decisions. A specialist decision pins its model and representation. Fedora
and Contabo use independent host policies. HPC owns provider eligibility,
account budgets, lifecycle and the ledger. The HPC and Model Pool release
paths remain independent. Future workload placement is explicit and opt-in
after qualification. Knowledge consumers can use the local path on its own.

## Request flow

1. The CLI and MCP adapters validate the existing typed request. The HTTP adapter accepts a text Chat Completions request, with optional typed specialized context for a fresh `auto` request.
2. The router selects a plan with a reason. An explicit specialized request goes straight to the existing required-input rules. The legacy prompt path retains deterministic multilingual rules and typed abstention or clarification. The existing intent classifier remains an explicit specialist capability. An explicit chat model passes through. The optional `auto` alias recognizes one complete read-only AST template and otherwise uses its configured model.
3. Both pools acquire the same Linux advisory reservation. Specialized model resolution uses the existing catalog, installed-revision manifests, and CPU-first policy. Administrative provisioning shares the reservation and retains the SSD preflight. The LLM adapter checks read-only availability and resource admission before asking the runtime for inference.
4. The router runs up to four explicitly typed specialist operations in order. A combined plan supplies their structured results and provenance to a single LLM invocation after every specialist step succeeds. A specialist failure terminates the plan. OpenCode invokes its own tools through MCP and retains control of conversations, permissions, and repository edits.
5. The SDK and CLI retain their original responses. HTTP returns an OpenAI-style completion or stream with correlation and route headers. Combined responses carry specialist provenance. Packet contents are transient.

## Execution and resources

- MCP uses the CPU and keeps the existing worker isolation, timeouts, input limits, artifact allowlist, and embedding representation IDs. A worker is an isolated subprocess, with memory released on exit. The subprocess is not a security sandbox.
- Each process uses the same canonical `MODEL_POOL_HOME` and `execution.lock` for reservation. The shared slot admits one model plan across processes, including active streams and administrative operations. HTTP fails fast on contention. The existing operator-controlled specialist wait/queue and bounded opt-in native slot retain their behavior. A combined plan reserves the shared slot once around the specialist graph and completion. The router rejects parallel combined plans while external resource exclusivity is unverifiable.
- Resource admission uses configured peak estimates, sampled available system and cgroup RAM, and a host RAM reserve. A declared GPU budget is checked separately against free device VRAM. Ollama residency measurements describe its allocations, with resident RAM credited against the declared peak. Aggregate Ollama VRAM is reported without crediting it to a particular device. An unknown GPU reading rejects a GPU-budgeted request.
- An attached runtime owns load, residency, eviction, and cancellation on its side of the connection. Model-Pool forwards cancellation by closing the upstream connection and waits for its own worker to exit before releasing a reservation. Direct traffic to that runtime and unrelated host workloads remain outside the reservation. OpenAI-compatible endpoints may omit residency, version, or load metrics.
- `MODEL_POOL_METRICS=1` emits metadata-only timing and resource observations on stderr. Route, reservation, and execution timings are distinct; runtime headers and the first streaming chunk add transport-stage observations. [Validation evidence](issue-22-validation.md) records p50/p95 distributions and the real host observations.

## Shared request path

See the [engine contract and evaluation](engine.md) for graph construction, request-local evidence, adaptive checks, grants and replay. Both transports use the same dispatcher. The typed envelope and presentation options determine the response format.

`AskRequest` validates the envelope. Only a local CLI call can provide a path. `references.selected` validates and keeps the file descriptor alive during execution. `decisions.decide` masks quoted text, scopes exclusions and constructs the allowed goals. `daily.Run` shares page, video and ranking results within the request. Native operations have bounded input sizes. Expensive engines and external parsers run under the supervised worker with offline flags. See [daily use](daily.md).

## Advanced API

Request: prompt, optional capabilities, language, typed inputs. Result: schema_version, status, operations containing capability, provenance, elapsed_ms and result; otherwise error code/message. Pydantic forbids extra request fields. The generic tool does not invent evidence or translate user inputs. Consumers pass snippets and own their access policies.

## Source layout

| Code | Responsibility |
| --- | --- |
| `router.py`, `decisions.py`, `planner.py`, `daily.py` | One pool dispatcher and the existing specialist intent rules, graph and execution |
| `resources.py`, `admission.py`, `policy.py` | Shared host memory samples and reservations, specialist queue and profiles |
| `service.py`, `catalog.py`, `worker.py`, existing adapters | MCP Pool execution and provisioning |
| `llm_pool.py` | LLM declarations, local runtime health and attach-only inference |
| `cli.py`, `server.py`, `inference_api.py` | Legacy CLI, MCP stdio and optional HTTP |
