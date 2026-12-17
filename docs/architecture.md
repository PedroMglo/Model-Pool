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
- The caller may choose a capability, never weights or engine. In v0.1 deterministic multilingual intent patterns are deliberately limited; no LLM decides which model to load. Unknown intents abstain. Composed requests are bounded and sequential; stop on first failure, no partial success claimed.
- The catalog is shipped with the package. Model entries are not production-qualified until benchmarked; explicit local installation admits experimental providers for testing. Model revision, source and engine accompany outputs. No silent substitution for an embedding representation.
- Use prebuilt ONNX graphs through ONNX Runtime CPU with native tokenizers; no Torch dependency for MVP. PyTorch, GLiNER, scikit-learn, Docling, OCR, existing Ollama/Tesy/vLLM interfaces are later candidates, not implemented providers. Existing LLM routing and runtimes remain untouched.
- No arbitrary local file reads, external URLs, remote code or dynamic plugins from consumers. The admin CLI resolves approved catalog sources and downloads exact artifact paths; serving is offline and local stdio. Trusted local operator/model artifacts are the trust boundary.
- Execution isolation is subprocess lifetime, not a sandbox. Linux advisory lock coordinates pool calls sharing the same home; no hard memory limit or cross-application scheduler. Timeout is per step, not a guaranteed end-to-end deadline. No persistence of requests; use caution with logs of third-party packages.

## API

Request: prompt, optional capabilities, language, typed inputs. Result: schema_version, status, operations containing capability, provenance, elapsed_ms and result; otherwise error code/message. Pydantic forbids extra request fields. The generic tool does not invent evidence or translate user inputs. Consumers pass snippets and own their access policies.

## Directory structure

`src/model_pool_mcp/`: contracts, catalog/provisioning, planning, service, worker, adapters, transports.
`tests/`: no-download unit and live stdio protocol tests.
`examples/`: request/client fixtures.
`docs/`: decisions, catalog, roadmap and local acceptance.
