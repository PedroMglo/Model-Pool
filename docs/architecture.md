# Architecture and decisions

## Boundaries

```mermaid
flowchart TD
  A[Consumer: CLI, Coucou later, other app] --> B[Stdio MCP or CLI]
  B --> C[Versioned request validation]
  C --> D[Bounded intent planner]
  D --> E[Capability resolver]
  F[Local catalog and installed revision] --> E
  G[CPU memory admission policy] --> E
  E --> H[Isolated worker]
  H --> I[ONNX Runtime CPU]
  H --> J[Python AST]
  H --> K[Structured results and provenance]
  K --> A
```

- MCP is a transport; the service owns capability resolution and execution.
- The caller may choose a capability, never weights or engine. In v0.1 deterministic multilingual intent patterns are deliberately limited; no LLM decides which model to load. Unknown intents abstain. Composed requests are bounded and sequential; stop on first failure by default. See [composition semantics](operations.md).
- The catalog is shipped with the package. Model entries are not production-qualified until benchmarked; explicit local installation admits experimental providers for testing. Model revision, source and engine accompany outputs. No silent substitution for an embedding representation.
- Core and visual embeddings use ONNX CPU. Torch is confined to the NER and document extras. Loopback generation is confined to separate experiments. No other project is a runtime dependency.
- No arbitrary local file reads, external URLs, remote code or dynamic plugins from consumers. The admin CLI resolves approved catalog sources and downloads exact artifact paths; serving is offline and local stdio. Trusted local operator/model artifacts are the trust boundary.
- Execution isolation is subprocess lifetime, not a sandbox. Linux advisory lock coordinates pool calls sharing the same home; no hard memory limit or cross-application scheduler. Workers share a request deadline and retain their individual timeouts. Parent-side parsing has separate size limits. No persistence of requests; use caution with logs of third-party packages.

## Shared request path

See the [engine contract and evaluation](engine.md) for graph construction, request-local evidence, adaptive checks, grants and replay. Both transports use the same dispatcher. The typed envelope and presentation options determine the response format.

`AskRequest` validates the envelope. Only a local CLI call can provide a path. `references.selected` validates and keeps the file descriptor alive during execution. `decisions.decide` masks quoted text, scopes exclusions and constructs the allowed goals. `daily.Run` shares page, video and ranking results within the request. Native operations have bounded input sizes. Expensive engines and external parsers run under the supervised worker with offline flags. See [daily use](daily.md).

## Advanced API

Request: prompt, optional capabilities, language, typed inputs. Result: schema_version, status, operations containing capability, provenance, elapsed_ms and result; otherwise error code/message. Pydantic forbids extra request fields. The generic tool does not invent evidence or translate user inputs. Consumers pass snippets and own their access policies.

## Directory structure

`src/model_pool_mcp/`: contracts, catalog/provisioning, planning, service, worker, adapters, transports.
`tests/`: no-download unit and live stdio protocol tests.
`examples/`: request/client fixtures.
`docs/`: decisions, catalog, roadmap and local acceptance.
