# Model-Pool

Run specialized analysis on local CPU through a command line or an MCP client. Ask in Portuguese or English, or send a typed request. The service plans the work, selects available providers and returns results with evidence. Applications keep control of files, permissions and what happens next.

The **MCP Pool** keeps the existing typed stdio and CLI workflows. The optional **LLM Pool** connects OpenCode and other local clients to already installed chat runtimes through the same dispatcher and resource policy. [Architecture](docs/architecture.md) · [Inference setup](docs/inference.md) · [Issue #22 gate](https://github.com/PedroMglo/Model-Pool/issues/22)

**Experimental 0.5.1** · Linux · Python 3.11–3.13 · 40 operations in 10 families · 15 MCP tools

[Quick start](#quick-start) · [Capability reference](#capability-reference) · [MCP integration](#mcp-integration) · [File access](#file-access) · [Optional models](#optional-models) · [Validation](#validation-and-development) · [Guia em português](docs/capacidades.md)

## Quick start

From a fresh checkout with Python and uv available, install the package in a project environment. This first workflow needs no model weights. Package installation can require network access. Inference uses local resources and never installs dependencies or weights.

```bash
git clone https://github.com/PedroMglo/Model-Pool.git
cd Model-Pool
uv venv --python 3.12
uv pip install --python .venv/bin/python .
. .venv/bin/activate
model-pool status
model-pool doctor
```

**Will demand exceed capacity?** The [sample request](examples/extended/capacity.json) supplies 20 observations, a four-step cycle, a four-step forecast horizon and a capacity of 80. Run both commands against the same input.

```bash
model-pool preview < examples/extended/capacity.json
model-pool analyze < examples/extended/capacity.json
```

1. Inspect `planning.graph` in the preview. It lists the work without running inference.
2. Check `status` in the analysis. For this example it should be `ok`. The current forecast is **57, 71, 66, 81**, so `result.capacity_plan.exceeded_steps` is **[4]**. Steps start at one.
3. Inspect `result_evidence.capacity_plan` to see which evidence the plan used. The forecast is shared with the capacity check. The four operations need zero model loads and zero generative calls.

For a direct request, try either language. `--json` returns structured results. `--diagnostic` adds the plan and execution details. The other file examples below assume the indicated inputs and optional providers are available.

```bash
model-pool ask 'Que funções existem e onde aparece "resolve"?' --file src/model_pool_mcp/service.py --json
model-pool ask 'Count words' --file README.md --diagnostic
```

With the `math` extra installed, try `model-pool ask 'Resolve o sistema de equações 2x+y=7, x-y=2'`. See [daily use](docs/daily.md) for supported wording and [the engine guide](docs/engine.md) for policies, dependencies and result formats.

### One question across sources

The experimental `ask-sources` command accepts a question and up to four local
files. Try the first example without weights. With the optional specialists,
the second command combines a video with a document. The CLI grants access
for this request and revokes its grants on exit.

```bash
model-pool ask-sources 'Onde consulto o arquivo de fotografia?' --file examples/knowledge-sample.csv --strategy lexical
model-pool ask-sources 'Em que momento é indicada a porta de embarque e o que diz o manual?' --file percurso.mp4 --file manual.pdf --json
```

An MCP client calls [`ask_sources_v1`](docs/knowledge.md#questions-over-granted-sources)
with short-lived grants. The response includes source locations, ranked
excerpts, visual suggestions and gaps. Inspect `abstained` and each source's
coverage before using the evidence. No database or generative model is required.

With sources that each have a distinct role, try `--selection per_source`.
Use `--require 1 A17 --unique 1` to require one matching excerpt from the
first file. Repeat `--require` with the same number to bind a second literal to
that excerpt, or change the number to apply a different condition elsewhere.
See the [multi-source measurements](benchmarks/complex-report.md) and
[media and retrieval comparisons](benchmarks/generic-multimodal-report.md).

Review individual claims against the cited passages. On SciFact only
three of 35 citations flagged as contradictions matched the annotations.
Treat these flags as leads. For measured quantities, compare cited values
with matching subject, period, number format and units.

## Capability reference

Use the operation names in the `capabilities` array of a structured request. The inputs column shows the primary fields advertised by discovery. Fields belong inside `inputs` except for `file_ref` and `file_refs`, which belong at the top level. Supported files can replace inline content. A request using only references still supplies `"inputs": {}`.

This is the full development catalogue. Check `model-pool capabilities` on your installation for `contracts`, `families`, `models` and `engine_dependencies`. Each operation's `ready` list depends on local artifacts, dependencies and policy. Built-in operations can work without a catalogued model.

**Try every operation.** Use the linked JSON files in this table and the [verified count and search](examples/extended/text-recount.json) below. For the other requests see [text and numbers](examples/requests.md#text-and-numbers), [language and search](examples/requests.md#language-and-search) and [authorized files](examples/requests.md#authorized-files). The file templates use placeholders for grants. Replace them locally before previewing.

| Family | Operation | Primary inputs | What you get |
|---|---|---|---|
| vision | `analyze_video` | `file_b64`, `file_type` | Timed cuts and sampled frames, with optional OCR, object detection, visual search and speech. |
| vision | `media_info` | `file_b64`, `file_type` | Duration and stream metadata including codecs, audio sample rates and channels when available. [WAV evaluation](benchmarks/qualification-060.md#leitura-de-gravações-wav-com-pedidos-simultâneos). |
| vision | `detect_objects` | `file_b64`, `file_type` | COCO object labels, scores and normalized boxes from YOLOS. Missed detections are possible. |
| vision | `embed_image` | `file_b64`, `file_type` | CLIP image vector, representation ID and optional similarity to an English query. |
| vision | `embed_visual_query` | `query` | CLIP text query for the corresponding image space. |
| vision | `image_signature` | `file_b64`, `file_type` | Lightweight copy-search descriptor with its own representation ID. |
| acoustic | `embed_acoustic` | `file_b64`, `file_type` | Acoustic texture of a short sound or a bounded sequence of windows. Optional `acoustic_representation="encoder_mean"` requires complete five-second intervals. |
| speech | `detect_speech_activity` | `file_b64`, `file_type` | Timed voice activity intervals without speaker attribution. |
| documents | `read_sheet` | `file_b64`, `file_type` | Sparse XLSX cells, inert formula text, coordinates and continuation across sheets. |
| speech | `transcribe` | `file_b64`, `file_type` | Timed speech segments from the first audio stream. [Portuguese options](docs/pt-forecast-review.md). |
| documents | `analyze_document` | `file_b64`, `file_type` | Document layout, Markdown and tables. Review the reconstructed cells before reuse. |
| documents | `ocr` | `file_b64`, `file_type` | Text recognized in an image using Tesseract with local language data. |
| documents | `read_page` | `file_b64`, `file_type` | Text from a one-based PDF page, with conditional OCR for an empty text layer. |
| documents | `count_pages` | `file_b64`, `file_type` | PDF page count without reading every page's contents. |
| documents | `fields` | `text` | Labelled single-line fields and values. |
| documents | `invoice` | `text` | Labelled total, currency and arithmetic checks when supported. [Currency constraints](docs/engine.md#invoice-currency-constraint-in-the-development-build). |
| retrieval | `literal` | `text`, `query` | Case-sensitive matches, count and source positions. |
| retrieval | `semantic` | `query`, `passages` | Relevant passages from supplied candidates or supported documents. |
| retrieval | `embed` | `texts`, `embedding_role` | Normalized text vectors for a query or passage. E5 is the default. |
| retrieval | `rerank` | `query`, `passages` | Supplied candidates ranked for relevance to the query. |
| retrieval | `align` | `file_refs` | Suggested passage pairs and unmatched passages across two authorized sources. |
| language | `verify_claim` | `claim`, `evidence` | Support, contradiction or a neutral relation to the given evidence. Can rank supplied passages first. Check the cited passage before acting on the prediction. |
| language | `classify` | `text`, `labels` | Independent zero-shot scores for caller-supplied labels. The highest score can be wrong when a topic is missing. [Topic review](#topic-review). |
| language | `classify_intent` | `text` | [Explicit intent assessment](examples/extended/intent.json) with an option to abstain. Automatic model-based routing is disabled. |
| language | `extract_entities` | `text`, `labels` | [Entity spans](examples/extended/entities.json) for the requested categories. |
| statistics | `stats` | `values` | Descriptive statistics or aggregates by group for a selected CSV column. |
| statistics | `estimate_rate` | `values` | [Bayesian rate](examples/extended/bayesian.json) and 95% credible interval for independent binary observations at a constant rate. |
| statistics | `forecast` | `values` | [Forecast](examples/extended/forecast.json), method, historical validation error and empirical bands. Supply a period for seasonality. |
| statistics | `capacity_plan` | `values`, `capacity` | Expected headroom and steps with predicted or possible excess demand. [Alert costs](examples/extended/capacity-cost.json). |
| statistics | `anomalies` | `values` | Univariate outliers with record numbers or a [latest-observation alert](examples/extended/online.json). |
| statistics | `detect_anomalies` | `matrix` | [Anomaly scores](examples/extended/anomalies.json) for numeric observations, with an optional temporal mode. |
| exact | `solve_linear` | `matrix`, `values` | [Linear system solution](examples/extended/math.json) with exact checks for uniqueness or inconsistency at critical risk. |
| exact | `check_constraints` | `matrix`, `values` | Feasibility of [integer linear inequalities](examples/extended/constraints.json) and a witness when available. |
| exact | `optimize_selection` | `weights`, `values`, `capacity` | [Item selection](examples/extended/decision.json) maximizing value under capacity and optional item limits. |
| code | `inspect_python` | `code` | AST syntax, symbols, imports and references. Optional Ruff diagnostics. |
| code | `inspect_code` | `code`, `code_language` | Static inspection of Python, Rust, JSON, YAML and [SQL](examples/extended/code.json), including physical tables and CTEs. |
| code | `embed_code` | `texts`, `embedding_role` | [Code vectors](examples/extended/code-embedding.json) for semantic lookup with Jina. |
| inspection | `rows` | `file_ref` | Filtered or sorted CSV rows, source record numbers or groups. |
| inspection | `compare` | `texts` | Changes between two texts or authorized sources. Structural comparison is available for supported code. |
| inspection | `count` | `text` | Characters, words and lines. |

Use the same representation ID when comparing vectors or building an index. Rebuild the index when that identity changes. Language and ranking scores describe the supplied inputs. Factual verification depends on the evidence available to the request.

**Critical text checks.** If discovery lists `contracts.count.text_recount`, try the [verified count and search](examples/extended/text-recount.json). Run `model-pool analyze < examples/extended/text-recount.json`. Expect four words and two matches for “Porto”. Inspect both entries in `execution.critical_checks`. This [optional verification](docs/operations.md#independent-text-recounts) uses the original plain text. OCR, transcripts and other derived sources do not qualify for this check.

**Critical binary rates.** When discovery lists `contracts.estimate_rate.critical_values`, pass 1–1,024 explicit zeros or ones in `inputs.values`. Install the math extra and allow two steps. Run the [critical rate example](examples/extended/critical-rate.json) with `model-pool analyze < examples/extended/critical-rate.json` and [check the estimate](docs/operations.md#checking-a-binary-rate).

With a uniform prior, the posterior mean is 4/6. Inspect `result.verification` for the event count, the mean as a ratio and independent bounds on both endpoints of the 95% credible interval. The check assumes independent observations at a constant rate. It cannot establish those assumptions from the data. A [two-catalogue evaluation](benchmarks/qualification-060.md#taxas-em-dois-catálogos-públicos) verified the calculation and displayed answer for 384 groups, each queried in Portuguese and English.

**Critical linear systems.** When `contracts.solve_linear.verification_by_status` is available, set `policy.risk` to `critical` and reserve two steps. The engine can certify a unique solution or [prove incompatible equations](docs/operations.md#checking-incompatible-linear-equations) by combining original rows into `0 = 1`. It abstains on consistent systems with multiple solutions. For equations in the prompt, it also checks the coefficients and constants against the written terms.

## MCP integration

Configure the client to launch the absolute path to `.venv/bin/model-pool-mcp` over stdio. Adapt [the client configuration](examples/mcp-client.json) to your client and set the same model store and runtime directory as the granting CLI. `model-pool serve` starts the same JSON-RPC server. The server exposes no public socket. The client handles initialization, timeouts, cancellation and reconnection. See the [bounded Python client](examples/bounded_client.py). Production installation is documented in the [MCP Pool VPS deployment](docs/mcp-vps.md).

| MCP tool | How to call it |
|---|---|
| `capabilities` | Send `{}` to discover contracts, model availability, policy version and resource limits. |
| `ask` | Pass `instruction` directly, with optional inputs, file references, policy, presentation and preview flag. |
| `preview` | Wrap the structured request in `request` to see the plan before execution. |
| `analyze` | Send the same wrapper to execute an explicit list of up to four operations or a supported prompt. |
| `specialized` | Compatibility entry point for the same structured request as `analyze`. |
| `verify_claim` | Pass a claim and its evidence. |
| `classify` | Pass text and labels. |
| `embed` | Pass texts and the role `query` or `passage`. |
| `rerank` | Pass a query and candidate passages. |
| `inspect_python` | Pass Python code for static inspection without executing it. |
| `chunk_v1` | Segment supplied records with exact offsets and source references. |
| `embed_chunks_v1` | Encode a bounded passage batch and check the required representation. |
| `observe_media_v1` | Project one bounded media analysis into attributed observations and any actual vectors. |
| `ask_sources_v1` | Ask one PT/EN question about 1–4 granted sources. Get ranked excerpts, source locations, separate visual matches and gaps. |
| `knowledge_v1` | Search small collections or registered sources, or review caller-supplied candidates. |

The [experimental knowledge contracts](docs/knowledge.md) cover one-hop references,
time and region filters, evidence requirements, claim review and cited numeric
comparisons. The [CSV example](examples/knowledge_csv.py) grants a file, requests
selected records through MCP, encodes the returned text and searches in memory.
External clients own persistence. An optional [read-only PostgreSQL adapter](docs/knowledge.md#provider-based-evidence)
uses explicitly registered projections. The service does not require a database or a generative model.

**Example tool arguments for `ask`**

```json
{"instruction":"Count words","inputs":{"text":"Porto e Lisboa"},"presentation":"structured"}
```

**Example tool arguments for `preview` and `analyze`**

```json
{"request":{"schema_version":1,"capabilities":["count"],"inputs":{"text":"Porto e Lisboa"}}}
```

Both executed examples should report three words. The CLI reads the inner structured object directly from stdin. `model-pool run` aliases `model-pool analyze`. Use `model-pool ask '…' --inputs` to read only the typed inputs object from stdin.

### Handling results

- Check the MCP tool error flag first. For a valid response, check `status` before using any value. `preview` contains a plan. `ok` indicates completion. Inspect issues on `partial`. Supply missing details on `clarify`. Treat `abstain` as a withheld decision. Handle `error` explicitly.
- With `analyze`, follow `result_evidence` IDs into `evidence` for source locations, dependencies and provider revisions. Inspect `execution` for steps and cost. With `ask`, select `diagnostic` for the plan and operations.
- Structured requests stop on failure by default. Use `allow_partial` for independent successes. A single completed goal can return its fields directly in `result`. Multiple goals use named entries.
- If a request returns `failure_trace`, use `phase` and `code` to decide what to fix. For example, “Count words and classify the text” with text but no labels and `allow_partial` enabled returns the count, reports `planning` and `labels`, and charges one step. Supply the labels to retry classification. [How to interpret partial results](docs/engine.md#reading-a-failure-trace).
- If startup reports `stdio_unavailable`, check local thread and Unix socket pair availability. Set a client deadline even after a successful handshake. Only retry transient failures such as `busy` with bounded backoff.

## File access

For local use, select files with `--file`. For MCP, issue a short-lived grant on the same host and pass its opaque value in `file_ref`. The client supplies authorized content or references. The server has no tool for browsing arbitrary paths, running shell commands or accessing external accounts.

```bash
ref=$(model-pool grant README.md --ttl 300 | python -c 'import json,sys; print(json.load(sys.stdin)["file_ref"])')
model-pool ask 'Count words' --file-ref "$ref" --json
model-pool revoke "$ref"
```

Keep grant values private. A grant defaults to 300 seconds and lasts at most 3,600 seconds. The source must remain a nonempty regular file with unchanged identity. Revocation can stop a running request and cannot retract results already delivered. Use one `file_ref` or an ordered `file_refs` list of up to four distinct grants. Comparison and alignment take two sources. See [file permissions](docs/daily.md#granting-access) and [consumer boundaries](docs/operations.md#local-consumer-boundaries-in-the-development-build).

### End-to-end file examples

Use your own authorized files. Replace the sample filenames. Inspect the preview, enable only the required providers and review the evidence before accepting results.

```bash
model-pool ask 'Encontra as mudanças de cena sem OCR nem transcrição' --file video.mp4 --preview
model-pool file analyze_video video.mp4 --query "yellow background" --seconds 60
model-pool file embed_image photo.jpg --query "an astronaut"
model-pool file detect_objects photo.jpg
model-pool file transcribe recording.wav --language pt
model-pool ask 'Qual é o total desta fatura?' --file fatura.pdf --json
model-pool ask 'Alinha as passagens' --file report.pdf --file meeting.wav --diagnostic
model-pool ask 'Que tabelas utiliza esta consulta?' --file consulta.sql
model-pool ask 'Calcula a média de tempo e identifica anomalias' --file dados.csv
```

- **Video and audio** use PyAV. Video analysis samples up to 24 detailed frames within 18,000 decoded frames and 180 seconds by default, up to 300 seconds. Check timestamps and truncation flags for actual coverage. Short events can be missed. Standalone speech accepts up to 300 seconds.
- **PDF and images** can use native text, OCR or layout analysis. A labelled total alone can yield a partial invoice result. Conflicting totals or currencies require review. Inline files are limited to 16 MiB decoded. Grants allow supported streaming operations on larger files.
- **Alignment** can pair unrelated sources. The default compares nearest neighbours in both directions. A test invoice and an unrelated recording produced two suggestions. Review both passages even when `status` is `ok`. Cosine similarity alone cannot confirm a match.
- **Transcript matching** needs human review. In a [trial on 224 spoken requests](benchmarks/qualification-060.md#do-áudio-à-identificação-de-uma-transcrição), the [experimental client](examples/transcript_review.py) identified 85 Portuguese recordings correctly with all references present. Only one of those 85 matched every reference word. With all references missing, a [stricter phrase check](examples/phrase_check.py) rejected every Portuguese query but still proposed nine false English pairs. Two different recordings can have identical words. Use a trusted recording ID to confirm identity and check names, numbers and negations against the audio.
- **Text and CSV** have bounded size and row counts. Plain text accepts up to 400,000 UTF-8 bytes. Above 100,000 characters only counting and literal search are supported together. CSV accepts up to 64 columns and 10,000 records. See [format limits](docs/daily.md#supported-tasks) and [media behavior](docs/operations.md#files).

## Optional models

Choose the smallest profile that covers the task. Installation is an explicit administrative action and can use the network. The default store is `~/.local/share/model-pool-mcp`. Set `MODEL_POOL_HOME` to an existing store if you already have one. Check that external storage is mounted before selecting it. Point the CLI and the server at the same store.

| Profile or extra | Adds |
|---|---|
| Base package | Planning, Python AST, text inspection, CSV operations and basic forecasting. |
| Python extra `math` | Linear algebra, integer constraints, optimization, Bayesian rates and statistical learning. Install with `uv pip install --python .venv/bin/python '.[math]'`. |
| `core` | NLI MiniLM, E5 and the mMARCO reranker. Allow about 1.4 GB for the graphs alone, plus support files and dependencies. |
| `code` | Parsers, Ruff and the Jina code encoder. |
| `documents` | Docling layout and tables, Tesseract language data and GLiNER entities. Requires the system Tesseract executable. |
| `audio` | Whisper Base speech recognition and audio decoding. |
| `vision` | CLIP, YOLOS and media decoding. |
| `full` | All default profiles including cross-modal video, OCR and speech. The 12 default artifacts exclude opt-in research models. |

**Running without a login name.** In a minimal Linux container, the PyTorch worker for entity extraction and document analysis can use its numeric UID to name its cache when account lookup fails. This leaves the caller's environment and file permissions unchanged. [Reproduced with Portuguese and English entity extraction](benchmarks/results/uid-trial.json).

**Core model workflow** after the quick start. `plan` resolves revisions and sizes before download. To provision a single model, give its catalogue ID instead of the profile name.

```bash
uv pip install --python .venv/bin/python '.[onnx,install]'
model-pool plan core
model-pool install core
model-pool verify nli-minilm
model-pool analyze < examples/verify.json
model-pool analyze < examples/compose.json
```

The [verification example](examples/verify.json) checks a Portuguese claim against supplied evidence. Inspect `result.relation`. The [combined request](examples/compose.json) adds a separate ranking task. Both examples can be planned with `preview` before installing the models.

For [independent claim and evidence pairs](examples/extended/claim-pairs.json), use `inputs.claim_pairs` on its own. Each pair costs one step. A batch of up to 64 pairs shares one model load. Read `result.relations` in input order and use the zero-based `index` to match each prediction to its own evidence. The scores are uncalibrated.

Before batching imported records, [validate each pair](examples/claim_intake.py) in a client with the project package installed. The helper keeps original row indices and lists rejected rows. In an [offline preview](benchmarks/results/claim-intake.json), it isolated five empty premises and prepared 9,810 other pairs for review. Preview checks structure and budget.

At execution time, the worker checks every pair **before loading the model**. The limit is 512 tokens for the evidence and claim together, including special tokens. If any pair exceeds it, the entire batch fails with `token_limit`, even with `allow_partial`. Look up `execution.claim_preflight.rejected_indices` in the batch’s original row map. For example, with rows `[4, 7, 9]`, index `1` points to row `7`. All three steps remain charged and `models_loaded` is zero. If the diagnostic is missing, keep the whole batch for review. The [worked example](benchmarks/claim_positions.py) separates malformed rows, oversized pairs, other rows held in refused batches and returned predictions. [See the measured limits](benchmarks/qualification-060.md#limites-de-tokens-antes-da-inferência).

For a human review queue, the [single-batch client](examples/contradiction_review.py) flags a possible contradiction only when the same model scores it at least 0.98 in both directions. The [grouped client](examples/queued_contradictions.py) collects second readings across batches within one caller’s list. Pass an async function that accepts a structured request and returns the decoded `analyze` response. Keep each job and consumer separate. Both helpers return one flag per row in input order. In [English SNLI validation](benchmarks/qualification-060.md#direção-da-inferência-no-snli), both clients flagged just **20 of 3,278** annotated contradictions. The top 20 single-pass alerts were equally precise. Keep unflagged rows for review.

**Full setup** from the project root. With no arguments the script uses the default store or `MODEL_POOL_HOME`. To select a store and profile explicitly, use `bash scripts/setup.sh /existing/model/store full`. To update dependencies without downloading weights, use `bash scripts/setup.sh --dependencies-only /existing/model/store full`. See [full setup and troubleshooting](docs/full-profile.md).

Installation uses catalogue publishers and can use existing Hugging Face credentials. Each model records a source revision. To pin one, use `model-pool install nli-minilm --revision FULL_SHA` with the actual commit SHA. Verification checks local hashes against the local manifest. It assumes a trusted store and does not authenticate the publisher. Keep models unchanged during inference. Review the [catalogue and licences](docs/models.md) before enabling Portuguese speech alternatives or research MiniLM.

## Execution and cooperation

The default adaptive profile resolves dependencies and shares results within a request. For example, [claim checking with ranked evidence](examples/extended/evidence.json) can first select a passage and then evaluate the claim. [Contradictory passages](examples/extended/contrast.json) can force review. Optional cooperation includes retrieval, two-source alignment, speech recovery and [peak forecasting](examples/extended/phase-peak.json). Team experiments have not established an automatic replacement for the defaults. Generative assistance stays disabled.

For bilingual lists, an [experimental consumer](examples/anchor_pairs.py) uses pairs suggested by both encoders to compare the surrounding passages. In a [three-application trial](benchmarks/qualification-060.md#alinhamento-com-pares-de-referência), accuracy among its proposals fell from 424/424 with complete lists to 34/38 when only a fifth of the translations were available. Review suggestions against the originals. The consumer runs outside the server.

For two unordered lists, the [allocation example](examples/balanced_pairs.py) lets each item compete for at most one partner. The [review queue](examples/pair_review_queue.py) orders proposals for human inspection. In a [six-application repeat](benchmarks/qualification-060.md#quando-duas-frases-disputam-a-mesma-tradução), the local rule matched 432 of 480 source rows correctly with no errors when all translations were available. With a fifth missing, all ten errors linked rows that had no translation. Keep review enabled when the lists may be incomplete.

The [bilingual review example](examples/bilingual_entailment.py) can use `verify_claim` to prioritize those suggestions. Pass `assess` an asynchronous MCP `analyze` callback and a list of English and Portuguese text pairs in proposal order. It reads each pair in both directions, up to 32 pairs per request. Pass the original queues and scores keyed by source and target position to `order`. The [review trials](benchmarks/qualification-060.md#revisão-bilingue-com-inferência-nos-dois-sentidos) compare equal inspection quotas. These rankings cannot certify a translation or safely dismiss all pairs outside the queue.

The [missing-match experiment](examples/overlap_gate.py) checks how strongly each passage matches another partner after hiding first choices. It can return `abstain` for the whole list. In [12 new catalogues](benchmarks/qualification-060.md#detetar-listas-com-traduções-em-falta), it rejected all 36 low-overlap lists and also rejected 12 of 48 lists with more matches. Keep the originals for manual inspection. The experimental scores are uncalibrated.

For an adaptive claim with ranked evidence, allow at least two steps for ranking and verification. A file can require extraction and a shortlist. An uncertain prediction can require a second check. If you also need the ranking when verification fails, explicitly request both operations and set `allow_partial` to true. A [Portuguese test](benchmarks/qualification-060.md#orçamento-e-relevância-na-verificação-de-afirmações) returned support for a train timetable from unrelated text. Review the cited passage.

The experimental [bilingual consumer](examples/paired_claims.py) needs aligned English and Portuguese versions supplied by the caller. It checks the second language only for high-scoring predictions in the first. On [9,495 eligible pairs](benchmarks/qualification-060.md#inferência-com-premissas-fornecidas) it reproduced the full two-pass decisions and abstentions with 39.55% fewer comparisons. Accuracy among accepted decisions reached 97.94% at 15.32% coverage of the full 9,815 cases. English alone did slightly better at the same volume. Both languages use the same weights. This example stays outside automatic routing.

Use `policy.exclude` and `policy.exclude_models` to deny operations or providers. Set budgets with `max_steps`, `max_seconds`, `max_threads` and `max_mib`. A critical request requires an independent check where supported and can abstain. A reproducible request needs the matching profile and fingerprint from `model-pool freeze`. See [the operating contract](docs/operations.md) for exclusions, evidence, escalation and failure handling.

### Topic review

The [topic review example](examples/topic_review.py) compares texts against your categories with E5 and checks each leading candidate with the NLI model. Pass an asynchronous `analyze` callback, up to 16 texts, 2–16 labels, `pt` or `en`, and the request policy to `review`. Allow a total deadline for three sequential calls. Use `suggestion` only for human review. On `abstain`, the raw `proposed` label is retained for diagnosis and `suggestion` is null.

In a [second sample of 384 requests](benchmarks/qualification-060.md#repetição-com-volume-fixado), the team suggested 53 labels and got 47 right. Ranking by the gap between the two best E5 similarities got 50 right at the same volume. All six team errors involved Portuguese requests with no valid category. Neither approach met the 98% target. Keep a way to reject all categories.

The [scope review example](examples/scope_review.py) accepts two maps from topic names to descriptions, `allowed` and `excluded`. An excluded topic can veto a suggestion. The example checks the remaining candidates in one NLI batch and skips that call if none remain. It takes up to eight topics in total. Keep a human in the loop. In a [transfer test on annotated transcripts](benchmarks/qualification-060.md#descrições-e-temas-excluídos), it returned one suggestion for 128 English requests and 21 for 128 Portuguese requests. One Portuguese suggestion was wrong.

### Resource policy

CPU workers normally share one execution slot per store. A separate native slot is optional. Admission considers estimated memory, available RAM and visible cgroup limits. A watchdog samples the worker tree and stops it on timeout or excess use. These checks cannot guarantee protection against host-wide memory exhaustion. Workers run under the local account and share its trust boundary.

| Environment variable | Default |
|---|---|
| `MODEL_POOL_HOME` | `~/.local/share/model-pool-mcp` |
| `MODEL_POOL_MAX_ESTIMATED_MIB` | 6000 |
| `MODEL_POOL_RESERVE_MIB` | 2048 |
| `MODEL_POOL_THREADS` | 2 |
| `MODEL_POOL_WAIT_MS` | 0. Optional wait of up to 1,000 ms. |
| `MODEL_POOL_QUEUE_MS` | 0. Optional ordered wait of up to 20,000 ms. |
| `MODEL_POOL_REQUEST_SECONDS` | 420 across the request |
| `MODEL_POOL_TIMEOUT_SECONDS` | 60 per worker, 180 for layout, entity extraction or speech, and 60 plus twice the requested video seconds capped at 600 |

**When several clients share a store**, a busy slot can return `busy` immediately. An application can send one request at a time. For concurrent clients, configure [ordered admission](docs/operations.md#optional-ordered-admission) on the server launchers. Set only one of the two wait options above. Waiting counts against the request deadline. In a [three-client WAV test](benchmarks/qualification-060.md#espera-com-três-consumidores), the default admitted 32 of 96 requests. Serial dispatch and all three wait settings completed 96 each. For [two clients estimating rates](benchmarks/qualification-060.md#taxas-com-dois-consumidores-simultâneos), a one-second wait raised completed requests from 32/64 to 64/64 and roughly doubled batch time.

Keep diagnostic logs private. Local `--debug run` and `--debug file` can expose paths or input content on stderr. Use synthetic fixtures for troubleshooting. The stdio client owns retries and publication. Integrations with other applications require separate configuration and authorization.

## Validation and development

Run these checks in an activated development environment. The [README check](benchmarks/readme_check.py) compares both reference tables and the Portuguese guide with live MCP discovery. It previews requests covering all 40 operations, checks conditional steps, executes deterministic examples and tests file access before and after revocation. Media previews use temporary placeholders and do not test decoding or model quality. The [CI workflow](.github/workflows/readme.yml) runs it with a temporary empty model store. When changing a contract, update its row, the guide and the affected examples together.

```bash
uv pip install --python .venv/bin/python -e '.[onnx,code,math]'
python benchmarks/readme_check.py
python -m unittest discover -s tests -v
python -m unittest discover -s benchmarks -v
python benchmarks/check.py --stdio
model-pool benchmark --repeat 3 < examples/extended/capacity.json
```

- [Local evaluation](docs/evaluation.md), [daily regression](benchmarks/results/daily-traceaudit.json) and [operational review](docs/field-review.md) distinguish expected behavior from task quality. A correct refusal can pass a regression case.
- [Family and language coverage](benchmarks/readiness.md) and [per-run results](benchmarks/results/decision-coverage.csv) report precision and coverage separately. 12 of 40 operations passed individual audits in both Portuguese and English on at least two sources. The 98% target applies to accepted automatic decisions in a defined scope. Direct measurement alone does not qualify a provider.
- [Clean installation and rollback](docs/operations.md#rehearsing-the-trace-package) passed locally with 685 tests and real weights. The [offline kit](benchmarks/portable.md) for the earlier `workeruid` build repeats the installation without the checkout and tests rollback after a simulated rejection. [Evidence and limitations](benchmarks/qualification-060.md#instalação-sem-acesso-ao-projeto) cover one Linux host. Independent deployment validation remains open.
- The [benchmark programme](benchmarks/README.md) tracks [24 capability challenges and three protocol or agent evaluations](benchmarks/v1/desafios.md). See [current progress](benchmarks/status.md), [cooperation trials](benchmarks/cooperation.md) and [qualification evidence](benchmarks/qualification-060.md).
- [Team research](docs/team-research.md) includes an offline catalogue generated with `python scripts/team_catalog.py`. Use [`model-pool qualification --tradeoff`](docs/operations.md#price-the-time-spent-reducing-errors) on paired audited records to evaluate the cost of a second opinion.
- [Architecture](docs/architecture.md) · [Local acceptance](docs/local-validation.md) · [0.6 implementation plan](docs/implementation-060.md) · [Roadmap to 1.0](docs/roadmap.md)
