# ADR 0009 · Verified source turns in OpenCode

**Decision** · Issue #24.

Classify the last user turn with the existing inference router. A reserved
Python inspection template delegates to the existing AST capability. A source
turn identifies one to four granted sources and a bounded question. For those
turns the router can construct exactly one call to the operator's configured
`ask_sources_v1` tool. All other conversation and explicit model selections
use the usual model path.

The router emits a standard tool call only when the client advertises its
configured tool and allows automatic tool choice. OpenCode owns policy,
execution and continuation. The server binds the return to the current
question, tool, call arguments and ID. Missing or mismatched tool history
requires clarification. A denied or failed call yields insufficiency.
Model-generated JSON in ordinary assistant text remains text.

The tool verifies a literal field by reading complete native text projections
with the selected label and exact value. Scan the selected scope before
limiting citations. Withhold an answer for incomplete coverage, absence or
conflicting values. A projected value proves what was written in the
selected view of the file. Source revisions identify those bytes and offsets
identify the excerpt in its native text view.

General retrieval produces cited excerpts for review. In extractive synthesis
the local LLM selects excerpt IDs. The server renders the corresponding source
text and provenance. If selection is unusable, it returns the retrieved excerpts.
The same route never renders a free-form LLM assertion as a verified answer.
The client receives standard SSE only after this check. Earlier conversation
remains in the upstream synthesis request. The active source tool exchange is
projected into bounded cited data.

The MCP process keeps the existing grant registry and admission policy. The
inference listener never opens a file from a source turn. A direct tool-call
frame and a validated receipt require no model admission. The native execution
and optional LLM synthesis acquire the shared resource slot in their own phases.
Independent MCP, explicit model IDs and the typed combined API remain usable.

Prefer a bounded contract with verifiable evidence over a classifier that
would guess capabilities, workspace paths or tool permissions. Requests
outside the grammar retain existing routing. This includes unrestricted RAG
searches and work that depends on inference rather than a literal field.

[Verification criteria](../../benchmarks/auto-routing.md) ·
[OpenCode configuration](../inference.md)
