# Auto routing promotion criteria

Freeze the cases, expected routes and source assertions before comparing the
candidate with `local-chat` (the same model). Compare independently with the
native MCP tool. Run the actual OpenCode CLI and installed backend locally.
Unit and transport fixtures cover protocol guarantees and do not count as model
evidence.

| Gate | Required result |
| --- | --- |
| Routing | Every labeled request follows the expected specialized, LLM or combined route, including ordinary chat and resumed tool history. |
| Verified fields | Every supported answer returns the expected literal value and source locator. Similar field names cannot substitute for the requested field. |
| Missing and contradictory fields | All cases return explicit insufficiency or conflict. No value is presented as verified. |
| Evidence and synthesis | Every rendered citation resolves to the returned source revision and excerpt. Synthesis is extractive. Unsupported output must never become a cited fact. |
| Comparative quality | Auto supplies correct verified answers more often than the identical explicit model on the fixed source-dependent cohort, with no increase in unsupported answers. Report both counts, including abstentions and formatting errors. |
| Tool and resource control | No LLM call on specialized auto or native MCP. One declared OpenCode source call per recognized turn. Preserve explicit tool choices and ordinary tool flow. Shared admission and resource failures remain enforced. |
| Routing overhead | Report internal routing p95 by route from the shared dispatcher, and HTTP/CLI elapsed time separately. Internal routing p95 below 5 ms on the fixed corpus. |

The corpus covers chat, source retrieval, exact fields in files, numeric
specialists, role-labeled dates, absent and conflicting material, and
truncated and resumed history. The benchmark must report whatever remains
outside the corpus, including unmarked natural-language requests and the
scope of any real RAG used. Recommending auto refers to this supported
contract. Stable explicit IDs and independent MCP remain available.

## Reproduction

The [fixture manifest](fixtures/auto-routing/cases.json) fixes the questions
and expected routes before scoring. The Apollo fields are a normalized
transcription of the release and planned launch dates. The conflicting
schedule and estimate are controlled fixtures. The original source was also
tested as a scoped PDF query. [NASA Apollo 11 Press Kit](https://science.nasa.gov/wp-content/uploads/2023/09/Apollo_11.pdf)

Run `python benchmarks/auto_routing.py` from an isolated OpenCode project
that uses the local configuration described in [Inference](../docs/inference.md).
Set `--cases` to this repository's fixture directory if running from
elsewhere. The default CLI launchers are `opencode` and `model-pool`.
A launcher for a network namespace can be passed explicitly. The launcher
running OpenCode and the grant command must use the same local registry.
The tool is invoked through OpenCode rather than through the inference
server. Use `--metrics-log` with `MODEL_POOL_METRICS=1` on an isolated
listener to validate the observed routes and measure internal routing
overhead. The runner returns a failing exit status for a failed auto case.

## Local results, 23 December 2026

OpenCode 2.6.7 and the installed Qwen3 8B, revision
`500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`,
ran through the local listener. The CLI ran in a network namespace with
loopback and access to the listener only. The same Qwen and the same agent
configuration served both aliases. A contention-affected explicit synthesis
run was repeated after the competing test ended.

| Corpus class | auto | Explicit local-chat |
| --- | --- | --- |
| Ordinary chat | Correct, LLM path | Correct, LLM path |
| Python inspection | Correct, explicit AST capability | Correct description from the LLM |
| Three exact fields | 3/3 exact values with source revision and offsets | 0/3 exact values with matching citations |
| Two missing fields and one conflict | 3/3 withheld, with conflict distinguished from absence | No verified answer and no conflict diagnosis |
| Retrieval and extractive synthesis | 2/2 with source revision and excerpt offsets | Correct launch date in the retrieval answer. The synthesis retry returned no verified excerpt. |
| Source grant absent | Clarification without execution | The LLM asked for the source |

All 11 auto cases followed the expected route and completed. Every recognized
turn with grants made one OpenCode MCP call. The nine specialized cases made
zero LLM calls. The extractive case made one LLM call after retrieval.
Internal specialized routing p95 was **0.754 ms** across 17 HTTP requests.
The single ordinary LLM and combined routing decisions took **0.068 ms** and
**0.420 ms**. End-to-end CLI time was **1.26–1.57 s** for verified fields and
other source lookups, and **4.67 s** for extractive synthesis.

The native MCP server returned the correct launch value offline, with zero
generative calls. OpenCode with a 4096-token client limit returned the verified
launch date, then resumed the session and returned the separate press release
date. The permission-denied profile exposed no source tool and the router
asked for clarification. A continuation with the active source history
removed is checked in the inference regression suite.

The original NASA PDF test recovered a dated extract with page 6 and the
original file revision. The standard chat environment lacked PDFium and
returned `dependency_missing`. Reusing the existing local document
environment allowed the same tool call to succeed. This separates a reader
dependency failure from a retrieval result. The cited PDF revision was
`fcb1ae7a88e5251559dde0b7d51ec71f06795cf78f64491aa9594fdf9ca89334`.

During a real LLM reservation, competing specialized and combined executions
returned HTTP 429. A clarification that required no execution still returned
normally. With the model demonstrably resident at 5908 MiB of VRAM, the
existing admission policy returned `resource_budget` for another LLM
request. Native Python inspection remained available. The typed combined
API also returned the independently checked KPLIB optima 20 995 and 19 836
with operation provenance. [KPLIB](https://github.com/likr/kplib/tree/master/00Uncorrelated/n00050/R01000)

This supports the example auto profile for the tested contract. The corpus
does not qualify unrestricted RAG, arbitrary answers over unmarked prompts
or inference with the tested GPU configuration held resident.
