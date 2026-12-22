# Local capability engine 0.5.1

## Scope and baseline

The [0.4.2 baseline](validation-042.json) covered daily tasks, code and monthly prediction. It had a separate flat structured planner, a single local grant per request and a fixed ranking-to-claim edge. The [team study](team-research.md) found shared errors in speech recognition, retrieval and forecasting. Existing weight revisions remain experimental. The [research inventory](team-models.json) is separate from the serving catalog.

The CLI, MCP stdio tools and Python entry points now share `daily.dispatch`. The two request types normalize into a bounded set of goals. `graph.compile_graph` resolves source formats, prerequisites, excluded capabilities, conditional operations and independent checks. The interpreter evaluates goals in graph order, fetching dependencies lazily through request-local caches. The legacy `planner.plan` exposes required operations from the same preview. Programs cannot submit executable nodes, cycles, model names or runtime flags.

## Consumer contract

The development stdio server can add [session timing](operations.md#estimate-reranking-time-within-a-stdio-session) to structured reranking previews. This optional field is computed after planning and never changes the graph. Use the advertised sample count and provider list when interpreting `planning.cost_review.session_timing`. An absent field means the server has no applicable estimate. Matching requires the same ordered revisions and input shape. The history is process-local, bounded and disabled by default.

Use `capabilities` for discovery, `preview` for a dry run, `ask` for PT/EN instructions and `analyze` for JSON. The CLI aliases `status` and `run` and the existing MCP wrappers remain available. A structured MCP call wraps the JSON in `request`. The CLI reads it directly from stdin. Select up to four explicit capabilities. A prompt can also select up to ten goals.

```bash
model-pool preview < examples/extended/capacity.json
model-pool analyze < examples/extended/capacity.json
model-pool ask 'Compare these documents including images' --file first.pdf --file second.pdf --diagnostic
model-pool ask 'Alinha as passagens' --file report.pdf --file meeting.wav --json
model-pool ask 'Count words' --file notes.txt --policy '{"exclude":["ocr","transcribe"]}' --json
```

### Invoice currency constraint in the development build

When a caller already knows the printed currency code, it can pass `inputs.invoice_currency` to an invoice request. The code must contain three uppercase ASCII letters. Each recognised amount must include the same code once, separated by whitespace, before or after a number with two decimal places. The comparison is literal. The caller remains responsible for the meaning of the code and the suitability of two decimal places. The engine performs no currency conversion or registry lookup.

```sh
model-pool analyze <<'JSON'
{
  "capabilities": ["invoice"],
  "inputs": {
    "invoice_currency": "DKK",
    "text": "Subtotal: DKK 100,00\nIVA: 25,00 DKK\nTotal: 125,00 DKK\nValor pago: 5,00 DKK\nTotal a pagar: 120,00 DKK"
  }
}
JSON
```

`preview` reports the requested code in `planning.invoice_currency`. This example returns `matched_currency` equal to `DKK`, a total of `125.00` and an amount due of `120.00`. A symbol, conflicting code or missing code on an amount fails the constraint. Missing arithmetic evidence may yield a partial answer. The operation reads labelled text and does not authorise a payment. Critical requests remain unavailable. Omitting the option preserves previous parsing behaviour.

### Request policy

Calls use `schema_version: 1`. The optional `policy` also has version 1. Its controls are common to both interfaces.

| Field | Effect |
| --- | --- |
| `exclude` | Deny listed capabilities, including implicit dependencies and optional video tracks. A required denied dependency stops the goal. |
| `exclude_models` | In the development engine, deny up to 64 exact catalog IDs for this request, in addition to the launcher's `MODEL_POOL_EXCLUDE_MODELS`. A denied dependency also blocks its provider. Unknown request IDs match nothing. The [launcher](operations.md#local-consumer-boundaries-in-the-development-build) rejects unknown configured IDs. Neither list enables opt-in models. |
| `include_intermediate` | Attach values to request-local evidence. The default omits values and hides implicit worker payloads except for legacy ranking with supplied passages. |
| `include_image_text` | Add a full-page OCR pass to native PDF text. Exact duplicate lines are removed. OCR can still introduce apparent changes. |
| `risk` | `standard` checks output structure. `critical` also requires a separate certificate check or abstains. |
| `minimum_quality` | `experimental`, `qualified` or `preferred`. The stricter local threshold always wins. |
| `max_steps` | At most 64 charged operations, including worker attempts, native reductions and independent checks. A composite worker can run several components. |
| `max_seconds`, `max_mib`, `max_threads`, `max_vram_mib` | Lower local limits. Inference uses CPU and zero VRAM. For workers, RAM checks combine an admission estimate, sampled process-tree RSS and the worker’s own peak RSS before accepting a result. In-process operations use the existing server. A worker budget cannot bound the resident server or the consumer. See [measurement scopes](operations.md#measuring-native-and-worker-costs). See [memory failures](operations.md#failure-diagnostics-and-cancellation). The parent uses input bounds and cooperative deadlines. |
| `profile`, `fingerprint` | Adaptive by default. Local administrators use `model-pool freeze` to issue the pair for reproducible requests. |

Use `file_ref` or an ordered `file_refs` list of up to four distinct CLI-issued grants. Each selected file is held open and checked again at exit. One failed grant invalidates the response. `compare` and `align` take two sources. Text operations can consume native text, PDF pages, OCR, document Markdown and speech intervals. Use `model-pool grant FILE --ttl 300` locally and `model-pool revoke TOKEN` to withdraw access. These bearer references depend on the local account and runtime directory. Keep them out of logs. Same-account processes share a trust boundary. No remote transport, identity service, persistent content cache or application integration is enabled.

Structured output contains `planning.graph`, `operations`, `execution`, `result`, `evidence` and `result_evidence`. For `ask`, select diagnostic presentation for `plan.graph` and operations. Source numbers are zero-based in grant order. Evidence IDs have request lifetime. Every dependency points to an earlier ID. Source locations include page numbers, line offsets, time windows or normalized regions where available. Model revisions and component revisions travel with the evidence. A preview checks local manifests without inference. Actual admission is rechecked under the exclusive pool lock.

Check the status before consuming values. `ok` means a completed computation, `partial` includes issues, `abstain` withholds an unsupported or conflicting decision, and `clarify` asks for missing context. Structured requests default to stopping on failure. Set `allow_partial` for independent successes. Handle `error.code` and use bounded backoff for `busy`. MCP cancellation signals the worker supervisor. Caller applications own persistence, authorizations, retries, schedules and publication.

### Evidence checks before delivery

The development engine checks the request-local graph before releasing successful or partial results. The check runs even for normal presentation, which hides the diagnostic graph. Each entry must retain the capability and ordered parent IDs recorded during execution. The engine reconstructs the originating sources along these edges and checks the declared source or list of sources. Each completed operation needs a distinct evidence ID of the right capability. Each delivered goal must cite a completed provider for that goal, including supported projections such as video tracks.

An alignment must refer to both inputs, with its encoder operations in the order used for the final alignment. A broken binding returns `invalid_evidence` with a failure trace. The caller receives no computed values, intermediate payloads or positive evidence. Preserve the reported charges. This check covers structural consistency. It cannot certify the meaning of the text, identify a correct translation or replace an independent verifier for critical decisions.

### Incomplete compound instructions

With `inputs.text` and the prompt “Count words and find the literal expression”, the development engine can count words but still needs a search term. Structured preview shows `count` in `planning.steps` and `{"literal":"query"}` in `planning.pending`. The diagnostic equivalent for `ask` is `plan.pending`.

In this example, `ask` and `analyze` with `allow_partial=true` return `partial`, a count with `result_evidence.count`, and the missing term in `issues` or `errors`, respectively. By default, prompt-based `analyze` stops before execution, returns `error` and marks the count as `not_run`. A later interruption such as a step limit also identifies skipped goals.

The planner ignores quoted arguments in recognized negated clauses. If a search has multiple distinct active quoted terms and no explicit `inputs.query`, expect `one_query`. Supply a single query or split the request. This rule covers [tested PT/EN patterns](../benchmarks/compound-plan.json). It cannot detect every omitted intention in free text.

Word order matters when combining exclusions and searches. “Without classifying ‘green’, search for ‘red’ and show the word count” requests the same operations as counting first. The leading modifier excludes classification. A list such as “Without OCR, search, or classification, count words” only requests counting. Use separate sentences for ambiguous lists. The rule for resuming a quoted search after a comma applies to leading `without` and `sem` clauses.

### Critical decision traces

In the development build a [unique line lookup](operations.md#finding-a-unique-line-by-several-references) at critical risk requires a second step. The first pass splits lines and searches for bounded strings. The verifier `unique_line_recount` walks the original text one character at a time, handles line separators including CRLF, and reconstructs the complete result independently. It checks every position and rejects any second matching line. The proof covers textual co-occurrence only. Membership of a particular field or agreement with an external record requires separate evidence.

For inline linear systems, give a short instruction followed by a colon and the equations, for example `Resolve: 2.5 = x + y; x - y = 1`. Use single Latin letters as variables, decimal points and sums or differences of terms. Variables are case insensitive and returned in alphabetical order. A coefficient can precede a variable directly or use `*`. Commas, semicolons and line breaks separate equations. Fractions, products of variables, expressions in parentheses and decimal commas are outside this syntax. For structured requests supply `matrix` and `values`. When both representations appear, the ordered coefficients and right-hand sides must agree after moving variable terms to the left. A conflict stops the request before execution, including preview.

The development engine checks that each parsed coefficient survives conversion to the numeric input format. At critical risk a second parser uses exact fractions to reconstruct each coefficient and constant from both sides of the written equations. It checks the full matrix and right-hand side used for verification. This detects a changed system even when one solution still fits the original text. A successful inline result includes `verification.written_equations = true`. For an example that consumes the certificates, see the [offline catalog planner](../examples/catalog_pack.py).

The development engine includes `execution.critical_checks` when returning critical decisions. The list identifies each goal and capability, the actual independent method, a boolean `verified`, and the corresponding `proposal_id` and `verification_id`. These IDs are request-local. In structured and diagnostic responses, follow them in `result_evidence` and `evidence`. The verification must depend on its own proposal. In normal MCP presentation the compact list survives even when the evidence and values are omitted. Use `ask --json` or `analyze` on the CLI to read the list. The plain CLI still prints only the answer.

The launcher can raise a standard request to critical risk. Check the returned decision and its method. For integer constraints the method depends on the outcome. A feasible witness uses `integer_substitution` and a proof of inconsistent bounds uses `integer_bounds`. A preview declares planned checks only. An error, a refusal or a standard decision without a check must never be treated as a verified result.

For one supplied matrix and one right-hand side, explicitly asking to solve the linear system **and** check the constraints requests two interpretations. The first is rational equality and the second is integer upper bounds. The two solutions need not coincide. With critical risk the pair requires four steps. The engine withholds both if either verification fails. To require the same integer solution, the [alarm balance example](../examples/alarm_balance.py) includes each row and its negative and checks both outputs against the original totals. The checks certify calculations on supplied inputs. A receipt is local metadata and carries no external signature.

### Provider runtime checks

The development engine checks for required Python modules and the Tesseract executable before selecting a model. An installed model can still have a `missing_runtime` list in discovery. It stays in the catalog and leaves the family's `ready` list. Request-specific checks appear in `planning.graph[].comparison.rejected[].missing`. A Docling PDF additionally needs PDFium and the Tesseract command. An Office document does not use this PDF path. An image query with CLIP additionally needs the tokenizer when supplied with search text.

Preview and execution apply the same checks to the candidate after exclusions, quality and memory limits. If no eligible runtime remains, a standalone model step reports `dependency_missing` with zero loads and one charged attempt. Optional reviewers may be skipped. In cooperative retrieval the lexical result can still be returned when it has sufficient evidence. A failed runtime import inside a running worker can still produce an unknown load count. Module discovery does not verify binary compatibility.

### Completed searches without a match

In the development engine, inspect the vision node in the preview graph before submitting an image. With installed weights but unavailable NumPy, ONNX Runtime or Pillow, the node reports `unavailable=dependency_missing` and the rejected candidate has the same reason. CLIP also needs tokenizers when encoding a text query. The engine repeats this check during admission. This is a module discovery check, so a broken binary can still fail when imported. A missing runtime records a charged attempt with zero model loads for a standalone request. It cannot establish that a search found nothing. Use the project vision extra when preparing the installation. Inference installs nothing.

For standalone image `ocr`, a successful Tesseract process that recognized no text now yields `abstain` with `empty_result`. Only the isolated worker can signal a completed read. A positive memory measurement is required, and budget violations take precedence. Check `execution.no_matches` for the cost. The image may still contain unreadable text. Failed processes and missing measurements do not establish this outcome. The change leaves PDF reading and video sampling unchanged.

The development engine distinguishes a completed detector or entity search from a worker failure. For a single `detect_objects` or `extract_entities` request, an empty list with confirmed load and inference timings and a positive worker memory measurement produces `status=abstain` and `error.code=empty_result`. The CLI still exits with status 1. Older structured clients can see `status=error` with that code. Handle both envelopes when supporting multiple versions.

For entity batches the worker must also account for every input. The integer `text_count` and `batch_sizes` must match the request. The ordered `without_hits` list contains exactly the indices with no spans, including every index for an all-empty batch. Booleans and floating-point values are invalid here. Missing or contradictory coverage on an otherwise measured empty batch produces `invalid_output` without a completed-search trace. Single-text results cannot claim batch fields or indexed spans. A valid mixed batch retains the original flattened indices and charges one step per batch with a single model load. A missing span does not certify that the source contains no entities.

Read the following fields separately.

* `preview.planning.graph` identifies the proposed capability and provider. Preview performs no inference.
* `execution.no_matches` lists completed searches that produced no matches. Each entry contains the capability, model, revision, elapsed milliseconds and peak process-tree memory in KiB. Entries represent attempts, so an entity batch can use several charged steps with one load. A missing measurement or an error code alone does not establish a completed search.
* `result_evidence` associates successful output with its sources. An empty search contributes no answer evidence. In a partial response, use only the results that were returned and verified.

An empty search leaves the presence of objects or entities in the source unresolved. Keep a count unknown unless another verified source establishes it. A revoked grant takes precedence over the search outcome. A provider denied before startup never appears in `no_matches`.

### Reusing extracted text in the development engine

A standalone image reading can return the available prefix with `status=partial` and `result.truncated=true`. Inspect `issues` for `ask` or `errors` for `analyze`. OCR and Office document extraction limit returned text to 100,000 characters. Search, alignment and other operations that rely on the whole extracted source reject a truncated prefix with `input_limit`. The guard also applies to a cached reading shared by several goals. Split the input into smaller parts and keep the original coordinates if a complete result is required. A complete extraction alone cannot establish that the text was recognized accurately.

### Classifying an intent

Use `classify_intent` for the purpose of a request and `classify` for topic scores. In the development build, `ask` recognizes instructions such as `Identify the intent` and `Classifica a intenção deste pedido`. Supply the request in `inputs.text`. For a standalone prompt, a single quoted operand such as `Classifica a intenção de «Marca uma reunião»` can supply that text. Quoted instructions are data. The explicit text must agree with the quoted operand. A compound instruction should keep the request in `inputs.text`.

Use distinct `inputs.labels` that describe actions in the language of the request. The built-in list uses English capability names. The evidence records the template language, number of alternatives and abstention flag. An explicit structured language overrides the inferred one. The Portuguese template is used for `pt` and the English template for `en` or `multilingual`.

A completed ranking can have `status=ok`, `abstained=true` and `selection=null`. Check these fields before presenting any proposal. The existing rule requires two alternatives, a top entailment score of at least 0.8 and a margin of at least 0.2. These scores are uncalibrated. The worker boundary checks that labels, scores, margin and selection agree. This checks internal consistency only. Even a high-scoring suggestion can be incorrect. Do not execute actions based on the ranking.

### Choosing a PDF page

Use a one-based `inputs.page` or name a single numbered page in the prompt, for example `Read page 3` or `Lê a página 3`. If both are given they must agree. Standalone `read_page` defaults to page 1. Automatic whole-document reading and search ask for a page when the first extraction reports more than 30 pages. Requests for multiple numbered pages or ranges need a single page before reading. Use `count_pages` for the total. Quoted search terms are separate from page instructions.

The worker's page must equal the requested page. Conflicting totals for the same document stop the dependent operation. A bounded search with zero matches describes only the selected page.

### Reading horizontal PDF rows

The development build advertises `contracts.read_page.page_order`. The default `native` retains the existing PDF reading order and fallback policy. Select `rows` on a standalone PDF reading to order horizontal words by position and preserve per-line locations. A structured request can use the following shape after replacing the placeholder with a valid local grant.

```json
{
  "capabilities": ["read_page"],
  "file_ref": "<local grant>",
  "inputs": {"page": 2, "page_order": "rows"},
  "policy": {"exclude": ["ocr"], "max_steps": 1}
}
```

For `ask`, use the same inputs with an instruction such as `Read page 2` or `Lê a página 2`. The structured result has method `pdfium_rows`. A reading via `ask` returns the page records under `result.pages`. For each row, `text[start:end]` selects its exact text in Python Unicode offsets, excluding the line break. The box is `[left, bottom, right, top]` in PDF canvas coordinates. The page number is one-based. The evidence records the row count and ordering policy.

This mode uses the native text layer and never requests OCR. It rejects image-only pages, unsupported rotations or directions, mismatches between indexed and bounded text, and pages exceeding 2,000 rows or 100,000 native characters. It cannot be combined with `include_image_text`. Column boundaries, logical table identity and reading order are estimates. Check title and row labels before interpreting a value. The [paired trial](../benchmarks/results/spatial.json) illustrates when a second reading helps and when spatial order alone loses information.

### Thread ceilings and speech

The worker thread count respects the smallest of the request limit, the local `MODEL_POOL_THREADS` setting and an inherited positive `OMP_THREAD_LIMIT`. The reproducibility fingerprint includes that ceiling. Recreate local approvals after changing the environment. A transcript containing only punctuation, symbols or whitespace is empty. The optional repetition filter is a separate check on repeated words.

### Portuguese audio recovery

On the development engine, check for `contracts.transcribe.speech_recovery`. Send one authorized audio file, use `language: "pt"` in an explicit request or specify the audio language in the instruction. This mode supports transcription, literal search, or both. The administrator must have enabled the local Portuguese upgrade for the second model to run. The consumer cannot enable or install models.

```json
{
  "file_ref": "<grant>",
  "language": "pt",
  "capabilities": ["transcribe", "literal"],
  "inputs": {
    "query": "que",
    "speech_decoding": "fixed",
    "speech_repetition_guard": true,
    "speech_recovery": "pt_small"
  },
  "policy": {"max_steps": 3, "max_seconds": 90, "max_threads": 2, "max_mib": 3072}
}
```

Only a repetition refusal from Whisper Base can trigger Whisper Small. Both attempts use the original file and share one deadline. The engine rechecks the grant, cancellation, model policy and remaining budget before the second attempt. It reserves one step for literal search. Both decodes use the same guard. A second refusal ends the request without a transcript or search results. The accepted transcript is shared by both goals.

Inspect `execution.speech_recovery` for each completed attempt's revision, time and memory. Its decision is `not_needed`, `recovered`, `skipped` with a reason, or `refused`. A revoked grant suppresses these details. The second model can make other transcription errors. This mode remains experimental.

### Ordered reading lists

The [optional context selector](operations.md#reading-context-for-one-ordered-source) expands ranked anchors in distance order. At each distance it collects earlier neighbours in rank order, followed by later neighbours in rank order. It drops duplicate indices and stops at the requested limit or the source boundary. Returned passages follow source order. Original relevance scores stay on the ranking. The context selector is deterministic post-processing of that ranking and adds no worker.

When a document exceeds the reranker's shortlist, context can include a passage that was never scored by the reranker. The source index always refers to the original passage list, including any overlap between long-line chunks. Context generation reuses that list. A second document, a combination of goals or a claim verification request is outside this option's scope.

For cooperative search, the [pooling option](operations.md#long-candidate-passages) uses the same masked token mean as alignment. It sums hidden states and token counts over all candidate fragments and applies L2 normalization once. Each model retains its own space. The representation ID distinguishes this procedure from the unfragmented path. Cross-encoder logits and query vectors do not use this fallback.

### Optional early exit in cooperative retrieval

With `retrieval_mode="cooperative"`, inspect `planning.retrieval_selection` in a structured preview or `plan.retrieval_selection` in an instruction preview. For supplied passages, `native` reports `exact`, `bm25` or `none`. For files it stays `pending` until execution. The preview reserves the mandatory steps, then lists the estimated `encoder_order` and the reasons for each skipped encoder. For example, with two steps and eligible E5 and MiniLM providers, one step covers ranking and only E5 fits. An excluded E5 leaves the slot available for an eligible MiniLM.

`insufficient_evidence` flags a known absence of lexical votes and eligible encoders. A false value leaves the outcome open. `may_stop_on_consensus` means that a unique lexical leader and the first encoder could agree and save the second call. This preview loads no models. Changes in available memory, installed models, input token counts or source contents can change the path. Use the actual participants, skipped reasons and evidence on execution for accounting.

With `inputs.retrieval_stop="lexical_margin"`, the planner exposes the thresholds under `planning.retrieval_stop`. An exact match still takes precedence. Otherwise a single positive BM25 winner must lead by a factor of at least 1.75 over the runner-up across at least four passages. It must match at least three distinct query terms. At least two of these terms must each occur in at most one quarter of the passages. A zero runner-up still requires every other condition. The decision uses the supplied candidate set, so changing the chunk boundaries or adding unrelated passages may change it.

On a stop, both encoders are skipped and the native step is charged. The ranking has one lexical vote. With weaker evidence the usual budget, provider and consensus checks apply. The score gap estimates lexical separation only. It cannot certify relevance, the completeness of an answer or agreement between independent sources. See the [transfer test](../benchmarks/qualification-060.md#paragem-antecipada-na-pesquisa).

### Optional confirmation of one passage

With [`retrieval_support_limit`](operations.md#confirming-a-single-suggestion), a unique exact match wins without inference. Duplicate exact matches cause abstention. Otherwise BM25 must give the proposed passage a positive score. The last position of its entire tie group must fit the limit. The preview can exclude both encoders if the set is empty or if every eligible choice requires an unavailable reviewer.

E5 must have a unique leader inside that set. A unique BM25 leader can confirm it directly. Otherwise MiniLM must independently rank that same passage first without a tie. Missing required models, ties in the required model vote and disagreements cause abstention. MiniLM cannot replace E5. A confirmed semantic ranking preserves the E5 order. Only the leading passage is confirmed. The reciprocal rank score describes position, not confidence.

The preview reports estimated participants. Check `support.decision`, `skipped` and actual model loads at execution. A refusal withholds the ranking even when intermediate results were requested. Agreement does not demonstrate that the supplied list contains the right source or that any claim about it is true.

### Bounding the encoder input

The optional [candidate cap](operations.md#limiting-the-text-sent-to-encoders) applies before the first encoder call. BM25 ranks all source passages once. Both encoders receive the same positive hits in original source order, excluding whole tie groups crossing the cap. The engine abstains before loading a model when this would leave fewer than two candidates. A unique literal match still bypasses both encoders.

The support limit determines which passage may be suggested. The candidate limit determines which passages may compete in the model ranking. With a support limit of one and a candidate limit of eight, the primary must select the unique global lexical winner against up to seven alternatives. This can change the decision by removing stronger semantic competitors. Agreement is conditional on the shortlist.

On success, `location.candidate_indices` in each encoder's evidence maps its scores and optional fragment counts to source indices. The final ranking uses those original indices. Rows outside the shortlist can carry a BM25 rank with a zero final score. The usual 16-row output limit still applies. Context expansion may retrieve neighbours outside the shortlist. On a refusal, no fragment or intermediate ranking is returned.

## Comparing encoders on the development engine

Check for `exclude_models` in discovery and `cascade` under `contracts.align.alignment_mode`. Keep the same installation, inputs and budgets across trials. Use the actual provider ID and revision from each operation to verify which provider ran. For example, with E5 and research MiniLM already enabled by the administrator, this request omits E5 from a single-encoder trial.

```json
{
  "capabilities": ["embed"],
  "inputs": {"texts": ["O cais fica junto ao rio."], "embedding_role": "passage"},
  "policy": {"exclude_models": ["e5-small"], "max_steps": 1}
}
```

In `preview`, a rejected provider has reason `excluded_model` or `excluded_dependency`. If all matching providers are excluded, the operation returns `model_excluded`. Fixed two-encoder modes require both providers. The default `reciprocal` alignment still uses one encoder. The research store stays separate from the normal installation.

For two file grants, set `inputs.alignment_mode` to `cascade` to try conditional review. Each side needs at least two passages. The first encoder anchors a pair only when it wins in both directions with a cosine of at least 0.5 and a lead of at least 0.02. If the smaller side is completely anchored, execution stops. If any passages remain unresolved on both sides, a different admissible encoder can inspect the complete context within the remaining step budget. Review requires another batch per 16 passages on each side.

Review removes anchors that conflict with a strict reciprocal choice of the second encoder. It keeps both endpoints of removed anchors unavailable. To recover other links, the engine averages the two within-space cosine matrices, then subtracts the mean of the row and column backgrounds. Each background is the average of up to four highest similarities. Added pairs must win reciprocally after adjustment, have positive adjusted similarity and a raw mean of at least 0.5, and respect strict choices by the reviewer. Reported cosines are unadjusted. `review` records the primary provider, stopping reason and counts. Each link has a `stage` of `anchor` or `review`.

If review cannot start, the engine can return the strict anchors alone. A reviewer failure after admission propagates to the caller. No matches yields `ambiguous_alignment`. Similarity alone cannot authorize a critical decision.

### Optional one-to-one assignment

With two file grants and `assignment` listed in discovery, try the following request after replacing both references with current grants.

```json
{
  "capabilities": ["align"],
  "file_refs": ["<source-grant>", "<target-grant>"],
  "inputs": {"alignment_mode": "assignment", "alignment_overflow": "pool"},
  "policy": {"risk": "standard", "max_steps": 36}
}
```

This experimental mode keeps the same admission, escalation and conflict rules as `cascade`. It evaluates the full matrix before filtering the extra pairs. Each edge earns the smaller of its adjusted similarity and the mean cosine above 0.5, rounded to millionths and floored at zero. Unmatched passages contribute zero. A maximum-weight one-to-one assignment can leave either side unmatched.

Each proposed addition carries `exchange_loss_micros`, the drop in the best total score if that edge is forbidden. Zero indicates an equally good alternative, so the engine discards the edge. For a loss below 40,000 the two encoders must also independently agree on a unique reciprocal match. Anchors are checked separately and can survive without an assignment. The loss measures stability of the full optimization problem before anchor and conflict filtering. It gives no probability of a correct translation. Review the [calibration](../benchmarks/results/assignment-calibration.json) and the [held-out comparison](../benchmarks/results/assignment.json) before relying on suggestions.

### Cost-sensitive alignment in the development build

Use this experimental mode only when both pinned encoders are available in the research store with `MODEL_POOL_MINILM_RESEARCH=1`. The usual `reciprocal` mode and the default encoder remain unchanged. After checking discovery, pass the same request to `preview` and `analyze` with two current grants.

```json
{
  "capabilities": ["align"],
  "file_refs": ["<source-grant>", "<target-grant>"],
  "inputs": {
    "alignment_mode": "adaptive",
    "alignment_error_cost": 10,
    "alignment_overflow": "pool"
  },
  "policy": {"risk": "standard", "max_steps": 36}
}
```

The cost is an integer from 1 to 1,000,000. Here one false link costs as much as ten missed matches. Supply it only for `adaptive`. The caller must judge whether the [calibration](../src/model_pool_mcp/alignment_profile.json) applies. It covers English software messages translated into Portuguese. The engine does not detect that domain or translation direction.

`planning.alignment_selection` shows the profile hash, model revisions and eligible stages before inference. The execution checks the installed revisions and representation signatures. Conflicting anchors reserve both endpoints. Increasing the cost only removes links.

| Highest cost allowed | Stage | Requirement |
|---:|---|---|
| 805 | `consensus` | Both encoders independently select the same strict reciprocal pair |
| 109 | `assignment` | The assignment rule above accepts an additional pair |
| 68 | `anchor` | The primary encoder chooses a strict pair and the reviewer raises no strict conflict |
| 52 | `corroborated` | The centered mean and the primary encoder choose the same reciprocal pair and both endpoints remain free |

Centering alone never suffices. Above 109 the solver is skipped. Above 805 the engine abstains before loading models. Exclusions, insufficient steps or missing revisions cannot trigger a single-encoder fallback. Check `result.review`, `result.selection` and the `stage` on each accepted pair. The limits are empirical and give no accuracy guarantee. Neither agreement nor stability provides independent verification for a critical decision.

### When two lists might have no translations in common

For experimental use, add `"alignment_guard": "overlap"` inside the adaptive request's `inputs`. This is optional and requires the same two encoders. Preview exposes the thresholds under `planning.alignment_selection.guard`.

The guard requires at least three strict reciprocal pairs on which both encoders agree, and at least one such pair per eight entries of the longer list, rounded up. If the shorter list cannot meet this minimum, the request stops before inference. If the observed count is too small, the engine abstains before solving the assignment. Both cases return `insufficient_alignment_support`.

For a supported block the engine filters existing links. It keeps a pair if the primary encoder's locally centered similarity is at least 0.01, or if the primary encoder uniquely prefers that target for the source and the second encoder's cosine is at least 0.5. Removing a link never opens a slot for a replacement. On success, `result.review.support` reports the observed agreement, minimum required and number of links removed. No surviving links yields `ambiguous_alignment`.

The [development replay](../benchmarks/results/guard-replay.json) found many false links at low overlap and lost correct translations even with nearly complete lists. Use this option for suggestions subject to review. An abstention supplies no pair or precision estimate.

### Comparing a proposed translation with its nearest rivals

Set `inputs.alignment_guard` to `"margin"` on an adaptive request to apply a second check after `overlap`. The two encoders use the same passages and revisions as before. No extra inference is needed. A surviving pair must meet at least one of these conditions.

* The E5 cosine exceeds the strongest alternative in the entire source row and target column by at least 0.01.
* The MiniLM cosine exceeds the local background by at least 0.12. This background averages the two means of the four largest cosines in the row and column, including the proposed translation. Shorter lists use all entries.

Both comparisons use the original matrices, including competitors already removed by earlier checks. The price and conflict rules still apply. The guard can withhold an existing suggestion and cannot introduce another. In `result.review.support`, `rejected` counts all withheld pairs and `margin_rejected` counts only the additional removals. Each entry in `separation` reports both measurements with zero-based source and target indices. The list is ordered by index. Join by indices when reading the cosine-ranked alignments.

The [calibration](../benchmarks/results/certainty-dev.json) prioritized fewer application groups below 98% precision before considering the cost of omissions. This experimental choice can increase overall loss. Neither score is a probability. The default alignment method and the default encoder are unchanged.

## Collaboration and limits

- Text is extracted once per selected source and reused by search, comparison and interpretation. Alignment checks the 256-passage per source limit, 16,384-pair limit and remaining batch budget before embedding. The default mode normalizes vectors in a shared representation and returns only unique reciprocal nearest neighbours. A tie within 1e-12 excludes that candidate. The result gives tie and unmatched counts per source. Fully ambiguous inputs yield an abstention. Derived evidence that combines several sources carries a null `source` and sorted indices in `location.sources`, including indirect dependencies. Similarity is a review suggestion. Comparison reports up to 200 line edits. It cannot infer causality or detect arbitrary visual changes.
- Semantic retrieval shortlists collections over 16 passages before reranking. By default a claim without direct evidence uses the highest-ranked passage. A neutral relation or score gap below 0.2 triggers one more check when a second passage exists. Disagreement causes abstention. Repeated inference on related passages never qualifies as independent verification.
- Critical linear systems use rational substitution with an independent uniqueness check or a [rational contradiction](operations.md#checking-incompatible-linear-equations). Integer feasibility uses witness substitution or a [proof of incompatible bounds](operations.md#independent-checks-on-integer-constraints), and bounded selection uses independent 0/1 dynamic programming. For more than one million updates the verifier uses two NumPy int32 buffers of at most 1,000,001 entries each. It checks cancellation and deadlines between items. Without NumPy it abstains on large cases. Consistent systems with free variables and unsupported critical cases abstain. No learned provider or quantization pair can certify another model's decision.
- Forecasting compares expanding-window errors and reports the participating predictors and weights. Capacity analysis reuses the forecast and reports point headroom and possible excesses under empirical error bands. The bands use validation errors, overlap in time and can under-cover. Capacity outputs are advisory. The [monthly campaign](graph-monthly.json) compares singles, full team, individual removals and a validation-gated challenger over the previous M3 split. Reproduce with `python scripts/graph_review.py` and the hash-checked local archive.
- For reproducible requests the approved fingerprint covers package sources, catalogs, Python and installed distributions, provider revisions, manifest hashes and policy settings. Changed environments fail closed. Model-backed work additionally requires qualified revisions, so the current experimental catalog chiefly supports deterministic replay. The local `freeze` command checks all installed catalog files against their manifests. Before launching a reproducible worker, the engine rechecks the files of selected providers and their dependencies, including optional media components. Preview reads manifests only. Verification time counts against the request deadline. A mismatch stops the request even when partial results are enabled. The admin `verify` command remains available for diagnosis. Pin the caller's inputs and request as well. This mechanism assumes a trusted local store.

## Experimental inputs in 0.5.1

- Set `anomaly_mode` to `latest` to check only the current value in chronological order with at least 32 earlier measurements. “Deteta anomalias no último valor” and “Detect anomalies in the latest sample” also select this mode. A spike and three consecutive shifts in one direction share a robust reference fitted before the last three points. `bounds` applies to spikes and `shift_bounds` to shifts. All records retain their original indices. The default `retrospective` still uses Tukey fences.
- Set `forecast_mode` to `phase` or `phase_peak` with NumPy, an explicit period, six or more full cycles and a horizon no longer than the period. Both validate at matching phases of up to eight previous cycles. `phase` compares four specialists and keeps a weighted blend only when its validation MAE beats every individual. `phase_peak` averages level transfer with a predictor using distance-weighted historical analogs. It targets overload alerts and can increase mean error. `rolling` remains the default. Use `capacity_plan` in the same request to share one forecast.
- Set `evidence_mode` to `contrast` for `verify_claim` with a claim, query and passages or document. Omit direct evidence. Retrieval ranks passages, checks up to three distinct texts and sends qualifying passages through one NLI worker. A lexical match is required to support a decision. A close reranking competitor can veto it. For equal non-neutral verdicts the worker also compares the premises directly. A limited bilingual check flags opposing states in a shared context. A query with fewer than two distinct candidates abstains. One relevant candidate can support a result. The reviewer abstains on conflicting non-neutral labels or insufficient support. The 0.2 margin and two-logit retrieval gap are exploratory heuristics. Neither the word filter nor the state check understands scope or time reliably. See `reviews` and `no_anchor` in the result or structured errors. The word filter can miss paraphrases, short terms and translations. Critical verification is still unavailable for this task.

The [trial report](../benchmarks/cooperation.md) documents the tradeoffs and the scope of each measurement.

## Choosing a seasonal forecast from past decisions

The development engine exposes `inputs.forecast_mode="prequential"` through CLI and MCP. The default stays `rolling`. This experimental mode needs NumPy, regular observations, an explicit period and a horizon no longer than that period. Supply at least `6 * period + 24 * horizon` consecutive observations within the input limit.

Try the [synthetic example](../examples/extended/prequential.json) from a development checkout.

```sh
PYTHONPATH=src .venv/bin/python -m model_pool_mcp.cli preview < examples/extended/prequential.json
PYTHONPATH=src .venv/bin/python -m model_pool_mcp.cli analyze < examples/extended/prequential.json
```

In this example, `phase` beats seasonal repetition in all twelve recent windows. The forecast is 21 and 28. Only the second step exceeds 24. Inspect `result.forecast.selection` for the previous choices, their offsets and the win counts. Offsets count historical observations before the prediction. The calculation uses no model weights.

Each candidate sees the preceding six cycles. The engine compares the last value and seasonal repetition by mean absolute error over twelve completed, disjoint horizons. The `rolling` and `phase` strategies qualify to compete if they beat the better simple rule in at least eight of those windows. The smallest mean error wins. Ties follow the order last value, seasonal repetition, rolling, phase. Both strategies run during selection even when the final answer uses a simple rule.

For each lead, the empirical band uses the eleventh smallest absolute error from the last twelve decisions. Each decision used only observations available at its own start. Dependence and changes in the series can affect coverage. A zero width reflects historical fits. No future coverage is guaranteed. Critical requests abstain.

### Comparing one rule with a pair

Two experimental modes share the history requirements of `prequential`. Both work without NumPy. They replay 24 completed horizons using the last observation, seasonal repetition, the median at the corresponding point in the previous three cycles and seasonal repetition adjusted for a recent change in level. The adjustment is the median change from one cycle ago over the latest `max(1, period // 8)` steps.

* `seasonal_single` chooses the rule with the smallest mean absolute error over the last twelve completed horizons.
* `seasonal_pair` starts with that rule. A pair replaces it only if the average of their predictions has a lower mean error and wins at least seven of the twelve comparisons against that rule. Among qualifying pairs the lowest mean error wins. Ties follow candidate order. A perfect individual fit skips the pair comparison.

Each historical horizon reuses the four projections for up to six pairs. The current projection only needs the selected participants. The graph checks that their predictions and weights justify the returned point. All strategies use one input series, so agreement cannot independently verify a prediction. Empirical bands describe the twelve preceding decisions under the same selection policy.

Try the [paired example](../examples/extended/seasonal-pair.json) from a development checkout.

```sh
PYTHONPATH=src .venv/bin/python -m model_pool_mcp.cli preview < examples/extended/seasonal-pair.json
PYTHONPATH=src .venv/bin/python -m model_pool_mcp.cli analyze < examples/extended/seasonal-pair.json
```

Inspect `planning.seasonal_selection` for the work limits and `result.forecast.selection` for the actual comparison. The example combines the last value and seasonal repetition with equal weights. They win seven windows and reduce historical error from 1.458 to 1.208. The forecast is 2.5 and 4. Only the second step exceeds 3. Omit `forecast_mode` to return to the default `rolling` strategy.

### Replaying a fixed rule or pair

Set `forecast_mode` to `seasonal_fixed` and supply `forecast_members` with one or two distinct names from `last`, `seasonal_naive`, `seasonal_median`, `history_median` and `level_transfer`. The caller selects the rules. The engine weights them equally and uses no model weights. Supply at least `6 * period + 12 * horizon` consecutive observations, a period and a horizon no longer than that period.

`seasonal_median` uses the last three cycles. The optional `history_median` takes the median for each position over all complete cycles ending at the forecast origin. Calibration repeats this on each earlier prefix. Older levels may give misleading predictions after a trend or structural change. The automatic selectors keep their original four rules.

Try the [fixed example](../examples/extended/seasonal-fixed.json) from a development checkout.

```sh
PYTHONPATH=src .venv/bin/python -m model_pool_mcp.cli preview < examples/extended/seasonal-fixed.json
PYTHONPATH=src .venv/bin/python -m model_pool_mcp.cli analyze < examples/extended/seasonal-fixed.json
PYTHONPATH=src .venv/bin/python -m model_pool_mcp.cli analyze < examples/extended/seasonal-history.json
```

The [historical median example](../examples/extended/seasonal-history.json) reuses the 72 observations from the fixed pair. The fixed pair predicts 4 and 5.5, both above capacity 3. The historical median predicts 1.5 for both leads. These examples illustrate how a choice of rules affects downstream decisions. No future observations are provided to establish which was better.

Check `planning.seasonal_selection.fixed` before execution. The forecast reports the chosen names in `selection.selected`, their individual historical errors in `validation_mae` and the twelve completed calibration windows in `selection.origins`. Each empirical half-width is the eleventh smallest absolute error at that lead for the requested combination. This describes recent errors on a shared history. It provides no independent evidence for a critical decision. Remove both input fields to restore the usual rolling forecast.

## Experimental horizon alerts in the development engine

Check that `capabilities` lists `capacity_alert` under `contracts.capacity_plan.forecast_mode`. A regular series needs seven cycles plus at least four more complete horizons. The horizon must divide the period. Use historical observations in order, ending immediately before the first step to forecast. A gap in `forecast_history` discards the prefix through that gap.

Try the [two-step synthetic example](../examples/extended/capacity-alert.json) from a development checkout with NumPy installed.

```sh
PYTHONPATH=src .venv/bin/python -m model_pool_mcp.cli preview < examples/extended/capacity-alert.json
PYTHONPATH=src .venv/bin/python -m model_pool_mcp.cli analyze < examples/extended/capacity-alert.json
```

The example has capacity 11. Both forecast values are below capacity. With a missed event costing five false alarms, the historical rule uses the upper band and raises an alert. At equal costs it gives no alert. `exceeded_steps` always refers to the point forecast. Read `alert_selection.alert` for the decision covering the entire horizon. `possible_excess_steps` describes the empirical band. A strict excess at any step counts once.

The worker makes a forecast at each of up to 128 earlier disjoint windows using only the preceding seven cycles. Each window contributes its outcome after its alert is issued. Ten rules compete, including the individual predictors, their blend, a band, seasonal repetition, historical frequencies and errors. The last group uses the point decision below four observations. With past support `[events, total]`, alert when `events * miss > (total - events) * false_alarm`. A tie suppresses that vote. A tie in historical cost uses the order in `preview`. Inspect the validation origins, votes, loss and error counts in `alert_selection`. The cost of the selected rule on these same windows is an in-sample estimate.

The required `alert_costs` pair and up to three additional pairs in `alert_scenarios` accept positive integers through 1,000,000 with distinct relative prices. Costs apply once per horizon. The point forecast stays fixed. Empirical frequencies do not certify a future event and the engine rejects critical use. The original `capacity_cost` mode selects a point predictor by matching seasonal phase. The default forecast mode remains `rolling`.

With `inputs.alert_selector` omitted or set to `"cost"`, each price selects a rule independently. Review any `alert_selection.price_conflict` before acting. It means an alert disappeared at a higher ratio of miss cost to false alarm cost. The flag compares only the prices in this request. A single price cannot detect a reversal.

For alerts that stay on as this ratio increases, set `inputs.alert_selector` to `"brier"` in the same example. The experimental selector picks one rule across all prices, including separate requests with identical history and capacity. Each historical vote contributes the squared difference between its event fraction and the eventual outcome (zero or one). The lowest mean score in `alert_selection.brier_scores` wins, with ties resolved in preview order. The current vote of that rule then uses each price separately. A [retrospective check](../benchmarks/results/energy-stability.json) found fewer false alarms at price five and higher cost at price twenty in both sources. Stable decisions can still miss rare events.

## Evaluation and rollback

Use `python scripts/daily_audit.py dev` and `python scripts/daily_audit.py final` to re-evaluate the current checkout over MCP. The case counts vary as files change. [Recorded measurements](graph-daily.json) cover only the tested workload. The final split has been studied previously. New independent corpus campaigns, cost and error-correlation studies, and separately authorized integrations remain open. No automatic promotion is performed.

Keep the prior wheel and model store. For rollback, stop new calls, wait for the worker and any enabled native slot, reinstall the previous local wheel with `uv pip install --offline --no-deps --python .venv/bin/python artifacts/daily-dist/model_pool_mcp-0.5.0-py3-none-any.whl`, restart the stdio process and use the prior request fields. No model or grant migration is needed. A fingerprint for a changed installation will fail validation.

## Offline installation rehearsal

The [local wheel checks](../benchmarks/results/offline-wheels.json) cover Python 3.12.13 with 31 installed packages in a new project environment. The development wheel and the historical wheel both advertise the experimental version 0.5.1. Identify them by SHA-256 and separate paths. The working installation stays pinned to the historical artifact.

Build from a clean copy of `pyproject.toml` and `src/model_pool_mcp` to avoid stale build products. The rehearsal used `uv build --offline --no-build-isolation --wheel` with setuptools from the existing project environment. The initial local cache lacked build and runtime dependencies. The base dependency wheels and package metadata were staged from the existing trusted local cache, with versions constrained by `docs/daily-python312.txt`. A clean virtual environment alone cannot reproduce this without the cached dependencies.

Install the candidate in the new environment with `uv pip install --offline --python "$ENV/bin/python" -c docs/daily-python312.txt "$CANDIDATE"`. Use an empty, existing `MODEL_POOL_HOME` and unset `PYTHONPATH`. Check with `uv pip check --offline --python "$ENV/bin/python"` and run `"$ENV/bin/python" benchmarks/wheel_probe.py --development "$CANDIDATE"`. Stop the test server between changes. In that same disposable environment use `uv pip install --offline --no-deps --reinstall --python "$ENV/bin/python" "$BASELINE"` and rerun the probe on the baseline without `--development`. Reinstall the candidate with the same flags and repeat its probe. Compare both candidate receipts byte for byte.

The probe checks the complete installed Python and JSON inventory against each wheel, structured CLI forecasting, the experimental option where present and the local stdio conformance scenarios. The test excluded optional extras, external integrations and model migration. The two builds must receive distinct versions before any release.

The [second rehearsal](../benchmarks/results/offline-wheels-batches.json) used an isolated offline build with the staged build dependencies and included entity batching. The candidate had 38 Python and JSON files, the baseline 32. The candidate returned to the same fingerprint after rollback and reinstallation. This test covers the base installation. A clean rebuild of all optional inference environments remains open.

### Direct claim batches in the development build

The [pair example](../examples/extended/claim-pairs.json) supplies one premise and one hypothesis per item. The request reserves a step for every pair before starting one local ONNX worker. The worker encodes every ordered (evidence, claim) pair with the local tokenizer, including special tokens, without padding or truncation. It starts the ONNX session only if every pair fits 512 tokens and reuses the encodings for inference. The worker applies the same model to each pair in order. It sends a single response after all comparisons succeed. The parent checks the item count, exact integer indices, probability distributions and predicted labels before delivery. A failed batch has no usable prefix. The response carries a shared provenance entry, ordered pair indices and an individual score distribution for each relation.

The parent checks memory limits first. For a direct batch refused before loading the model, it checks that the worker reports a positive memory peak and sorted, distinct, in-range integer positions. Only a validated `token_limit` diagnostic supports reporting zero loads for this refusal. The charged steps stay visible. A malformed diagnostic fails as `worker_failure`. A legacy refusal without these details leaves the load count unknown.

A direct batch does not rank passages or derive evidence from other inputs. Each label is a model prediction. Agreement across translations using the same weights cannot independently establish a critical result. The [example consumer](../examples/paired_claims.py) accepts translations supplied by a caller and requests a second opinion only for high-scoring primary predictions. Its results require review.

### Quoted claims and evidence

The development build binds the hypothesis to `claim` and the premise to `evidence` before planning. Both `Verify the claim «C» against «E»` and `Com base em «E», verifica a afirmação «C»` compare C against E. A matching input field may complete a partial request. Conflicting fields prevent inference. The caller should label both roles when the order is unclear. For passage retrieval, supply a separate `query` and omit direct evidence.

The same checks apply to explicit `verify_claim` requests. Each model comparison must return three finite probabilities in [0, 1] that sum to one within 0.00001, and the reported relation must have a maximal score. These uncalibrated scores describe a relation to the supplied text. External facts still need independent verification.

When a second ranked passage contradicts the first verdict, strict `analyze` withholds the result, intermediate texts and evidence. If every charged step is accounted for by a completed worker with measured memory and model provenance, `execution` includes the step names, load count and peak worker-tree RSS. Loading the same model for a second passage counts again. Incomplete accounting leaves the load count unknown. A conflict detected before any work costs zero model loads.

### Cross-source verification in the development build

For a claim with multiple file grants, the plan uses contrast mode even when the caller leaves the mode at its default. Each source needs a distinct, relevant passage with a non-neutral verdict and a margin of at least 0.2. The review reserves a place for each represented source before adding extra passages. More than three sources exceed the review limit. Ambiguity, absent support and inconsistent judgments lead to abstention. Opposing state words can veto an entailment but never establish a verdict. The review still uses a single NLI model and cannot verify critical decisions. The default on individual files remains adaptive.

## Building a private shortlist

The [semantic index example](../examples/semantic_index.py) accepts the `result` of successful `embed` calls. Keep the document order and the index private to one consumer. For each encoder send consecutive batches of up to 16 texts with `embedding_role="passage"`. Send each search batch with `embedding_role="query"`. Verify the batch identity and source order before adding vectors. The example checks the total size, role, representation ID, dimensions and unit length. The consumer must detect repeated or reordered batches of the same size.

```python
from examples.field_search import FieldSearch
from examples.semantic_index import SemanticIndex, combine

# passage_results and query_result come from the same encoder revision.
# query_result contains one query vector for query_text.
index = SemanticIndex(passage_results, size=len(titles))
words = FieldSearch(titles)
semantic, = index.search(query_result, limit=16)
positions = combine(
    {"words": words.search(query_text, limit=16), "semantic": semantic},
    size=len(titles), limit=8,
)
```

For another encoder, build a separate index over the same ordered documents. Pass its candidate positions as a third list to `combine`. The core applies reciprocal rank fusion to the lists. Positions are zero-based. An empty list casts no votes. These are review candidates. Check the actual source before acting on a match.

The engine checks each provider's output before assigning a representation ID. It expects one unit vector per text, the requested role and masked mean pooling. The supported dimensions are 384 for text, 768 for code and 512 for images. Image similarity must be present and bounded when a query was supplied and null otherwise. Invalid vectors reject the entire batch.

### Voting over local examples

The [voting example](../examples/example_vote.py) uses a consumer's labelled examples. It accepts shortlists of positions in the original corpus. Labels remain local to the consumer. Each list must contain eight distinct examples after case folding and whitespace normalization. A training text with conflicting labels invalidates any ballot containing it.

```python
from examples.example_vote import ExampleVote

voter = ExampleVote(examples, labels)
majority, unanimous = voter.ballot(positions)
proposal, lists_read, reason = voter.cascade(
    search(query_text) for search in providers_by_cost
)
```

Each search function must return at most eight positions. The cascade reads the next list only while there is no unanimous proposal and no disagreement between strict majorities. An integer label of zero is valid. Test `proposal is None` to detect abstention. Use the result for human review. Unanimity inside an incomplete catalogue can confidently select the wrong category.

### Unsupported requests in a review queue

[Offline qualification](operations.md#measuring-unsupported-requests-offline) measures how a change in catalogue coverage can affect review precision. Write `c` for correct proposals per supported request, `a` for all proposals per supported request and `f` for proposals per unsupported request. At an unsupported share `p`, the estimated precision is

```text
(1 - p) c / ((1 - p) a + p f)
```

The estimate assumes that each group's response rates stay constant. The calculation uses integer counts for threshold comparisons. The reported supremum is null if the supported group alone has no proposals or misses 98%. When there are no observed false proposals outside the catalogue and precision meets the target, the supremum is one. At exactly 100% unsupported traffic the denominator in that case would be zero. Neither an observed threshold nor an extrapolation qualifies a policy for automatic use.

### Combining ranks without sharing documents

The [optional rank fusion mode](operations.md#combining-private-rankings-in-one-call) uses reciprocal rank fusion with a constant of 60. The ordinary order is descending score, best contributing rank and then ascending corpus position. Reservation protects the first `floor(limit / supplied list count)` items of each list, deduplicates them and fills the remaining slots by ordinary fusion. Leaders retained from the ordinary shortlist keep their order. Additional protected items follow in order of best contributing rank and corpus position. A protected item can therefore appear after an item with a lower score.

The engine validates membership, positions, individual ranks, totals, protected items and ordering before returning a result. The request creates no embedding nodes. Trace provenance identifies the consumer as the source and records the scope digest and quota. The caller owns the list-to-provider mapping. Agreeing lists may contain correlated errors and cannot verify critical decisions.

### Offline review selection

The [planner](../src/model_pool_mcp/review_selection.py) uses the [open-set counts](#unsupported-requests-in-a-review-queue) for each pair. Only standard-risk joint evaluations and references qualify for this comparison. Candidates must share scope, engine, evaluator, evidence, preregistration and both partitions. It rejects duplicate configuration names and incompatible pairs. Within each pair it checks configuration identity and reconstructs the exact number of unsupported proposals.

Among admissible rules it minimizes total observed loss, then the number of incorrect proposals, then maximizes correct proposals. Configuration name breaks any remaining tie. Each proposed human review rule keeps its separate qualification blockers. Observed violations disqualify an option. A missing cost excludes it when the associated [resource limit](operations.md#choosing-a-rule-for-human-review) was requested. Unmeasured safety properties remain unverified.

Selection and evaluation here use the same population. Recheck a chosen rule on independent requests before inferring any benefit for new traffic. A refusal to select can mean low precision, limited coverage, high loss or missing measurements. The [HINT3 trial](../benchmarks/qualification-060.md#pedidos-reais-em-três-serviços) illustrates why the first two criteria need separate checks.

The optional `max_unsupported_percent` adds a sensitivity check. For an unsupported share of `p` percent, each supported observation receives weight `(100-p) × m` and each unsupported observation receives weight `p × n`, where `n` and `m` are the original supported and unsupported counts. The total weight is `100 × n × m`. Precision requires a positive proposal count and at least 98 correct proposals per 100 proposals. To beat withholding, weighted supported proposals must exceed the error price times all weighted mistakes. These inequalities and the coverage floor are linear in the share after clearing denominators. Checking zero and the requested maximum therefore covers the entire interval under fixed conditional rates. Observed violations still exclude a rule, even when the observed share falls outside that interval. Omitting the option preserves the previous response format.

### When unanimity is impossible

A consumer can [check a first ranking](operations.md#checking-whether-to-call-a-second-ranker) before buying a second lookup. For unreserved reciprocal rank fusion, an item at one-based rank `r` contributes `1/(60+r)`. All contributions are positive. Take a group with `c` known positions and let `r` be the first known position belonging to a rival. Its score can only stay the same or increase. An item missing from the first ranking can tie or beat that rival only at ranks 1 through `r` of the second ranking. Hence the unanimous prefix for this group contains at most `c + min(r, size - len(first))` items. Counting every tie in favour of the group keeps the bound conservative.

Take the maximum across groups and cap it by the requested length and catalogue size. A wholly unseen group faces the first rival at rank one if the first list has any items. With no known rival, the size and length caps suffice. Duplicate texts and conflicts may veto a full ballot later. They cannot add positions. Never remove a rival and backfill the prefix before voting.

The engine independently enumerates possible prefix lengths to check the bound. If it is short of the requested length, the consumer can withhold. Reaching the length only leaves the decision open. The proof assumes two unreserved lists with equal weights and consistent group identifiers. The engine can validate structure, but the consumer remains responsible for the grouping, scope, order and downstream vote. Group equality itself can be sensitive. Keep requests local.

### Unanimity with reserved places

In [reserved fusion](operations.md#checking-reserved-places-before-the-next-lookup), each of the `total_lists` providers protects its first `floor(limit / total_lists)` positions. With two to sixteen providers and at least as many places as providers, the union fits in the shortlist. Later rankings can change the order. Every protected position remains a member. Two distinct groups in this union preclude unanimity, even if some positions appear in multiple lists. This argument also requires a full shortlist, unchanged grouping and no filtering or backfilling before the vote. The unreserved two-list bound uses a different proof.

Provide at least one prefix and leave at least one provider outstanding. Use one scope and one local group number per position in list order, repeating the same group for each occurrence of a position. Keep labels private and treat equality information as sensitive. The validator reconstructs the distinct protected members. The consumer must ensure the prefixes and groups match the actual sources. A negative check only permits further investigation.

The optional [review order example](../examples/reserved_order.py) uses historical conflicts per unit cost to pick the next lookup after lexical retrieval. It groups cases by support for the leading category among up to eight lexical examples and falls back to global counts below 32 observations. The choice affects lookup order only. Neither this heuristic nor the cancellation check authorizes an automatic decision.

### Failed alignment and partial delivery

A request for `align` alone has one deliverable. A missing match or inadequate support returns `abstain` with `ambiguous_alignment` or `insufficient_alignment_support`. A token limit, worker failure or exhausted step budget returns `error` even through `ask` or with `allow_partial`. Use the error code and `failure_trace` for diagnosis. The response omits both input texts, vectors and other intermediates, including when diagnostics and `include_intermediate` are requested.

When a separate goal such as `compare` succeeds and partial delivery is allowed, its answer and the evidence it depends on remain available. Shared source text may be present if explicitly requested. Unused encoder outputs stay private. The execution totals and failure trace still account for work on the failed branch. Treat evidence IDs as opaque identifiers within the response. A filtered set can skip numbers.

### Inference without a local account entry

When PyTorch looks up a cache owner in a Linux environment without a login name or a passwd entry, it can fail before processing the request. The single-use worker for `extract_entities` and `analyze_document` first uses the normal account lookup. If it raises `KeyError` or `OSError`, the worker sets its own `USER` to the decimal process UID. The label is for cache naming only. Consumer identity, grants, file permissions and the supervisor environment are unchanged. The [paired trial](../benchmarks/results/uid-trial.json) covers entity extraction on two sentences. It measures compatibility with the same model revision.

### Independent bounds on a binary posterior

For explicit binary observations at critical risk, the proposal still uses the SciPy Beta quantiles. The verifier reads the original observations, counts successes and failures afresh and adds one to each count for the uniform prior. It checks both parameters and the correctly rounded mean. It calls no statistical library.

For integer parameters `a, b`, the Beta CDF at `x` equals the probability of at least `a` successes in `a + b − 1` Bernoulli trials with parameter `x`. The verifier sums the shorter binomial tail with integer arithmetic. It checks that each target (1/40 or 39/40) lies between the CDF values at two rational bounds. With a denominator of 10¹³, the bounds lie 9 ticks below and 10 ticks above the proposed endpoint rounded down. Every point in the bracket lies within 10⁻¹² of the proposal. This proves an absolute error bound on each quantile under the model. The observed data alone cannot establish independent trials or a stable event probability.

The [replay](../benchmarks/rate_trial.py) separately groups outcomes by failures before the final success. The [unit tests](../tests/test_rate_proof.py) enumerate binomial terms directly on small inputs, exercise cancellation and reject corrupted outputs.

### Reading a failure trace

For a recoverable issue, `failure_trace.phase` identifies where the first problem arose. The work counters cover the whole request. For example, a missing query or a missing set of labels can be detected during planning. With partial delivery enabled, a separate word count can still run. Inspect `errors` for structured requests or `issues` for natural language requests to identify later failures and skipped goals. Use `result_evidence` to find the work supporting each delivered goal.

A structured ambiguous request uses `ambiguous_request` in both `error.code` and `failure_trace.code`. The item in `errors` retains the local reason `ambiguous`. A fatal error during delivery takes precedence over earlier recoverable issues. A failed evidence check withholds the answer and reports the verification failure.

The count in `worker_attempts` includes provider admission attempts. A missing provider can therefore give one attempt with zero models loaded. Check `execution.models_loaded` separately. A null count means the engine could not establish how many models were loaded. [Paired CLI and MCP checks](../benchmarks/qualification-060.md#origem-dos-erros-em-pedidos-parciais) cover diagnostic cases with an empty store.
