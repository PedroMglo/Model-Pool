# Advanced operations

For the primary `ask` tool and CLI, see [daily use](daily.md). These notes describe the compatible structured tools.

## Request and result

The version 1 envelope retains explicit capabilities, typed inputs and pt/en/multilingual. Use the MCP tool `analyze` or `specialized`. An explicit request allows four goals plus bounded dependencies. The [engine guide](engine.md) details the available controls. The service selects providers, serialization and hardware admission internally. The rule planner gives code and visual embeddings precedence over text embeddings. A prompt asking for OCR in a PDF selects document analysis. Video requests combine operations within a single worker.

* With a claim, query and passages but no evidence, `verify_claim` runs `rerank` first and checks its best passage. The second operation includes the zero-based passage index. Supplying evidence directly bypasses this dependency. Uncertain results can trigger one additional passage check. Other passages may contradict the answer.
* In the development build, adaptive verification checks provider availability, exclusions and the minimum remaining steps before ranking. A fresh non-text input costs at least one extraction. After extraction, the service budgets again for actual work, including a shortlist above 16 passages. Availability can change and the worker checks again. A second review remains conditional. If that review is required and exceeds the budget, the claim fails and the charged steps remain visible. Intermediate output from a failed adaptive claim is withheld, except for work supporting a delivered result. To retain an independent ranking, request both `rerank` and `verify_claim` with `allow_partial: true`. Direct evidence skips ranking. Contrast mode can abstain before loading the verifier.
* To [verify several direct pairs](../examples/extended/claim-pairs.json) in the development build, supply `claim_pairs` as the sole input for `verify_claim` or use `ask` with “Verify these claims” or “Verifica estas afirmações”. Each evidence and claim field must have 1–12,000 characters, including non-whitespace text. The total limit is 120,000 characters and each encoded pair must fit 512 tokens. The request reserves one step per pair, up to 64. One worker evaluates each premise before its corresponding hypothesis using the same model instance. `execution.steps_used` reports the number of charged pairs. A successful response contains an ordered list of predictions with zero-based indices, relations and scores. The evidence location lists `pair_indices`. A failed batch has no partial predictions. Preview checks structure and cost. At execution, if any encoded pair exceeds 512 tokens including special tokens, inspect `execution.claim_preflight.rejected_indices` for all offending positions. This diagnostic includes the provider, revision and elapsed time. The worker has loaded zero models and the reserved steps remain charged. Keep the whole batch for review if the diagnostic is absent. Keep retrieval, contrast and other operations in separate requests. Independent critical verification is unavailable for this task.
* Set `allow_partial` to true to preserve independent successes if another operation fails. Resource failures, timeouts and configuration errors stop the request. Component failures within video or supplemental OCR yield partial status with component codes. Check both the envelope and the individual results.
* `classify_intent` uses three-way entailment including the neutral class. A selection requires two alternatives, a top score of at least 0.8 and a margin of at least 0.2. These are conservative operating thresholds. They do not establish calibration. The planner abstains on ambiguous requests. Ordinary multi-label `classify` retains independent scores.
* `forecast` compares the last observation, a least-squares trend and a seasonal repeat when given `period` and at least three cycles. From 32 observations it also evaluates a recent 20-point trend and the last five observations’ mean. All candidates use the same expanding-window origins (up to 32) and the same forecast horizon, shortened when history is scarce. With at least four seasonal cycles, it can also estimate centred seasonal effects and combine methods using historical error. The response includes weights, the validation horizon, origin count and MAE by method. See the [out-of-sample comparison](pt-forecast-review.md). The returned score measures selection error. Preserve a future holdout for evaluation. See [rolling-origin cross-validation](https://otexts.com/fpptr/tscv.html).
* `estimate_rate` takes binary values and returns a Beta posterior, mean and equal-tail 95% credible interval under a uniform prior and independent, constant-rate trials. Avoid using it for drifting or correlated series.

### Language in the plan and in classification evidence

For structured requests, `planning.language` reports the explicit language in both `preview` and `analyze`. A capability list without a language uses the `multilingual` default. Prompt-only requests without an override retain the inferred language. This field describes the request. Individual operations can use different settings, such as `inputs.ocr_language`.

For `classify` and `classify_intent`, check `location.template_language` in the relevant evidence and `location.alternatives` for the label count. The NLI hypothesis is phrased in Portuguese for `pt` and English for `en` or `multilingual`. Labels are used as supplied. Changing the template can change the ranking, even when the text and labels stay fixed. For reproducible comparisons, specify the same language on both runs.

## Invalid tool arguments

For an MCP tool error with `isError` set, check the tool's input schema in `tools/list`. An `analyze` request requires `inputs` even when it uses only a file reference. Supply an empty object in that case. The server omits invalid argument values and exception text from FastMCP tool errors. Avoid logging raw requests in the client. A valid tool call can still return a structured domain error, so check the response status too.

## Files

Inline MCP files are base64 with a declared type, limited to 16 MiB decoded. Both request types accept temporary references for larger files, including streamed video and incremental PDF reading. No file path field exists in the consumer schema. Supply trusted media. Process isolation controls lifetime and does not sandbox parsers.

* `embed_image` accepts a JPEG, PNG or TIFF and optional English query. CLIP outputs a 512-dimensional normalized vector, representation ID and optional cosine. Use the same ID when indexing. Center cropping can omit edge content. Text E5 and code Jina have distinct IDs.
* `detect_objects` returns YOLOS detections scoring at least 0.5, with normalized center-x, center-y, width and height. Only [COCO categories](https://huggingface.co/hustvl/yolos-tiny) are represented. A missing detection cannot establish absence.
* `analyze_video` accepts MP4, MOV, WebM or MKV. It decodes the first stream incrementally, examines small RGB frames roughly four times a second and infers cuts at mean absolute change of 0.20 with a 0.7 second refractory period. It selects periodic and cut frames for OCR, object detection and optional CLIP search. Limits are 18,000 decoded frames, 24 detailed samples, 180 seconds by default and 300 seconds maximum. `ranking` indexes sampled events. Rapid cuts can exhaust sample capacity before the end. `truncated` indicates decoding limits. Check `last_probe` and event timestamps for actual coverage.
* To inspect audio without transcription, ask “What is the sample rate and how many audio channels are there?” or “Indica a frequência de amostragem e o número de canais.” For structured calls, use `media_info` with `inputs` and the file reference. Both `.oga` and `.ogg` are accepted. The field `codec` retains the decoder label. Prefer `canonical_codec` when present for the encoded format. An MP3 stream can report `mp3float` and `mp3` respectively. Each audio stream reports its codec, `sample_rate_hz` and `channels`. A null field means unknown. When a requested audio property is unavailable, `ask` reports insufficient evidence. Duration and metadata share one operation. Excluding `media_info` blocks both.
* ASR resamples the first audio stream to mono 16 kHz in a bounded buffer. Standalone speech over 300 seconds is rejected. Video speech is clipped to the time window. `observed` contains measurements, `inferred_cut` is a heuristic, `classified` contains detections, `ocr` is recognized text, and `transcribed` holds ASR segments. Speech indices indicate temporal overlap only. Decoding uses PyAV linked to FFmpeg.
* For `transcribe` and speech in `analyze_video`, set `inputs.speech_decoding` to `fixed` to keep temperature at zero. The reproducible profile and regional EP-X model always use this setting. The default `adaptive` mode allows [faster-whisper](https://github.com/SYSTRAN/faster-whisper/blob/master/faster_whisper/transcribe.py) to retry at higher temperatures. Inspect `speech_decoding` in the preview graph and completed operation provenance. Compare accuracy separately and recheck repeatability after changing hardware, weights or runtime.
* Set `inputs.speech_repetition_guard` to `true` for an experimental check on individual segments and neighbouring pairs. It flags exact loops of 1–12 words spanning at least 32 tokens and four copies at more than eight tokens per second. By itself, this option makes a stand-alone transcript abstain with `speech_repetition`. Video reports the failed audio component. Check the original recording for deliberate repetition. The default is off.
* The optional [Portuguese audio recovery mode](engine.md#portuguese-audio-recovery) requires fixed decoding and the repetition guard. It starts with Whisper Base and can request one fresh decode from a locally enabled Whisper Small. Preview checks both providers. Check `planning.speech_recovery.review_fits_steps` and the conditional node's `unavailable` field before sending the request. Repeating the original sound with another recognizer cannot independently verify a critical decision.
* `read_page` selects native PDFium text when available and uses Tesseract for a page without a text layer. Use `model-pool file read_page document.pdf --page 4` for large local documents. Pages start at 1. This bounded alternative omits table and layout inference. The 16 MiB limit applies to inline file data. For incremental reads, a local grant passes an open descriptor to the worker.
* PDF layout uses Heron and TableFormer FAST. A temporary directory links the original language weights alongside [Tesseract's TSV configuration](https://github.com/tesseract-ocr/tesseract/blob/main/tessdata/configs/tsv). Empty and incomplete documents fail. Single-page raster PDFs with detected tables also receive independent cell OCR for straight grids up to 40 cells. Check `cell_evidence` alongside Markdown. Merged cells, rotation and faint borders remain challenging. Orientation data is absent.

## Experimental language assistance

Set `MODEL_POOL_OLLAMA_PORT` to the port of a trusted local-only Ollama-compatible service. The service must not forward requests remotely. The operator owns that service, its storage and the installed weights. The MCP never starts it, pulls weights, accepts an endpoint from a request or sends file operations to it. Text derived from private sources must remain on trusted offline systems. The adapter connects only to IPv4 loopback, without proxies or redirects.

Both legacy `auto` and `synthesize` requests currently return `skipped/not_qualified`. The default remains `off`. Only the separate experimental adapter and comparison scripts can invoke a helper. Code operations prioritize qwen2.5-coder:0.5b. General operations prefer qwen3:0.6b, then smollm2:360m for non-PT inputs. This order is experimental. Only local tags up to 1 GiB are admitted. CPU inference requests two threads, 2,048 context tokens, at most 160 generated tokens and immediate unload. The Ollama process is outside worker supervision. There is a 45-second HTTP socket timeout and a separate resource check. The runtime controls actual placement.

The helper sees the prompt and bounded operation summaries, with vectors, syntax trees and score arrays excluded. Generated prose is separate, marked as unverified, and must reference existing operation indices. The service preserves the specialized result on abstention or failure. The helper has no tools and cannot select a new operation. Review generated interpretations before use.

## Local consumer boundaries in the development build

Run each trusted stdio client through a launcher that assigns a distinct `MODEL_POOL_CONSUMER`. The name begins with an ASCII letter or digit and accepts letters, digits, dots, underscores and hyphens up to 64 characters. Use the same name and runtime directory for the administrator's `grant` and `revoke` commands and the corresponding server. Omitting the variable preserves the legacy registry. The shared `MODEL_POOL_HOME` retains one execution lock. A second request can preview or receive `busy` while that lock is held.

```sh
MODEL_POOL_CONSUMER=reports model-pool grant report.txt --ttl 300
MODEL_POOL_CONSUMER=reports MODEL_POOL_EXCLUDE=embed,rerank MODEL_POOL_MAX_STEPS=2 model-pool serve
```

The launcher can set a comma-separated capability denylist and a step ceiling from 1 to 64. Requests can add exclusions and lower this ceiling. Configuration changes invalidate reproducibility receipts. The stdio server hides the store path in every discovery response.

The supervisor checks all file grants when opening sources, after admission waits, before each worker step, immediately before starting its process and at the final handoff. The worker monitor also checks all grants on its existing 80 ms sampling cycle. Loss of access to either input stops the worker group when detected and prevents further worker steps. The request returns `invalid_reference` and withholds results even with partial delivery enabled. Issue fresh grants for a new request. Polling is best effort. A worker can finish between samples, and native in-process work may continue until the next boundary. Revocation cannot retract data already delivered.

To keep a capability available while excluding particular models, configure each launcher separately. For example, an archive client can use the default encoder while denying the research alternative and any provider that needs the GLiNER backbone.

```sh
MODEL_POOL_CONSUMER=archive MODEL_POOL_EXCLUDE_MODELS=paraphrase-minilm,gliner-backbone model-pool serve
```

Use exact catalog IDs separated by commas. An unknown ID or an empty entry within a list fails admission with `invalid_config`. An unset or empty variable imposes no model exclusions. An inactive research ID can be denied safely without enabling it. Check `capabilities().admission.exclude_models` for the launcher list. Each request can add its own exclusions. Family `providers` shows the active catalog and `ready` removes missing, disabled and launcher-blocked providers and dependencies. Use `preview` for language, quality, policy and budget checks on a specific request.

The strongest of `MODEL_POOL_MIN_QUALITY`, the capability and language setting (for example `MODEL_POOL_MIN_RERANK_PT`) and `policy.minimum_quality` applies. The levels in ascending order are `experimental`, `qualified` and `preferred`. Discovery reports the launcher's global minimum in `admission.minimum_quality`. A reproducible profile requires at least `qualified` for model selection. Some experimental modes such as rank fusion require the adaptive experimental level even when running without weights. Ordinary deterministic counts remain available under a stricter model floor.

Scope names partition grants among local stdio processes. A user controlling the launcher or sharing unrestricted filesystem access can select a different scope or read files directly. Keep the launcher and files outside the control of untrusted clients. This mechanism provides no remote authentication. A multi-tenant HTTP deployment remains outside the tested scope.

If `installed` is true but the family omits a provider from `ready`, inspect `missing_runtime`, model dependencies and the launcher's exclusions. Preview the actual input for format-specific checks. A reduced environment can share the same model store with a full installation. Install the relevant optional dependencies in the project's chosen environment before retrying. No request installs software. See the [provider checks](engine.md#provider-runtime-checks).

## Experimental passage ranking

Set `inputs.retrieval_mode` to `cooperative` for one standalone `rerank` request or a semantic search in `ask`. Use a query and up to 16 passages, or a supported document. The default remains the cross-encoder. This experiment requires the adaptive profile with experimental quality and standard risk.

One step covers lexical ranking and merging, with one additional step per invoked encoder. An exact whole-passage match stops inference. Otherwise the engine combines positive BM25 hits with E5 and seeks a second encoder if the two lack a common unique leader. The optional MiniLM research store must be configured by the operator. Each encoder uses its own query and passage vectors. Only positions of common document IDs cross representation boundaries. Equal scores within a list share their mean rank. Inspect `participants`, `skipped`, `representations`, `disagreement`, `tied_first` and each hit's `ranks`. Zero scores preserve unranked entries in the permutation. When no method returns evidence the engine abstains. Ranking alone cannot support a claim verdict. See the [bilingual controls](../benchmarks/qualification-060.md).

### Reading context for one ordered source

On the development engine, check `contracts.rerank.context_size` in discovery. For a single standalone ranking, the list of supplied passages must be in source order. Alternatively grant one file. Do not mix independent documents in an ordered list. Here is a request with an exact hit that needs no encoder.

```json
{
  "capabilities": ["rerank"],
  "inputs": {
    "retrieval_mode": "cooperative",
    "query": "Boarding",
    "passages": ["Ferry timetable", "Check-in closes at 09:00", "Boarding", "Use the north gate", "Return tickets"],
    "context_size": 3,
    "context_anchors": 1
  }
}
```

In `result.context`, the anchor is index 2 and the reading list contains indices 1, 2 and 3. The limit covers 1–16 passages, including the anchors. It does not cap the full ranking, byte size, inference work or token count. The answer to a natural-language request shows the reading list. The structured response retains the ranking separately. Each passage carries its anchor index and, where available, original page, line and column. The `retrieval_context` evidence links back to the source and ranking. Read neighbouring text as context only.

Use `context_anchors` from 1 to 3 to distribute the list across several ranked hits. The default is one. The engine considers only hits that received a vote. When two hits tie at the anchor cutoff the request abstains with `ambiguous_context`. A critical decision still needs an independent verifier.

### Long candidate passages

In cooperative ranking, `retrieval_overflow` defaults to `reject`. A token limit can cause an encoder to skip the whole list. Opt into `pool` to divide overlong candidates into up to 16 contiguous parts per candidate. The original query must fit. Pooling can increase runtime. It never grants extra time or steps. The development build includes a confirmed ONNX load in `execution.models_loaded` even if that encoder rejected an input for length. When present, `execution.rejected_encoders` lists the model, revision, capability, error, elapsed milliseconds and peak RSS in KiB. Rejected models do not contribute evidence or votes. An unknown total remains null if a worker fails without confirming a load. Inspect the encoder's `split_passages`, its representation ID and the per-candidate counts in the evidence location. Omit these optional inputs to restore the usual ranking behaviour. The [article evaluation](../benchmarks/qualification-060.md#leitura-de-artigos-do-squad) compares the alternatives.

### Testing an early exit

On the development engine, confirm that discovery lists `contracts.rerank.retrieval_stop`. For one ordered source, try these inputs with a standalone `rerank` request and an existing file reference.

```json
{
  "query": "Where did the expedition find the red sandstone quarry?",
  "retrieval_mode": "cooperative",
  "retrieval_stop": "lexical_margin",
  "context_size": 3
}
```

Use one anchor. Check `result.lexical_review.stop` and both entries in `result.skipped` for `lexical_margin`. A missing review may indicate an exact match. Check `execution.models_loaded` for actual cost. Omit `retrieval_stop` to restore ordinary escalation. This option is experimental. It missed relevant turns in [meeting transcripts](../benchmarks/qualification-060.md#paragem-antecipada-na-pesquisa). Keep it disabled for decisions that depend on complete evidence.

### Confirming a single suggestion

Check discovery for `contracts.rerank.retrieval_support_limit`. Try this request on the development engine with the adaptive profile, experimental quality and standard risk.

```json
{
  "capabilities": ["rerank"],
  "inputs": {
    "retrieval_mode": "cooperative",
    "retrieval_support_limit": 2,
    "query": "ferry schedule",
    "passages": ["Ferry schedule for the west pier", "East ferry departures", "City bus routes"]
  }
}
```

The integer limit (1–16) restricts eligibility by BM25 rank. Use one anchor and omit `retrieval_stop`. With a limit of one, only a unique lexical leader or a unique exact match can qualify. Larger limits can trigger MiniLM when E5 needs a second opinion. Configure the research store explicitly for that path. Missing confirmation leads to abstention. Inspect `result.support.decision` on success or the support details on the reported issue. Only the first hit is a suggestion. An explicitly requested reading list can include neighbours.

Omit the limit to restore ordinary cooperative ranking. Keep this option experimental. On [the SQuAD trial](../benchmarks/qualification-060.md#confirmação-com-limite-lexical) it saved 15 calls at the cost of eight correct suggestions. It cannot replace independent verification.

On the [science retrieval study](../benchmarks/qualification-060.md#confirmação-em-perguntas-de-ciências), requiring the E5 and local BM25 leaders to agree gave 747 correct suggestions out of 762 with a known source. The [decision replay](../benchmarks/results/sciq-support.json) confirmed that a limit of one selects the same 785 passages and withholds the same 215 suggestions on all 1,000 stored ballots. Another 23 suggestions lack a reference source. These figures describe passage selection for review. They do not measure scientific answer accuracy.

Use the [local help viewer](../examples/help_search.py) to keep page identifiers outside the request. Treat the returned identifier as a reading suggestion. In a [bilingual test](../benchmarks/qualification-060.md#pesquisa-de-ajuda-com-páginas-em-falta), BM25 and E5 agreed on another page in 33 of 96 searches after we removed the source. Keep a way for the reader to reject every suggestion.

### Finding a unique line by several references

Check discovery for `contracts.literal.literal_with` in the development engine. Use this request when you need one line containing every reference. It runs locally without a model.

```json
{
  "capabilities": ["literal"],
  "inputs": {
    "text": "B7 blue 42\nB7 green 69\nB72 blue 69",
    "query": "B7",
    "literal_with": ["green", "69"]
  },
  "policy": {"risk": "critical", "max_steps": 2}
}
```

The result identifies line 2. `matches[0].spans` gives the first position of each reference, starting with the query. The intervals are [0, 2), [3, 8) and [9, 11) in Unicode code points within the line. Line and column numbers start at one. Use the same inputs with `ask` and an instruction such as “Procura o texto literal” or “Find the literal text”.

Supply one to seven extra references with an explicit query. All must be distinct printable strings of up to 160 characters with no outer whitespace. They follow the [same boundary rules](#requiring-references-in-a-reading-suggestion) as the semantic filter. They can overlap or appear in any order. The check covers the entire line, including descriptive text. For a table key, the caller must also validate the fields or supply a projection containing only the intended keys.

Use one text input or one approved UTF-8 text file. The lookup must be the only requested operation. A second matching line causes `ambiguous_line`. No match causes `no_matching_line`. Both outcomes withhold line content. One step suffices at standard risk. At critical risk, allow two for the [independent recount](engine.md#critical-decision-traces). Omit `literal_with` for the existing substring and occurrence count behaviour.

### Requiring references in a reading suggestion

When a reader specifies a mandatory reference, check discovery for `contracts.rerank.retrieval_literals`. Supply the references explicitly alongside `retrieval_support_limit`. The development engine checks them locally. It keeps the original scores and can veto the leading passage. On a veto it withholds the list and any neighbouring context.

```json
{
  "capabilities": ["rerank"],
  "inputs": {
    "retrieval_mode": "cooperative",
    "retrieval_support_limit": 1,
    "retrieval_literals": ["tool(1)", "--colour"],
    "query": "tool(1) --colour Which display setting changes the output?",
    "passages": [
      "tool(1) --colour controls the display setting for output.",
      "viewer(1) --colour changes the background of the viewer.",
      "tool(1) --colour-mode selects the palette."
    ]
  }
}
```

Choose one to eight distinct printable strings, each up to 160 characters without leading or trailing whitespace. Matching preserves case and Unicode spelling. Adjacent letters, digits, combining marks, underscores and hyphens prevent a match. So do dots and commas between decimal digits. The check applies to a single passage. It does not interpret identifiers, units, negation or the intent of the question.

On success, slice `result.ranking[0].text` using each pair in `result.support.literal_spans`. The offsets count Unicode code points from zero and exclude the end. Each pair identifies the first match for one reference in request order. For documents these offsets are relative to the returned chunk. Preview returns `retrieval_literal_count` and leaves the content check pending until a document is read. A `missing_literal` decision indicates a failed check. Existing budget, provider and ambiguity checks still apply.

If a known key already identifies one entry, look it up directly. Use this experimental option when you need semantic ranking with mandatory references. A matching string alone cannot establish that the text answers the question.

### Limiting the text sent to encoders

On the development engine, check discovery for `contracts.rerank.retrieval_candidate_limit`. Supply a single document grant or an ordered list. The request below compares only the two highest positive lexical candidates with E5. The evidence still points to the original passage positions.

```json
{
  "capabilities": ["rerank"],
  "inputs": {
    "retrieval_mode": "cooperative",
    "retrieval_support_limit": 1,
    "retrieval_candidate_limit": 2,
    "query": "ferry schedule",
    "passages": ["Train timetable", "Ferry east", "Bus routes", "Ferry schedule west", "Ferry north on a different longer route"]
  }
}
```

Choose a candidate limit from 2 to 16, at least as large as the support limit. A tie across the boundary can reduce the number of candidates. A single remaining alternative causes `insufficient_candidates`. A unique exact match needs no alternatives. A document preview leaves `candidate_count` pending until reading the source. Inspect `result.support` and each encoder's evidence on success. Omit the candidate limit to let the encoders consider the entire source. This experimental option is intended for reading suggestions.

## Symmetric similarity in the development build

Choose `dual_cosine` only for an experimental comparison of short texts with the same role. The launcher must explicitly enable `MODEL_POOL_MINILM_RESEARCH=1` and supply a local research store with both E5 and the multilingual MiniLM manifests and files. Normal deployments keep their existing settings. No model is downloaded during ranking.

```json
{
  "capabilities": ["rerank"],
  "inputs": {
    "retrieval_mode": "dual_cosine",
    "query": "O comboio chegou tarde.",
    "passages": ["O comboio atrasou-se.", "O museu fica em Lisboa."]
  },
  "policy": {"max_steps": 3, "max_seconds": 60, "max_threads": 2, "max_mib": 3500}
}
```

Submit to `preview` and then `analyze` with the same request. The graph requires two independent embedding steps and one aggregation step. Both encoders use the query role for every input. Each computes cosines within its own representation. The output preserves each hit's `cosines` and their arithmetic mean in `score`. Inspect `tied_first` and `disagreement` before using the order. The scores express similarity and have no probability calibration. The mode accepts one to sixteen supplied passages, standard risk and experimental quality. It fails if either encoder is missing, excluded or over budget. Omit the mode to return to the default cross-encoder. [Development evidence and limitations](../benchmarks/qualification-060.md#semelhança-em-português-europeu).

## Independent entity spans

For `extract_entities`, send exactly one of `inputs.text`, `inputs.texts` (up to 16 independent passages) or `inputs.entity_batches` (up to eight consecutive groups of one to 16 passages, up to 192,000 characters in total). Supply up to 16 labels. Each group consumes a step and the worker loads the model once. Each passage has its own context. Split overlong inputs before retrying and keep the original offsets.

In grouped responses, `text_index` is zero-based across the flattened input. The half-open character offsets refer to that individual passage. Reconcile `batch_sizes`, `text_count` and `without_hits` before using the spans. A fully empty result is an explicit failure. Scores remain uncalibrated. See [cross-domain evidence](../benchmarks/results/r02-crossner.json).

## OCR source language

Use `inputs.ocr_language` with `pt`, `en` or `multilingual` for text on images, scanned PDF pages, document layouts and video frames. Set it to the same value in `ask` and `analyze` when comparing their outputs. This setting overrides the OCR language for that input. It leaves speech recognition, other classifiers and the language of the answer alone. Without the field, OCR keeps the previous behavior, including bilingual recognition for ordinary `ask` requests and the explicit language of structured requests. Inspect the OCR node in the plan and the provenance of the completed operation. Selecting a language does not force image processing on a native PDF page.

## Forecasts with gaps

For `forecast` or `capacity_plan`, supply either `inputs.values` or `inputs.forecast_history`. The latter accepts up to 1,024 ordered observations with JSON `null` at missing timestamps. Keep the sampling interval fixed. The engine uses the consecutive observations following the last gap, discards the prefix and preserves the original forecast origin. A missing final observation, fewer than five consecutive observations or fewer than three full cycles for an explicit period produce `insufficient_data` before execution. Individual methods may require more cycles.

Check `planning.history_window` in the preview and `history_window` in the forecast for counts of supplied, missing, discarded and retained samples. Omitting timestamps changes the inferred season. The [development diagnostic](../benchmarks/results/gap-diagnostic.json) uses artificial series. Its errors do not estimate accuracy on customer histories.

## Hypothetical limits

Supply bounds in the same units as the historical observations. Convert percentages or normalized levels at the source. Use `inputs.scenario_bounds` with `forecast` to see how a specified range would affect each step. For example, `[0, null]` clips negative predictions to zero and leaves positive ones alone. The extra `scenario.forecast` reports the projected values. Check `scenario.changed_steps` and `scenario.verified`. The latter remains false because the caller supplies the range. The baseline, empirical interval and capacity decision remain unconditional. A range derived from future observations cannot establish real-time accuracy.

## Streaming table summaries

Grant a local UTF-8 CSV or TSV file and use `stats` with a structured specification. For example, pass the following in `inputs`.

```json
{
  "table_summary": {
    "group_by": ["department", "currency"],
    "equals": {"state": "approved"},
    "sum_column": "amount"
  }
}
```

The client must choose the columns and filters. The server combines up to 16 exact text filters with AND. It returns counts and optional decimal sums as strings for each key. Numeric input allows up to 18 integer digits and eight fractional digits with a decimal point. Quoted newlines are supported. Blank records are skipped. A malformed record, an invalid matched amount or an empty selection fails the query. A semicolon delimiter can be selected explicitly.

Use at most four grouping columns, 1,000 groups, 64 input columns, one million records, 256 KiB per record and 64 MiB per file. Group keys are visible to the caller. Choose non-sensitive keys. Use the same specification with the short instruction “Calcula as estatísticas” or “Calculate statistics” for `ask`. The caller owns joins, business rules and any additional verification.

For a known population, set `expected_matches` to the required number of selected rows. Set `unique_by` to a nonempty identifier column to reject duplicate keys among selected rows. This check supports up to 100,000 selected records and keys of up to 128 characters. Supply the expected count independently. Counts and uniqueness alone cannot prove membership of a particular set of identifiers.

The development build accepts `expected_keys_sha256` with `unique_by`. Use a trusted, independent list of the expected identifiers **after** filtering. Reject duplicate, blank and overlong identifiers in that list. Preserve case, whitespace and Unicode exactly. To compute the lowercase digest in Python, use

```python
import hashlib

def expected_keys_sha256(identifiers):
    digest = hashlib.sha256()
    for key in sorted(value.encode("utf-8") for value in identifiers):
        digest.update(len(key).to_bytes(4, "big"))
        digest.update(key)
    return digest.hexdigest()
```

Check discovery before sending the request. Preview shows `planning.table_summary.check_keys` and success includes `result.keys_checked`. A mismatched set causes `identity_conflict` with no totals. A critical request recomputes the digest from the second reading and refuses a disagreement. The digest stays out of the reply. A key listed in `group_by` still appears in the output.

Matching identifiers alone leaves the associated values unchecked against the manifest. The [archive consumer](../examples/archive_receipt.py) uses a fingerprint of each name and size as its row key, so swapping sizes also changes the set. Write the observed list with `write_inventory`, grant the resulting CSV and call `await reconcile(client.tool, file_ref, declared)` with an async MCP tool adapter returning diagnostic dictionaries. Revoke the grant in a `finally` block. The example verifies metadata only. For a trusted local process with both lists in memory, comparing sorted pairs directly is faster.

With `policy.risk` set to `critical`, a table summary requires two steps. The verifier reopens the input stream at its beginning, indexes fields by name and accumulates signed integers in units of 0.00000001. It checks every returned group, count and sum against the second reading. The proposal and verification appear separately in the evidence graph. A discrepancy leads to abstention. The caller must still check upstream joins, the chosen population and any downstream decision.

## Failure diagnostics and cancellation

On Linux the service starts each inference worker in a new session. The worker checks that it leads its private group and that the service is still its parent before running the job. A background thread checks the parent every 100 ms. If the service dies, the worker sends SIGKILL to its own process group. Native code that holds the interpreter lock can delay the check. A helper that starts a separate session can escape the group. Continue to cancel through MCP when possible. Treat a lost response as an unknown outcome and check the remaining resources before submitting another request.

The development engine records `execution.elapsed_ms` on all replies from its dispatcher, including refusals. It rounds monotonic time to the nearest millisecond. A zero can mean a very short operation. Treat a missing value as unknown on older builds, on requests rejected before dispatch and on interrupted connections. Read JSON output from the CLI to see this field. The clock includes policy checks, file access, queueing, execution, verification and the final grant checks. Transport, process startup and client-side preparation fall outside that interval.

All sources share one deadline. The engine can take longer than the requested budget to regain control from a blocking operation. It checks the deadline and cancellation before releasing a completed answer, including a partial result. A late reference failure takes precedence over that final check. Use a separate end-to-end clock at the consumer when budgeting follow-up requests. A retryable failure still consumed time and may have consumed steps.

Inspect `failure_trace` for the stage, code, charged operations, worker attempts and worker error codes. A charged step can fail before the worker starts. On a failed request `execution.steps` may be empty even when `execution.steps_used` is positive. Unknown model loads remain null following a worker attempt. A revoked reference at return discards all output values. Use the MCP cancellation notification for an active request. A concurrent caller can receive `busy` until the execution slot is released.

In the development engine a cooperative search can skip an optional provider refused at admission. Once a running worker breaches the memory budget or reserve, the request ends with `resource_budget` even when partial results are allowed. The engine discards intermediate answers and makes no further model calls. The client can submit a new request after checking available resources.

`execution.memory_failure` records the effective `budget_mib`, the affected step's observed `peak_tree_rss_kib` and the cause. The process monitor can report `tree` for a sampled overrun or `reserve` for low available RAM. A worker peak above the limit yields `worker`. An explicit budget refusal inside the worker yields `worker_refusal` and by itself says nothing about the peak. The monitor samples every 80 ms. A short-lived child can escape sampling, and the worker records its own peak before serializing its response. Use an operating system limit when hard containment is required.

The [local isolation probe](../benchmarks/isolation_probe.py) uses two processes with a trusted launcher, one temporary storage root, separate grants and different exclusions. It checks private markers in protocol replies. These checks cover a local test scope. They do not authenticate remote clients or enforce operating-system isolation.

## Full CPU rehearsal

The [local dependency list](../benchmarks/local-cpu312.txt) pins the contents of a private wheelhouse for Linux x86-64 and CPython 3.12. The hashes identify locally reassembled wheels. They differ from upstream archive hashes. Keep the wheelhouse private and retain the reference environment for verification. The [builder](../benchmarks/offline_bundle.py) uses a dedicated project snapshot of the required uv cache entries and the installed reference environment. It checks wheel RECORD hashes and compares package files against installed records, allowing for installer relocation of scripts. The snapshot uses a shared read lock on each cache while copying only matching package versions, archive links, archive contents and registry metadata. No changes to the source caches are needed.

Run the rehearsal from the repository root with the private bundle directory as its argument.

```sh
.venv/bin/python benchmarks/offline_trial.py artifacts/benchmarks/verified-full-7fdVps/bundle
```

The [runner](../benchmarks/offline_trial.py) creates a fresh environment and cache under `artifacts/benchmarks`. It checks the baseline wheel, requires exact dependency hashes, installs with offline mode and no registry index, checks all versions, builds a development wheel, runs CLI, stdio and live tests, then restores the previous wheel and checks its contents and responses. The source and baseline carry the same experimental version. Distinguish builds by hash. Live tests reuse locally installed weights and system executables. The operator owns retention of the project cache, reference wheel, bundle, models and trial evidence until reproduction is complete. The trial does not change the active environment or require network provisioning.

### Reusing dependencies for development

For routine regression, reuse a trusted local full profile and its three matching reduced profiles. The [runner](../benchmarks/reuse_validation.py) builds twice, creates small environments, installs only the project wheel and links the existing dependencies. It keeps the old package and its metadata out of the new environments. Use a new output directory, retain the basis while those links exist and keep the logs private.

```sh
base=artifacts/benchmarks/v1
PATH="$PWD/$base/naturalview/full/bin:$PATH" unshare --map-current-user --net .venv/bin/python -B benchmarks/reuse_validation.py "$base/naturalview" "$base/$(date -u +regression-%Y%m%dT%H%M%SZ)"
```

Use the clean installation rehearsal for release qualification and dependency changes. Reusing the dependency tree leaves fresh dependency installation and rollback untested.

### Reading Python diagnostics

For `ask`, listing declarations uses one parser step. Requesting Python lint diagnostics adds one `inspect_code` step. A comparison of two inline modules uses two parser steps and a comparison step. Use `plan.cost_review.required_steps` in preview. An insufficient budget for either combined operation stops both parsers before startup.

The worker prefers Ruff beside its Python executable, then looks on the trusted launcher's `PATH`. The development command above makes the basis executable available without copying it. The diagnostic filename is always `input.py`. A successful lint run reports `ruff_status` as `complete`, even when `ruff_diagnostics` is empty. More than 200 findings gives `truncated` with a partial response. A requested lint run that cannot start because Ruff is absent reports `dependency_missing`. A failed or malformed report yields `invalid_output`. Explicit `inspect_code` can still return structural data with `ruff_status` set to `unavailable` or `failed`. Its structural node limit is separate from the limit on diagnostic messages.

## Previewing the cost of cooperation

In a preview, read `planning.cost_review` alongside `planning.graph`. A candidate must have a qualified revision for the requested language, samples, a positive observed latency and enough available memory. Among candidates meeting the quality floor the advisory comparison favors lower latency, then lower memory. The active provider remains visible separately in each graph node.

The cost review adds measured model times across required nodes and counts a separate step for each entity batch. It lists conditional nodes, nodes lacking measurements and nodes with no admissible qualified provider. A null estimate means no measured candidates. Treat the sum as a partial estimate. It excludes execution overhead and contingent work, and cannot guarantee completion before the deadline. The server enforces the request limits independently during execution.

Use `cost_review.selected` to inspect the providers the request would actually use for required nodes. Its `profiled_ms` sums available pilot times, including experimental profiles. Each participant reports the number of samples, the status and the number of timing units. Entity batches count separately, even when they share one model load. Alignment counts loads, which can span several batches. Check `missing_profile` for selected nodes without a matching timing and `unavailable` for admission failures. A null sum means no usable timing. A true `deadline_risk` means the available times already add up to more than the deadline. A false value offers no assurance of fit.

For cooperative search, `cost_review.with_encoders` includes the same required work plus every encoder in `retrieval_selection.encoder_order`. It counts the native ranking step and omits skipped models. Consensus can end execution early. Neither estimate includes other conditional work, such as a second claim review. The separate `cost_review.measured_model_ms` still uses only qualified alternatives. Pilot times never authorize a model or change the execution order.

For alignment on two authorized text files, preview reads bounded UTF-8 input to count the same nonempty passages and long-line chunks used during execution. It returns counts without text or embeddings. Plain text evidence carries no step charge. Each encoder costs one step per batch of up to 16 passages on each side, plus one step for alignment itself. A worker can process multiple batches in one load. For 90 passages per side, the two-encoder adaptive mode requires 25 steps. Cascade and assignment require 13 steps and may use 12 more for review.

Check `planning.cost_review.alignment.sizing` before using the counts. With `text`, the report includes `passages`, `batches`, `loads_per_encoder` and `conditional_steps`. A worker load handles up to 128 passages from one file. For 129 and three passages, one encoder needs three loads for ten batches. With `after_extraction`, the source requires an extractor and only the initial graph is known. With `unavailable`, check the reported blocker.

For cascade, assignment, record review and Portuguese speech recovery, inspect `cost_review.with_review` in the preview. Use `planning` for structured analysis and `plan` for `ask`. The scenario includes the required providers plus one whole review if its `condition` occurs. For record review, the second encoder rechecks fields only. For speech recovery, transcription and literal search share the same review. The `steps` total already includes `additional_steps`. When extraction is pending, both counts are null. In that case `fits_steps` stays null unless the minimum already exceeds the budget. A true value covers steps alone. Check `blockers` for unavailable providers or invalid inputs, and `missing_profile` before interpreting `profiled_ms`. An excluded reviewer can leave the primary path usable. Even with available reviewers, the engine can finish without calling them.

### Estimate reranking time within a stdio session

Session timing is experimental and off by default. Give one trusted consumer its own server process. To enable it in the development build, launch the server with both settings.

```sh
MODEL_POOL_CONSUMER=reader MODEL_POOL_SESSION_TIMING=1 model-pool serve
```

Check `capabilities().session_timing` for the sampling limits. Send structured requests with `capabilities=["rerank"]`, an inline query and passages. Use the standard risk level and adaptive profile. The estimate covers the default reranker and plain cooperative retrieval. Requests with prompts, files, lexical stopping, support limits or context windows are outside this scope. The one-shot CLI and `ask` do not collect samples.

After eight successful matching requests, call `preview` and inspect `planning.cost_review.session_timing`. The median covers server execution time in milliseconds. It excludes transport and the cost of the preview. Check the listed providers. For cooperation this estimate assumes the proposed encoders all run. An early consensus may shorten the actual path. `deadline_risk` is true if the median exceeds the effective deadline. Failed and cancelled requests contribute no sample. Successful runs alone can understate risk, especially under changing load. The estimate never authorizes or blocks a provider.

The server retains up to 32 successful durations for each of 128 configurations and evicts the least recently updated configuration. Matching uses the mode, language, effective threads, ordered model revisions, presence of a lexical vote, overflow handling, candidate count and a size range for the longest input. The first range covers up to 128 characters and each subsequent ceiling doubles. The timing table holds no request text, answers, grants or file paths. A client with access to the same process can learn aggregate timing and usage counts. Keep clients with different trust boundaries in separate processes. Stop the process to discard the table and omit the setting to disable it on restart.

## Enforced verification for local consumers

A trusted launcher can set `MODEL_POOL_MIN_RISK=critical`. The default is `standard`. Check `capabilities().admission` for the effective risk floor, exclusions and resource ceilings. A caller can always request stronger verification. Specifying standard risk, using a legacy tool or asking in a different language cannot lower the launcher's requirement. An unsupported decision returns an abstention before inference. Allow at least two steps for a proposal and its independent verification. Changing the risk floor invalidates old reproducibility approvals.

```sh
MODEL_POOL_CONSUMER=audit MODEL_POOL_MIN_RISK=critical MODEL_POOL_MAX_STEPS=2 model-pool serve
```

For a linear system the verifier checks the rational values by exact substitution, proves full column rank and compares the displayed solution with the canonical rational tuple. A singular system cannot provide a verified unique solution. Constraint witnesses require integer coefficients and bounds. See the [failure tests](../tests/test_certificates.py).

## Independent text recounts

The [critical text example](../examples/extended/text-recount.json) requests `count` and `literal` on one input. Set `inputs.text_recount` to true and use effective risk `critical`. Only these two operations are allowed, individually or together. Each needs two steps. Supply `inputs.text` or one authorized UTF-8 text file. For a literal search, include a nonblank single-line `inputs.query`. Do not combine this option with `literal_with`. Check availability through `contracts.count.text_recount` and `contracts.literal.text_recount`.

The verifier scans characters independently for line endings, word boundaries and length. It checks case-sensitive, non-overlapping substring matches within each line using an escaped pattern. It compares all excerpts, one-based positions and counts. A zero count is valid after a full scan. More than 500 matches, any disagreement or insufficient verification budget withholds the entire result, even if `allow_partial` is set. Files retain the existing limit of 400,000 bytes including an optional UTF-8 BOM. The initial file BOM is excluded from counts. Inline text is limited to 12,000 characters.

Compare the proposal and verification IDs in `execution.critical_checks` with `result_evidence`. Both algorithms use the same decoded input. They cannot establish its authenticity or confirm that earlier transcription or OCR was correct. A direct request on audio, images or PDF is outside this mode. Critical requests for ordinary text scans without the option retain their previous refusal.

## Verified statistics for explicit integer lists

For example, send this request to `preview`, then to `analyze` if the graph shows `stats` followed by `integer_moments`.

```json
{
  "capabilities": ["stats"],
  "inputs": {"values": [1, 1, 2]},
  "policy": {"risk": "critical", "max_steps": 2}
}
```

In the development build, a second calculation checks the count, sum, mean, median, extrema, nearest-rank p95 and p99 and population standard deviation. It uses integer frequencies and moments, then checks the standard deviation against the exact variance at both rounding boundaries. The mean in the text answer round-trips to the returned number. Check both evidence IDs and the verification method before using the result.

This proof covers 1–1024 explicit integer values with absolute value at most one billion. It excludes files, matrices, fractional values and lists inferred from the instruction. A CSV or TSV summary has its own separate verifier. Ordinary statistics still accept fractions. Send JSON numbers in `values`, `weights` and `capacity`. The development build rejects booleans and numeric strings in these fields. See the [review budget consumer](../examples/review_budget.py) for a two-request example.

## Selection with a capacity and an item limit

Use the optional integer `inputs.selection_max_items` (1–100) for a standalone `optimize_selection` request. For example, choose up to two items that together weigh at most three units.

```json
{
  "capabilities": ["optimize_selection"],
  "inputs": {
    "weights": [1, 1, 1, 2],
    "values": [4, 5, 6, 8],
    "capacity": 3,
    "selection_max_items": 2
  },
  "policy": {"risk": "critical", "max_steps": 2}
}
```

The optimal zero-based indices are 2 and 3, with total value 14. Removing the item limit allows indices 0, 1 and 2, worth 15. Both weights and values must be nonnegative integers up to one million. Supply one of each per item, with at most 100 items. The same numeric bounds apply to capacity. Inspect `planning.selection_max_items` in preview and `result.selection_max_items` in a successful response. The text answer prints the full integer objective.

Critical requests reserve one step for CP-SAT and another for an independent dynamic program. The proof checks weight, distinct indices, item count and optimal value. A binding item limit adds a count dimension. After reducing by the common weight divisor and capping capacity at the sum of the largest allowed weights, the table must fit two million cells. The server refuses oversized critical proofs or a one-step budget with `verification_budget`. Larger tables within that bound require NumPy. The original single-capacity path remains available when the limit is omitted.

## Independent checks on integer constraints

For a critical `check_constraints` request, provide a rectangular matrix and one integer upper bound per row in `values`. The two-step plan uses Z3 followed by a verifier. Discovery and preview expose `verification_by_status`. A feasible point is checked by exact substitution. An infeasible result requires a negative bound on a zero row, two incompatible bounds on the same integer expression, a contradiction between a row and individual variable bounds, or a negative cycle of difference constraints. The verifier divides the coefficients by their positive common divisor and rounds the right-hand side down. It reports the zero-based input rows in `verification.proof_rows`. This check cannot prove general infeasibility.

For differences of the form x − y ≤ b, the verifier checks for a negative cycle with Bellman–Ford. Bounds on individual variables connect to the same constant zero. For instance, x − y ≤ 0, y − z ≤ 0 and z − x ≤ −1 sum to 0 ≤ −1. A path leading away from the cycle is omitted from the proof.

For a proof involving three or more rows, multiply the reduced rows, including their rounded bounds, by the corresponding positive integers in `verification.proof_multipliers`. The coefficients must sum to zero and the combined bound must be strictly negative. For instance, adding three copies of x ≤ 1 and two copies of −y ≤ −2 to −3x + 2y ≤ 0 gives 0 ≤ −1. A missing bound or equality at zero cannot support this proof.

For example, `{"matrix":[[2],[-2]],"values":[1,-1]}` requires an integer to be both at most zero and at least one. The independent method is `integer_bounds`. An unsupported contradiction returns `unverified` with no decision. With one available step the engine abstains before starting Z3. Exact tasks use no learned models, including on these failure paths.

## Optional admission wait

Set `MODEL_POOL_WAIT_MS` on a trusted launcher to allow a short wait for the shared execution slot. It accepts integers from 0 to 1000. The default 0 keeps immediate `busy` responses. Discovery reports `admission.wait_ms`. The setting is part of the engine fingerprint. A client cannot increase it in the request.

The wait consumes the existing deadline. The server checks cancellation between lock attempts, rechecks any local file grants after waiting and accounts for no execution steps until admission. The wait offers no FIFO guarantee. A retryable `busy` remains possible under load. By default, all clients using the same store share one execution slot.

## Optional capacity for native operations

Set `MODEL_POOL_NATIVE_SLOT=1` on a trusted launcher to allow a single bounded native request alongside the shared worker. The default is `0`. Use the same setting across cooperating launchers. Discovery reports `admission.native_slot`, and the plan reports `execution_slot` as `native` or `shared`. Changing this setting changes the engine fingerprint. To roll back, drain both slots and restart the launchers with the variable unset.

Eligible requests are counts and literal searches over plain text, statistics over supplied numeric arrays and standalone fusion of bounded rankings from a consumer. The last case requires a single source-free `rerank` node in `rank_fusion` mode with no dependencies. Searches that need embeddings or a reranking model use the shared slot. Admission examines the entire graph, including source readers. The native slot rejects worker calls. A PDF reader, OCR, transcription, tabular file, model or mixed worker plan still uses shared admission. Both slots apply the same limits on waiting, revocation and cancellation. The native slot has one lock per store, with no overflow into the other slot when busy.

### Measuring native and worker costs

Use the local CLI to measure a structured request. Supply one request as JSON on standard input.

```sh
model-pool benchmark --repeat 10 < request.json
```

The report gives wall time in milliseconds and nanoseconds. Both percentile pairs include only complete successes. Each sample records charged steps, model loads and generative calls. A null model count means the number is unknown. A failed operation with a confirmed worker peak still contributes to `max_observed_worker_tree_kib`.

* `caller_lifetime_peak_kib` covers the local CLI process from startup through all repetitions. It is never sent as a measurement of a shared MCP process.
* `worker_tree_peak_kib` is null when no positive worker measurement was available. For compatibility the original operation-level field can be zero. In MCP responses `execution.rss_scope` identifies that field's scope as `worker_tree_only`.
* Peaks can occur at different times and shared pages can be counted twice. Keep these measures separate. The CLI timing report omits the private query and index binding from operation provenance. The actual analysis retains it for local verification.

## Experimental two-source alignment

Supply two grants in `file_refs` and request `align`. The default `inputs.alignment_mode` is `reciprocal`. Two research modes require both E5 and multilingual MiniLM in the private research environment and adaptive execution. `dual_cosine` averages the two within-model cosine scores. `consensus` retains only mutual top choices of both encoders with at least two candidates on each side, cosine at least 0.5 and a gap of at least 0.02 to the next candidate in both directions. The engine abstains with `ambiguous_alignment` when no association survives. These are experimental suggestions. Each derived pair has source and target locations. The result preserves model signatures separately.

Each load can encode up to 128 consecutive passages from one file. Each group of up to 16 passages still consumes a step. Include source extraction and one alignment step in the budget. Materialized comparison matrices are limited to 16 384 entries. Grouped records use the streaming comparison described below. To return to single-encoder operation omit `alignment_mode` and use the normal store.

### Preserve long lines during alignment

The default `alignment_unit="passage"` splits long text into overlapping passages. For two granted UTF-8 TXT files with one item per line, use `align` alone and set `inputs.alignment_unit` to `line`. Choose `reciprocal`, `centered` or `consensus` with the experimental quality level and adaptive execution profile. Check that discovery lists `contracts.align.alignment_unit` before using this option.

```json
{
  "alignment_mode": "reciprocal",
  "alignment_unit": "line",
  "alignment_overflow": "pool"
}
```

Place this object in `inputs`. Keep both files within the existing 100,000 character limit per file. Each file can have at most 256 lines, with at most 4,096 characters per line. A blank line or an oversized line causes a refusal before inference. The size limit for the comparison matrix still applies. Preview reports the number of lines under `planning.cost_review.alignment.passages`.

The encoder's token limit is separate. The optional pooling setting above permits up to 16 fragments internally per line. Preview cannot predict their number. Inspect `location.first_line` and `location.fragment_counts` on embedding evidence. The returned alignment uses the original one-based line number, column one and the full text without the line break. Remove `alignment_unit` to restore passage splitting and remove `alignment_overflow` to restore rejection on token overflow.

### Review two lists with high overlap

Use the experimental `centered` mode when most lines have counterparts in the other list. Supply two TXT grants and at least three nonblank lines per file. Use `align` alone. This mode uses one encoder. The development tests used short software messages in English and Portuguese. There is no guarantee for other lists, encoders or languages. Review every proposed pair.

```json
{
  "capabilities": ["align"],
  "file_refs": ["<source grant>", "<target grant>"],
  "inputs": {
    "alignment_unit": "line",
    "alignment_mode": "centered",
    "alignment_overflow": "pool"
  }
}
```

Inspect `planning.cost_review.alignment.centering` in preview. The engine subtracts the mean vector of each file from that file's line vectors, then normalizes each residual. A zero residual makes the comparison ambiguous. Each cosine in this mode uses the residual vectors. Only unique mutual nearest neighbours can qualify.

Each proposal includes `centering.separation`, one minus the ratio of its cosine distance to the distance of its nearest competitor in either direction. Support averages the strongest other proposals over one fifth of the longer list, rounded up, counting missing positions as zero. The minimum separation is 0.05. Separation plus 1.5 times support must reach 1.05. This score can exceed one. It ranks evidence from the same model and provides no independent verification.

At least 60% of the longer list must retain partners, including after any optional `quantities` checks. Otherwise the engine abstains with `insufficient_alignment_support`. This check can still admit errors on partially overlapping lists. The mode cannot be combined with `alignment_records` or used for critical decisions. Remove `alignment_mode` to return to the original reciprocal rule.

### Align records made of unordered fields

Use `align` alone with two granted UTF-8 TXT files. For example, give each catalogue entry three consecutive lines containing its name, description and keywords. Each file must have a whole number of records. Keep each field nonblank and at most 900 characters by default, or 4,096 with `alignment_unit="line"`. Field order within a record can vary. The engine does not infer a column schema.

```json
{
  "capabilities": ["align"],
  "file_refs": ["<source grant>", "<target grant>"],
  "inputs": {
    "alignment_mode": "reciprocal",
    "alignment_records": {"size": 3, "minimum": 2}
  },
  "policy": {"profile": "adaptive", "minimum_quality": "experimental"}
}
```

Set `size` to an integer from 2 through 128 and `minimum` to a strict majority up to that size. Use `reciprocal` or `consensus` for this layout. Preview reports record counts in `planning.cost_review.alignment.records`. Budget by field count. Grouping adds no encoder pass. Each field can support at most one pair, so two different records cannot both win a majority of the same record.

For grouped records, keep the full candidate list together, up to 256 fields per file. Each worker encodes up to 128 consecutive fields and records its one-based `first_line` and field count. The matcher scans one row at a time across **all** candidates, retaining the best two scores per target to check ties and consensus margins. A record may cross a worker boundary. Splitting the files into separate requests changes the competitors and may change the result.

Preview lists `loads_per_encoder` for the two sources. With 208 fields per file, each encoder needs four loads and 26 embedding steps. Including the alignment step, budget 27 steps for one encoder or 53 for consensus. Two files of 256 fields would need 65 steps for consensus, above the 64-step ceiling. The engine refuses that request before embedding.

Read `result.records.links` for zero-based record indices and one-based `line_pairs`. Only supporting field pairs remain in `result.alignments`. The top-level unmatched counts refer to fields, and `result.records.unmatched` counts records. No reciprocal matches gives `ambiguous_alignment`. If matches exist but no record clears the threshold, the engine abstains with `insufficient_alignment_support`. Similar fields can belong to unrelated entries. Review matches before joining data. Critical requests require independent verification and are refused here.

### Review records with a heading

With the same two TXT grants and experimental adaptive policy, each record can start with one heading. For example, each entry in a bilingual catalogue might have a title followed by three descriptions in any order. The following `inputs` object expects four nonblank lines per entry.

```json
{
  "alignment_mode": "record_review",
  "alignment_unit": "line",
  "alignment_records": {"size": 3, "minimum": 3},
  "alignment_overflow": "pool"
}
```

The primary encoder proposes unique reciprocal headings. A second pass matches fields across the full lists. A heading pair needs at least `minimum` reciprocal field pairs to enter `records.links`. Without reciprocal headings the engine abstains with `ambiguous_alignment`. Without any supported pair it abstains with `insufficient_alignment_support` and skips review.

If some heading pairs remain unresolved, a distinct admissible encoder can recheck the full field lists. Only those unresolved heading pairs may enter `review.suggestions`. Each suggestion has `verified: false`. These entries stay out of the primary links and leave the unmatched counts unchanged. Inspect `review.reason` for a skip, for example `step_budget` or `model_excluded`. An inference failure interrupts the request. Critical requests are refused. To disable the second encoder, exclude its model in the policy or cap steps at the mandatory cost from preview.

Here `result.alignments` contains the supporting headings. Passage and unmatched counts in the result refer to records. Each link supplies zero-based record indices, one-based `heading_lines` and one-based field `line_pairs`. Each embedding's evidence records its role and exact original lines under `location`. The two sides can have different lengths. Keep each side within 256 fields plus one heading per record and 100,000 characters in total. The 4,096 character limit applies to every line.

Preview sizes the fields under `planning.cost_review.alignment` and the extra headings under `alignment.headings` in that cost review. Each pass charges one step per 16 lines rounded up independently for each file, plus a single alignment step per request. With 32 records and three fields per side, the mandatory path costs 17 steps and the optional review costs 12 more. Full-list competition can make review expensive even for a single unresolved pair.

### Screen explicit measurements during alignment

Set `alignment_guard` to `quantities` with `alignment_unit` set to `line`. Use `reciprocal` or `consensus` for individual lines, or `record_review` for record headings. This screen is experimental and uses no extra model. Remove the guard to restore the previous behaviour. For example, place this object in `inputs` when calling `align` on two TXT grants.

```json
{
  "alignment_unit": "line",
  "alignment_mode": "reciprocal",
  "alignment_guard": "quantities"
}
```

The screen compares signed decimal values in dimensions found on both sides. It preserves repetitions and ignores order. It treats `1.5 km`, `1,5 km` and `1500 m` as equivalent. A line with `5% and 15%` conflicts with one containing only `5%`. A conflict removes the proposed pair without assigning either endpoint elsewhere. For record review, the check runs on the headings before either field pass. The second encoder cannot restore a vetoed pair. Losing every proposal causes an abstention with `insufficient_alignment_support` and no returned locations.

| Dimension | Recognised suffixes |
|---|---|
| Percentage | `%`, `percent`, `per cent`, `por cento` |
| Length | `mm`, `cm`, `m`, `km` |
| Mercury column | `mmHg`, `cm Hg`, `m Hg` |
| Water column | `mmH2O`, `cm H₂O`, `m H2O` |
| Mass | `mg`, `g`, `kg` |
| Volume | `mL`, `ml`, `L` |
| Time | `ms`, `s` |

Use ungrouped decimals with at most 18 integer digits and nine fractional digits. Three places after a separator can indicate thousands, so the screen skips that dimension unless the integer part is exactly zero. Currency, scientific notation, dates, rates, contextual meanings and quantities written as words are outside its scope. It cannot infer whether two values refer to the same entity, or catch a swap of two values within one dimension.

The reader also accepts a hyphen in a modifier such as `12-cm tube`. Column units accept a space or `de` before the fluid symbol. They compare only within the same fluid. A slash-separated reading such as `110/70 mm Hg` leaves the mercury column unchecked while other lengths on the line remain comparable. This check does not interpret readings or assess their significance.

Read `result.quantity_check` for the number of proposals, the counts with and without a shared comparable dimension, and conflicts with one-based source and target lines and dimension names. In record review these figures refer to all reciprocal heading proposals, before field support. Uncompared pairs remain eligible. A surviving pair has no guarantee of equivalence. Critical requests remain unavailable for this capability.

## Independent anomaly windows

Use `inputs.anomaly_windows` in a standalone `detect_anomalies` request for independent matrices. Each matrix has 10–1024 rows and up to 32 channels. The temporal detector requires at least 32 rows per window. Up to 16 windows and 32 768 numbers are accepted per request. Supply either this collection or a single `matrix`. The online `latest` mode is unavailable for independent windows.

Each window gets a fresh fit or temporal context, consumes one step and shares the same total deadline with the others. Both preview and the output report `window_sizes`. Scores follow the concatenated row order. Anomaly indices are zero-based in that order. Subtract the sum of preceding window sizes to obtain a local index. The engine rejects a malformed collection before running any detector.

For long passages the default `alignment_overflow="reject"` keeps the encoder's token limit. The opt-in `"pool"` mode is available for experimental adaptive alignment. If the tokenizer rejects an overlong passage, the worker divides it near the middle, preferring whitespace, and retries each part. Each original passage retains its offsets. Every fragment contributes its unmasked hidden states, including any repeated role prefix and special tokens, to one normalized vector. Up to 16 fragments are allowed per passage under the existing deadline. Other inference errors propagate. This mode has a distinct representation ID and records the fragment counts in embedding evidence. Direct `embed` calls retain the original limit.

## Forecasting with asymmetric alert costs

For an experimental cost-sensitive forecast, pass `inputs.forecast_mode="capacity_cost"` with `capacity`, `period`, `horizon` and `alert_costs`. For example, `{"false_alarm":1,"miss":5}` assigns the cost of five false alarms to one missed excess. Both weights are integers between 1 and 1,000,000. The default forecast mode remains `rolling`.

Supply at least six complete cycles of regularly spaced history and a horizon no longer than the period. The engine scores a single strict capacity exceedance per horizon at three to eight previous matching phases. It compares five deterministic predictors with the equal-weight combination of level transfer and analogs. Ties use peak absolute error, point absolute error, then the order shown in preview. Both `forecast` and `capacity_plan` reuse the selected projection. Inspect `alert_selection` for the costs, zero-based historical forecast origins, candidate losses, observed excess count and selected method. A cost of zero on a small history is weak evidence, especially if that history contains no excess. Scenario bounds do not enter the selection. Critical requests still require an independent verifier.

`alert_selection.miss_to_false_alarm_interval` reports the positive ratios of miss cost to false alarm cost that would select the same predictor on the supplied history. Bounds are rational strings. A null upper bound means no upper limit. The inclusion flags account for all tie breakers. A lower bound of zero is always excluded. A wide interval can result from very few validation windows, including windows with no observed excess. It describes sensitivity to prices, not predictive confidence.

## Optional ordered admission

For continuous contention, set `MODEL_POOL_QUEUE_MS` to an integer from 1 to 20000 on all cooperating server launchers and leave `MODEL_POOL_WAIT_MS` at 0. Both default to zero. Discovery reports `admission.queue_ms`. The client cannot request a longer wait. A positive value enables ordered waiting per slot in the trusted local store. Changing either setting changes the profile fingerprint. Drain existing requests and restart with the queue setting unset to restore previous behavior.

Each slot allows at most 16 registered waiters. The order begins when a waiter registers under a short lock. Time spent registering and waiting consumes the original request deadline. On timeout, cancellation or process exit, the next waiter can proceed without a coordinator. The server checks grants again before execution. A full queue or an expired admission window returns retryable `busy` with no steps charged. A shorter request deadline or cancellation takes precedence. Retries register anew.

Tickets are empty temporary files under `execution.queue` or `native.queue`. The registration lock persists. After a crash an unlocked, empty ticket may remain and is skipped. Use a local Linux filesystem with advisory locking. Ordering applies to registered waiters on the same slot. Direct administrative calls, launchers with ordering disabled and requests that have not yet registered are outside this ordering. Admission cannot preempt a long-running job or guarantee equal service across clients that submit different numbers of concurrent requests.

## Video sampling and timestamps

`analyze_video` defaults to `inputs.video_sampling="adaptive"`. For frequent cuts try `"uniform"`. It takes the first available probe in each of 24 equal time bins. Cut detection runs separately in both modes. Very short clips, missing frames or inaccurate container durations can reduce coverage. Check `sampling.span_seconds`, `sampling.first_skipped_at_limit`, `last_probe` and the timestamps of returned events. The last probe can be much later than the last frame read by OCR.

`speech_indices` refer to the half-open speech intervals containing the event timestamp. The evidence now includes both the event timestamps and the intervals. All positions are relative to the submitted clip. When dividing a long recording, retain the original presentation offset of each track and align the returned positions before comparing text across clips.

## Several connections per consumer

When distinct consumers use different numbers of concurrent connections, ordered waiting alone gives each connection a place. A trusted launcher can opt into `MODEL_POOL_QUEUE_PER_CONSUMER=1` with a positive `MODEL_POOL_QUEUE_MS` and a configured `MODEL_POOL_CONSUMER`. Discovery reports `admission.queue_per_consumer`. Keep both settings consistent across launchers serving the same store. Profile fingerprints include the new option. To revert, drain both slots and restart with the variable unset.

This setting serializes access to each slot by consumer before registering in the shared queue. The consumer holds its turn until execution finishes. Extra requests line up separately in their own consumer queue with at most 16 registered waiters. Both waits use a single expiration and remain subject to the original request deadline and cancellation. The local store keeps empty lock files and queue directories indexed by a digest of the configured name. Treat this metadata as private. Distinct connections of a trusted consumer must share a launcher identity. The setting cannot enforce fairness against a caller who controls the launchers.

### Startup and local notifications

Both `model-pool-mcp` and `model-pool serve` check that a worker thread can send one byte through a private Unix socket pair. This local mechanism wakes the event loop. No network address, user input or model is involved. If the check fails, the process exits with status 1 and prints `stdio_unavailable` on stderr before accepting a request. Check the launcher's thread and local socket permissions. Keep stdout reserved for MCP. Retain the first error separately from any timeout while closing the client. A successful startup check cannot detect later permission changes.

### Descoberta por stdio

A ferramenta `capabilities` conserva o campo `storage_path` com valor nulo mesmo sem `MODEL_POOL_CONSUMER`. A CLI administrativa local sem identidade continua a apresentar o caminho em `capabilities`. Para separar autorizações entre consumidores, configurar uma identidade por lançador. Ocultar o caminho não substitui a separação de permissões.

### Fórmulas em documentos

O contrato `analyze_document` declara que a leitura de fórmulas não está disponível. Quando o extrator deixa marcadores explícitos, o MCP conserva o texto e devolve `partial`, código `formula_not_decoded`. O campo `undecoded_formula_markers` conta os marcadores na conversão, incluindo texto além do corte de 100 000 caracteres. Um valor zero não confirma a completude. Confirmar no original qualquer valor que dependa de uma fórmula. Um prefixo entregue contendo apenas comentários ou marcas de formatação é recusado.
## Offline qualification review

Use `model-pool qualification CONTROL_A CANDIDATE_A CONTROL_B CANDIDATE_B` with paths to sealed local records from two independent origins. Each file name is the digest of the canonical record followed by `.json`. Keep controls first in each pair. The report never edits profiles. A zero CLI exit means the report was computed. Check `review.ready_for_review`, `review.blockers` and the paired costs before interpreting any gain.

In the development build, a failure in a candidate or control blocks the evidence even when its accepted decisions have high precision. A documented abstention is a separate outcome. A zero total duration does not establish a measured cost. A total below p95 makes the record inconsistent. Comparing pairs measured with different evaluators yields `mixed_evaluators` and suppresses their combined gains. A visible hash proves record identity only within a trusted collection.

The [cross-application review](../benchmarks/readiness.md#transferência-das-candidaturas-em-revisão) also checks whether the evidence extends to the measured perturbations. Inspect the reference and the limits for each origin. A clean point comparison does not imply support when expected items are missing. No model or team is enabled by this check.

### Compare the cost of errors across origins

The development CLI accepts a configuration name and a complete set of paired records. In this example each origin has records for the same three configurations, including one named `adaptive`. The order of files does not matter.

```sh
model-pool qualification --error-cost-range adaptive \
  "$A_SINGLE" "$A_FULL" "$A_ADAPTIVE" "$B_SINGLE" "$B_FULL" "$B_ADAPTIVE"
```

An omission costs one unit. For each nonnegative integer error price the loss is the number of withheld decisions plus that price times the number of mistakes. The report computes inclusive bounds using integer arithmetic. `no_worse` allows ties with any control. `strictly_better` requires a positive saving against every control in every origin. A null interval means no price works. A null upper bound means no upper limit. Inspect the results by origin and control to see which comparisons narrow or eliminate the common range.

Use separate calls for evaluation and diagnostic records. Incomplete grids, changes in configuration, duplicate observations, mixed targets, missing decision counts and execution failures are rejected. The result is descriptive. Check each record's blockers, coverage and actual computation time separately. An interval cannot authorize a promotion.

### Compare recovered decisions and new errors

The development CLI accepts a control and a candidate on the same population. Assign an omission a cost of one and supply a nonnegative integer for the cost of a wrong decision. Use records where each eligible case has a correct decision, an incorrect decision or no accepted decision. Incomplete counts and execution failures are rejected.

```sh
model-pool qualification --marginal 10 "$CONTROL" "$CANDIDATE"
model-pool qualification --marginal 10 "$CONTROL" "$CANDIDATE" "$TRANSITIONS"
```

Positive `cost.savings` favours the candidate. A nonnegative crossing price appears as a fraction in `cost.break_even`, with the side on which the candidate is cheaper. It is null when no single nonnegative crossing exists. Compare computation time and memory separately. This analysis never grants approval or changes the default.

The two records alone establish net changes and possible ranges. For example, two methods with ten correct predictions each may have succeeded on different cases. Without paired evidence, `gained` and `lost` stay null. To measure them, an evaluator can call `Transitions.aggregate(control, candidate, observations)` from `model_pool_mcp.marginal`. Each observation contains a unique private case digest and the two outcomes in control-first order. Use `correct`, `wrong` or `withheld`. Save `table.model_dump_json()` in a file named `table.key` followed by `.json`. Keep case identifiers and source text private.

The table binds both records and both margins. Rows represent the control and columns represent the candidate. The pairing digest allows the evaluator to check a reconstruction locally. Matching margins alone cannot authenticate who collected the data. Use a trusted collection and reproduce the pairing before relying on it. See the [SciQ comparison](../benchmarks/results/sciq-marginal.json) and [local audit](../benchmarks/paired_decisions.py).

### Replay selective review

The development CLI can measure when a second decision would help. Pass two complete experiments in control, candidate order and a sealed receipt.

```sh
model-pool qualification --escalation 10 "$CONTROL" "$CANDIDATE" "$PAIRS"
```

Each error costs ten omissions in this example. The report compares loss against each method and against withholding everything. A positive saving favours the simulated policy. `candidate_cases` counts cases routed to the second method. Its worker count, latency and resource limits still need a live trial.

| Policy | When to consult the second method | What to deliver |
|---|---|---|
| `fallback_on_withheld` | First method withheld | First answer if present, otherwise the second |
| `replace_on_accept` | First method answered | Second answer, including its refusal |
| `require_agreement` | First method answered | First answer only when the second chose the same answer |

A version 1 transition table supports the first two policies. Its agreement result is `null` because two errors can be different predictions. To measure agreement, build a version 2 receipt with `DecisionPairs.aggregate(control, candidate, observations)` from `model_pool_mcp.marginal`. Supply a unique case digest, the two outcome labels and the two answer digests for every case, in that order. Use `None` for a withheld answer. Define equivalence before scoring. Include the evidence location in the answer digest if the location is part of the decision. Hash the canonical identity with `qualification.seal`. Save `receipt.model_dump_json()` as `receipt.key + ".json"`.

The receipt holds aggregate counts and digests. Rebuild it from the original observations to check the evaluator's pairing and equality judgements. The CLI checks file identity, experiment compatibility, margins and bounds. It cannot infer whether two methods share the same inputs or errors. No policy is enabled by this command.

### Find the least expensive sufficient configuration

The development CLI compares local measurements without starting a worker or editing a routing profile. Supply one sealed record for each configuration on each origin. For example, with two configurations A and B on two applications and a score to maximize, run

```sh
model-pool qualification \
  --select '{"score_limit":0.8,"minimum_coverage":0.5,"max_p95_ms":10000,"max_peak_mib":2048}' \
  "$A_FIRST" "$B_FIRST" "$A_SECOND" "$B_SECOND"
```

Set `score_limit` in the metric's native units. It is a minimum for scores to maximize and a maximum for losses. Set `minimum_coverage` between zero (exclusive) and one (inclusive). Coverage is accepted decisions divided by eligible cases. Latency and peak memory limits are optional and apply to observations on each origin. They do not predict request latency or reserve resources.

The records must describe the same engine, evaluator, protocol, hardware, request budget, channel, task, language, domain, difficulty, risk, metric and direction. Keep participant revisions and settings fixed per configuration. Within each origin the populations and preregistration must match. Different origins must have distinct datasets, partitions and evidence. The CLI rejects incomplete comparisons and duplicate observations.

Inspect `selection.target`, `selection.choice` and the per-origin reasons in `selection.options.*.rejected`. A choice requires at least two origins and a pass on every origin, including the precision, trace and critical verification checks. Among the survivors the CLI minimizes total observed milliseconds over the supplied workload. Exact ties use the configuration name. A null choice carries a reason. Check that the supplied alternatives include the appropriate controls. The report can describe historical engines, so a choice alone never establishes current availability or a promotion. See the [transfer audit](../benchmarks/qualification-060.md#escolha-pelo-menor-tempo-observado).

### Check a choice against a second scenario

Use `qualification --stress` when every method on each origin also has one linked diagnostic partition. For example, compare complete catalogues with a second view where some translations are missing.

```sh
model-pool qualification \
  --stress '{"score_limit":0.8,"minimum_coverage":0.5}' \
  "$A_FIRST" "$B_FIRST" "$A_SECOND" "$B_SECOND" \
  "$A_FIRST_MISSING" "$B_FIRST_MISSING" "$A_SECOND_MISSING" "$B_SECOND_MISSING"
```

The order is immaterial. Pair an `evaluation` record with a `diagnostic` record for every method and origin. Both must identify the same source, universe, configuration, preregistration, engine, evaluator and comparison conditions. Use separate partitions and evidence for the two views. The eligible population may change in a diagnostic, provided all alternatives share its exact scope. Run separate comparisons for different types of perturbation. Verify the scenario and completeness of the input set against the study plan. The aggregates alone cannot establish independence or detect an omitted source.

`selection.evaluation_choice` shows the cheapest method passing the original evaluation. Use `selection.choice` for the outcome after checking both views. The diagnostic can exclude a method but cannot supply another independent origin, rescue a failed evaluation or reduce the measured cost of the main workload. Every gate including any critical proof applies in both views. See `stress_records`, `stress_total_ms` and reasons beginning with `stress.` in each option. A `stress_veto` means every otherwise eligible alternative failed at least one diagnostic. These offline comparisons leave runtime profiles unchanged.

### Test whether the recommendation depends on one origin

Use `qualification --transfer` with the same limits and paired records as `--stress`. Include at least three distinct origins so that two or more remain for each choice. For example, with two configurations, supply both views for all three applications.

```sh
model-pool qualification \
  --transfer '{"score_limit":0.8,"minimum_coverage":0.5}' \
  "$A_FIRST" "$B_FIRST" "$A_SECOND" "$B_SECOND" "$A_THIRD" "$B_THIRD" \
  "$A_FIRST_MISSING" "$B_FIRST_MISSING" "$A_SECOND_MISSING" "$B_SECOND_MISSING" \
  "$A_THIRD_MISSING" "$B_THIRD_MISSING"
```

Read `selection.stress_choice` for the full comparison and `selection.transfer` for the checks. Each check excludes both views of one origin before choosing among **all** methods on the remaining origins. It then scores the chosen method against the omitted origin. A `pass` meets every requirement on both views. A `fail` includes the violated limits in `issues`. A refusal is `missed` when some method would have passed locally and `defer` when none would. A successful choice can still cost more than the fastest eligible method on that origin. The difference in `excess_ms` uses only evaluation time.

The optional mode keeps the full recommendation in `selection.choice` only if every check passes with the same method. Look for `insufficient_transfer_origins`, `transfer_failure` or `unstable_choice` when it withholds an answer. Removing an origin cannot turn an empty full recommendation into a choice. These folds reuse observations. They can challenge an offline recommendation but cannot establish that it will generalize to a new consumer or authorize automatic routing.

### Price the time spent reducing errors

Use `qualification --tradeoff` with the same paired records when the recorded score is a **mean loss per case**. The caller must declare the metric by name and supply the milliseconds worth spending to save one unit of total loss. Check the evaluator's definition before using this option. The CLI checks the name, direction and nonnegative scores. It cannot infer whether a score is additive. F1, accuracy, percentiles and already summed losses are unsuitable.

```sh
model-pool qualification \
  --tradeoff '{"mean_loss_metric":"loss_per_source_10","ms_per_loss_unit":1000,"score_limit":0.5,"minimum_coverage":0.5,"max_p95_ms":6000}' \
  "$A_FIRST" "$B_FIRST" "$A_SECOND" "$B_SECOND" \
  "$A_FIRST_MISSING" "$B_FIRST_MISSING" "$A_SECOND_MISSING" "$B_SECOND_MISSING"
```

In this example an incorrect link costs ten and an omitted available translation costs one. The review values one avoided omission at one second and one avoided error at ten seconds. These are illustrative values. The observed p95 limit is an eligibility check on each origin and view. Runtime request limits still apply separately.

The reference in `selection.fastest_choice` is the cheapest option surviving `--stress`. For each remaining option, inspect `vs_fastest` by origin and partition. Multiply the decrease in mean loss by the number of cases to obtain `loss_saved`. The time value of that benefit minus the observed extra time is `net_ms`. Any increase in loss or negative net benefit on either view adds a `tradeoff_veto`. The final ranking maximizes total net benefit on evaluation partitions alone, breaking ties by measured evaluation time and name. The diagnostic only has veto power. Times are observations under the study load, with no guarantee for a future request. This command never applies the proposed choice.

## Provider dependencies and refused attempts

Discovery checks the complete dependency chain in the development build. An absent, disabled, unsupported or cyclic dependency removes its parent from the ready list. Request-specific exclusions can still deny a ready provider. Use `preview` with the actual policy to inspect the rejection and admissible alternatives.

An attempt refused by the provider selector can consume a step without loading a model. The reported load count preserves earlier work. A worker failure can leave `execution.models_loaded` unknown even when its error code matches a refusal. Keep a null value separate from a measured zero when calculating costs.

### Rank a small set of authorized images

The [offline image search example](../examples/offline_image_search.py) accepts an initialized MCP session and opaque file grants scoped to the same consumer and runtime directory. The caller creates and revokes the grants. Supply the query first and one to sixteen distinct candidates. Set the grant lifetime to cover the whole operation. Each image requires two sequential analyses and two previews. Each analysis is limited to one step, one thread, 55 seconds and 2,048 MiB. There is no shared deadline across the list.

```python
from examples.offline_image_search import search

result = await search(session, [query_ref, first_ref, second_ref])
if result["status"] == "ok":
    first_position = result["ranking"][0]
```

Position zero denotes the query and never appears in the ranking. The consumer orders by shared object categories using Jaccard similarity, then by cosine similarity, then by input position. When detection returns `empty_result`, the affected image uses vector similarity alone among candidates without shared categories. Other unavailable analyses stop the search. Mixed embedding representations are rejected. The result contains positions and a per-image trace. The example keeps vectors in memory during the call. Use this for exploratory retrieval only. A shared category does not establish that two photos show the same object.

For a short result list, the [selective consumer](../examples/selective_image_search.py) accepts the same grants and an analysis budget.

```python
from examples.selective_image_search import search

result = await search(session, [query_ref, *candidate_refs], k=1, max_analyses=8)
if result["status"] == "ok":
    first_position = result["ranking"][0]
```

Set `k` between one and the candidate count. With N images including the query, the consumer first needs N object detections. It computes vectors only for the query and members of tied groups that can affect the requested positions. This includes every member of a tie at the cutoff. If all relevant scores are unique, it makes zero vector calls. In the worst case it needs 2N analyses. Discovery and previews do not count towards `max_analyses`. The per-call limits above still apply.

An insufficient budget returns `abstain` with reason `budget` before starting the affected stage. Check the status before using the ranking. Equivalence with exhaustive search assumes stable inputs and valid comparable embeddings. The selective consumer cannot detect failures of analyses it skips. Neither example shares descriptors between requests.

### Review overlapping detections

Call the [box review example](../examples/box_review.py) only on a successful `detect_objects` result for one image. Preserve the response and its evidence alongside the review.

```python
from examples.box_review import review

if response["status"] == "ok":
    objects = response["result"]["objects"]
    suggestions = review(objects)
    for candidate in suggestions["review"]:
        compare = objects[candidate["position"]], objects[candidate["overlaps"]]
```

Positions are zero-based and refer to the original response. Within each label, a retained box with at least 0.5 intersection over union flags a later box in descending confidence order. Equal scores retain input order. The function neither edits the input nor loads a model. Nearby objects can overlap. Use the review list to inspect possible duplicates before dropping any detections. In the [COCO replay](../benchmarks/results/box-replay.json), dropping every flagged box would discard 587 true detections.

Handle `empty_result` explicitly. Earlier builds returned `error` for structured detection and `abstain` for diagnostic `ask`. In the development engine both return `abstain` when a completed model search has no matches. See the [cost and evidence contract](engine.md#completed-searches-without-a-match). Check the status, error code and failure trace before using results. Never turn a refusal into a successful object count of zero.

For image OCR, read `execution.no_matches` when `error.code` is `empty_result`. A strict structured abstention omits `result`. Diagnostic `ask` returns an empty object. Check status and evidence before consuming text. The [screen review example](../examples/screen_review.py) keeps a spoken mention separate from proof that a page is visible.

### Review possible missing entities

The [optional example](../examples/entity_review.py) compares spans from a successful `extract_entities` call with a local lexicon. Use the same, unchanged string for both methods. Align the names of the classes before comparison. An interval ends just before the character at its end offset. For a batch, select only entities with the appropriate `text_index` before reviewing a single text.

```python
from examples.entity_review import review, supported_terms

# Each source is an annotated example with the same dictionary applied to it.
sources = [
    ("Lia chegou", [(0, 3, "person")], [(0, 3, "person")]),
    ("Vi Lia", [(3, 6, "person")], [(3, 6, "person")]),
]
terms = supported_terms(sources)
text = "Rui viu Lia"
model_spans = [(0, 3, "person")]
dictionary_spans = [(8, 11, "person")]
groups = review(text, model_spans, dictionary_spans, terms)
assert groups["supported_gap"] == [(8, 11, "person")]
```

The example keeps agreement, conflict and two kinds of gaps separate. A supported gap has at least two distinct correct examples, no competing class in the annotations and no incorrect proposal for that term and class in the supplied training texts. It still needs review. More than one overlapping model span makes even a matching dictionary proposal a conflict. The local dictionary and the original evidence stay with the consumer. Model weights stay unchanged. Do not assign the model's evidence IDs to dictionary additions. The [English replay](../benchmarks/results/entity-gaps.json) found errors even when both sources agreed.

### Limit the number of suggestions for review

Use [the queue example](../examples/entity_queue.py) with the same spans and term set as above. Each row represents one source text. Preserve the row order and keep the original model and lexicon evidence with the caller.

```python
from examples.entity_queue import suggestions

pending = suggestions(
    [(text, model_spans, dictionary_spans, terms)],
    limit=1,
    priority="supported",
)
assert pending == [{"row": 0, "span": (8, 11, "person"), "supported": True}]
```

The limit counts individual proposals. Choose `source` for reading order, `supported` to see dictionary terms with prior support first, or `spread` to visit different rows before returning for a second proposal. The latter uses prior support within each round. The queue skips conflicts and existing detections, and never modifies a response. Returning no suggestions means there is nothing to show under that rule and limit. It does not certify the underlying text. No proposal is an accepted decision. A short queue can still contain errors.

### Measuring unsupported requests offline

In the development build, provide two sealed experiment files from the same evaluator, evidence, preregistration and configuration. Use the supported slice first.

```bash
model-pool qualification --open-set 10 "$SUPPORTED" "$UNSUPPORTED"
```

The slices must exhaust the declared population. Each must cover all its eligible cases. Use separate partition digests. The evaluator is responsible for proving disjoint membership locally. These aggregates can validate counts and identities only.

* The first record has metric `loss_per_source_10`, direction `min`, zero failures and explicit decision counts. The stored score is ten times the number of incorrect proposals plus omitted supported requests, divided by supported cases.
* The second has metric `unsupported_false_rate`, direction `min`, no decision block and the exact fraction of unsupported requests receiving any proposal. Keep full precision so the count can be recovered uniquely.
* The argument prices an error for the new report. It may be any nonnegative integer. The price affects total loss only. Withholding a supported request costs one. Withholding an unsupported request costs zero.

`pooled.precision` divides correct proposals by **all** proposals, including those outside the catalogue. It is null if nobody received a proposal. `pooled.coverage` uses all requests. The observed 98% flag carries no permission to change routing. The [sensitivity calculation](engine.md#unsupported-requests-in-a-review-queue) holds response rates fixed. Check its assumptions against actual traffic before interpreting a change in the share of unsupported requests.

### Combining private rankings in one call

The development build accepts caller-supplied rankings under `rerank`. Keep the query, passages, labels and index in the consumer. Each list must refer to the **same query and corpus order**. Bind those together with a private digest. Compute the digest independently for each index from a canonical description that includes the corpus revision and ordered item identifiers. A matching digest is a consistency check. It cannot authenticate the producer.

```python
from model_pool_mcp.qualification import seal

# The example assumes both providers already use the same local order.
scope = seal(["collection-v1", ["a", "b", "c", "d", "e"], "query-17"])
inputs = {
    "retrieval_mode": "rank_fusion",
    "rank_fusion": {
        "size": 5,
        "lists": [
            {"scope": scope, "positions": [3, 1, 0]},
            {"scope": scope, "positions": [4, 1, 2]},
        ],
        "limit": 3,
        "reserve": True,
    },
}
request = {"capabilities": ["rerank"], "inputs": inputs, "policy": {"max_steps": 1}}
```

Send `{"request": request}` to MCP `preview` and `analyze` or send the JSON request directly to `model-pool analyze`. For `ask`, supply the same inputs with “Reordena as listas” or “Rerank the lists”. The example returns positions 1, 3 and 4. Each result includes contributing list ranks and a flag for protected membership. The names `list_00`, `list_01` and so on indicate input order. Neither corpus contents nor model credentials are required.

Use 2–16 lists of at most 16 distinct zero-based positions each. Empty lists supply no votes. All empty lists lead to abstention. The default limit is eight and the maximum is sixteen. When enabled, reservation requires enough room for at least one place per supplied list. The operation costs one native step. Charge upstream searches separately. Only standard-risk experimental review is supported. Keep the scope digest private.

### Checking whether to call a second ranker

Use this optional check when a human review queue takes a proposal **only if all of the first eight results have the same label**. Keep the labels local. Give each distinct label in the first list an integer from 0 to 15. Use the same integer at every occurrence of a label and keep the order of the supplied positions.

```python
from model_pool_mcp.qualification import seal

scope = seal(["catalogue-v3", list(range(100)), "query-19"])
inputs = {
    "retrieval_mode": "rank_fusion",
    "rank_fusion": {
        "size": 100,
        "lists": [{"scope": scope, "positions": list(range(8))}],
        "limit": 8,
        "reserve": False,
        "unanimity_groups": list(range(8)),
    },
}
request = {"capabilities": ["rerank"], "inputs": inputs}
```

In this example `analyze` reports `method=unanimity_bound`, `prefix_upper_bound=3` and `skip_second=true`. Withhold the proposal and save the second lookup. If the check returns false, call the second provider and submit both rankings without `unanimity_groups`, keeping the scope, first list, limit and disabled reservation unchanged. Then apply the consumer's normal vote. Each request costs one native step in addition to provider costs. Validate the response before acting on it, as in [the example consumer](../examples/unanimous_review.py).

Use exactly two equally weighted reciprocal rankings. A majority vote, a third list, reserved places or filtering the ranking before taking its prefix can invalidate the [bound](engine.md#when-unanimity-is-impossible). The check supplies no predicted category or authority for a critical decision.

### Checking reserved places before the next lookup

For a standard-risk experimental review with reserved places, send the protected prefixes of the rankings already available. Fix the number of providers in advance. This example asks whether eight entries could still agree after consulting the third provider.

```sh
model-pool analyze <<'JSON'
{
  "capabilities": ["rerank"],
  "inputs": {
    "retrieval_mode": "rank_fusion",
    "rank_fusion": {
      "size": 30, "limit": 8, "reserve": true, "total_lists": 3,
      "lists": [
        {"positions": [13, 5], "scope": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"},
        {"positions": [5, 11], "scope": "dddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddddd"}
      ],
      "protected_groups": [0, 0, 0, 1]
    }
  }
}
JSON
```

The result has `method=reserved_unanimity`, `quota=2`, `protected_count=3`, `remaining=1`, `skip_remaining=true` and `reason=protected_conflict`. Position 5 occurs twice and counts once. Withhold the proposal and skip the last provider. A catalogue shorter than the required length gives `small_corpus`. Each check costs one native step and returns no ranking.

If the check returns false, keep looking. Once all lists are available, send the complete lists in their original provider order, including empty lists. Keep the scope, size, reservation and limit unchanged. Omit `protected_groups` and `total_lists` for this final fusion. Apply the full vote on distinct, consistent examples locally. See the [proof and assumptions](engine.md#unanimity-with-reserved-places) and the [consumer with response checks](../examples/reserved_review.py).

### Choosing a rule for human review

The development CLI compares pairs of sealed experiment records on a single observed population. Supply the supported loss record first and the unsupported false rate second for each rule, just as for `--open-set`. Keep the original digest filenames.

```sh
model-pool qualification --review '{"error_cost":10,"minimum_coverage":0.30}' \
  "$SINGLE_SUPPORTED" "$SINGLE_OUTSIDE" "$TEAM_SUPPORTED" "$TEAM_OUTSIDE"
```

This example requires a proposal on at least 30% of all requests. Precision must reach 98% across **all** proposals. A wrong proposal costs ten units here, a missed supported request costs one, and correctly withholding an unsupported request costs zero. An option must beat withholding every request. Inspect `options` for exclusion reasons and qualification gaps. A null `choice` is a valid result.

Optional positive limits `max_p95_ms` and `max_peak_mib` apply separately to both records of each pair. A requested measurement must be present. The peak limit is an integer. A declared resource allowance or the measured cost of one pipeline stage cannot replace a missing measurement for the full path.

If the catalogue may cover a smaller fraction of future requests, specify `max_unsupported_percent` as an integer from 0 to 100. For example, this command also checks the quality gates when up to 40% of requests have no supported answer.

```sh
model-pool qualification --review '{"error_cost":10,"minimum_coverage":0.30,"max_unsupported_percent":40}' \
  "$SINGLE_SUPPORTED" "$SINGLE_OUTSIDE" "$TEAM_SUPPORTED" "$TEAM_OUTSIDE"
```

Look under `options.<rule>.stress` for projected precision, coverage and the comparison with withholding at each endpoint. The planner retains every observed check and ranks surviving options by observed loss. This projection assumes unchanged response rates within the two groups. A rise in novel or harder requests within either group can invalidate it. If the upper bound is 100%, withholding all requests costs zero there and no rule can strictly improve on it.

The command runs locally and reads aggregate records only. Use its result to plan a human review experiment. It cannot change a profile, execute requests or authorize automated decisions. See [selection criteria](engine.md#offline-review-selection).

### Checking catalogue support before inference

The project example [SupportVote](../examples/support_vote.py) can rule out a unanimous proposal before the first lookup. Count each normalized text once and discard it from the support count if it carries conflicting labels. Keep the original positions and all examples in the retrieval index. Dropping weak classes from the index could manufacture agreement.

```python
from examples.support_vote import SupportVote

review = SupportVote(examples, labels)
if review.eligible:
    # Each provider returns up to eight positions from the same catalogue.
    proposal, calls, reason = review.cascade(provider(query) for provider in providers)
else:
    proposal, calls, reason = None, 0, "insufficient_support"
```

The check depends only on the current catalogue. Rebuild it when examples or labels change. With the default rule a label needs at least eight distinct uncontested texts. An empty set of eligible labels guarantees zero coverage, so withhold and report the gap. A nonempty set only makes unanimity possible. The experimental `required=3` option changes the voting rule and needs its own evaluation. Neither rule authorizes automated action. The [small catalogue trial](../benchmarks/qualification-060.md#apoio-técnico-com-poucos-exemplos-por-categoria) compares both thresholds.

### Plan a timed sound review

The [local example](../examples/sound_review.py) takes an ordered JSON list of authorized local paths and positive integer priorities. From the project root, use a Python environment with this development package, PyAV and OR-Tools. For example, with three existing local recordings, supply the list on stdin.

```sh
MODEL_POOL_CONSUMER=review python -m examples.sound_review --percent 40 --slots 2 <<'JSON'
[
  {"path":"first.wav","priority":8},
  {"path":"second.mp3","priority":5},
  {"path":"third.oga","priority":3}
]
JSON
```

A clip uses one 100 ms unit for every started tenth of a second and one extra unit. The available time is 40% of the combined cost rounded down. The selection includes at most two recordings. Only the order of the local list identifies each recording in the output, starting at zero. Each evidence ID belongs to the accompanying request. A refusal with `no_clip_fits` means even the shortest item exceeds the budget. The example expects a single audio stream per file, accepts at most 100 files and reads up to 64 KiB of input JSON.

The [bounded client](../examples/bounded_client.py) processes one call at a time, with a default deadline of 30 seconds per call including discovery when needed. It has separate close, terminate and kill waits of one second each. After a lost response it treats the result as unknown and never replays the request automatically. The next explicit call checks the new session's contracts and admission policy before dispatch. Consumers must assess the consequences of an interrupted request independently.

## Sharing one text encoder load across batches

In the development build, a consumer can submit up to four text batches to `embed` in one request. Use this for a collection that shares one embedding role and one deadline. Each batch contains one to 16 nonblank texts. The limits are 12,000 characters per text and 192,000 characters in total. The model's token limit still applies to every text. Keep ordinary single-batch clients on `texts`.

```json
{
  "capabilities": ["embed"],
  "inputs": {
    "embedding_role": "passage",
    "embedding_batches": [
      ["Water levels rose overnight.", "The east path is closed."],
      ["Access via the north gate."]
    ]
  },
  "policy": {"max_steps": 2, "max_threads": 1}
}
```

Pass the same request to `preview` and `analyze`. Expect `planning.embedding_batch_sizes` equal to `[2, 1]` and two required steps. The worker loads one encoder and returns a flat list of three vectors. The first two correspond to the first group in input order. Check `result.batch_sizes`, `result.representation_id` and the evidence location before updating an index. Keep separate indexes for different representation IDs. A failure in any group fails the whole operation. No model or result is kept for the next request.

Use a separate request for each role or provider. Combining the grouped input with another goal or file is unsupported. The `ask` instructions “Vetoriza os textos” and “Embed the texts” also accept the grouped input. A complete four-batch result may exceed one megabyte before transport framing. Check client response limits when choosing the group size.

### Rehearsing the grantwatch package with a temporary installation

This section documents an earlier revision. Use the corresponding checkout for these historical checks. For the current package see [the claim batch rehearsal](#rehearsing-the-claim-batch-package).

Use the [receipt checker](../benchmarks/grantwatch_delivery.py) on the trusted checkout. It links the [clean installation](../benchmarks/results/offline-grantwatch.json), reconstructed archives, source files, tests, [store fingerprints](../benchmarks/results/stores-grantwatch.json) and the existing four regression profiles. Supplying a wheel also checks the actual bytes and every member. The prior baseline and this development wheel both declare 0.5.1.

```sh
.venv/bin/python -B benchmarks/grantwatch_delivery.py
.venv/bin/python -B benchmarks/grantwatch_controls.py | cmp - benchmarks/results/controls-grantwatch.json
```

For a fresh Linux CPython 3.12 trial, keep the trusted private bundle, baseline, models, project dependencies and system executables available. Use a new directory per run. The [driver](../benchmarks/clean_rehearsal.py) takes an exclusive project lease and a shared bundle lock, verifies the 130 archives before and after the trial, limits each CLI and stdio probe to 30 seconds and runs the existing offline installation procedure. The fresh environment and private cache live only for that trial. Logs, source snapshot and evidence stay in the output directory.

```sh
set -eu
umask 077
base=artifacts/benchmarks
wheel=model_pool_mcp-0.5.1-py3-none-any.whl
out="$base/v1/rehearsal-$(date -u +%Y%m%dT%H%M%SZ)"
parent=$(stat -Lc %i /proc/self/ns/net)
unshare --map-current-user --net .venv/bin/python -B benchmarks/clean_rehearsal.py \
  --parent "$parent" "$base/verified-full-7fdVps/bundle" "$out" "$base/v1/grantwatch/1/dist/$wheel"
cmp "$out/offline.json" benchmarks/results/offline-grantwatch.json
cmp "$out/rebuilt.json" benchmarks/results/rebuilt-grantwatch.json
.venv/bin/python -B benchmarks/grantwatch_delivery.py --wheel "$out/wheels/$wheel"
```

For the additional store check, use a second terminal during the live test suite. Set `run` to the exact temporary directory printed by the driver. This probe uses only the installed package and the two existing test stores. Compare the resulting `store-probes.json` in the output directory with `benchmarks/results/stores-grantwatch.json` after completion.

```sh
unshare --map-current-user --net env -i PATH="$PATH" LANG=C.UTF-8 HOME="$run" TMPDIR="$run" \
  HF_HUB_OFFLINE=1 OMP_THREAD_LIMIT=1 "$run/env/bin/python" -IB benchmarks/grantwatch_stores.py "$run"
```

Five early attempts with a different launcher stalled at the baseline handshake. Starting the namespace from the shell before launching the Python driver succeeded twice. The exact cause remains unresolved. A probe timeout fails the trial. This procedure exercises one host and pre-existing weights.

### Rehearsing the critical text package

The [textscan](../benchmarks/results/delivery-textscan.json), [CSV ordering](../benchmarks/results/delivery-roworder.json) and [adaptive claim](../benchmarks/results/delivery-claimpath.json) builds have separate historical receipts. Use each with its matching checkout.

### Rehearsing the claim batch package

This section requires the earlier claim batch checkout. See the [current package](#rehearsing-the-linear-verification-package) for the latest local rehearsal.

The [extension checker](../benchmarks/direction_delivery.py) first verifies the [current evaluation suite](../benchmarks/results/readme-direction.json) with 979 tests and its 63 linked files. It then recreates the original inventory of 969 tests in a temporary directory, using the same files except for the [ten additional checks](../benchmarks/test_direction.py). Both inventories must match their respective receipts. The engine test suite, source files and package stay in place.

On the matching checkout, verify the [source and regression evidence](../benchmarks/results/source-pairlimit.json) and the [delivery receipt](../benchmarks/results/delivery-pairlimit.json). Both the baseline and this development build declare 0.5.1. Identify the package by its SHA-256 digest. The first two checks can also run without the private wheel by omitting the `--wheel` argument.

```sh
set -eu
umask 077
base="$PWD/artifacts/benchmarks"
wheel="$base/v1/pairlimit/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
.venv/bin/python -B benchmarks/direction_delivery.py pairlimit_check --wheel "$wheel"
.venv/bin/python -B benchmarks/direction_delivery.py textscan_delivery --revision pairlimit --wheel "$wheel"
.venv/bin/python -B benchmarks/direction_delivery.py textscan_delivery --revision pairlimit --controls | cmp - benchmarks/results/controls-pairlimit.json
```

For a new local trial, use Linux with Python 3.12, the verified private bundle of 130 archives, baseline, local weights and system executables. Use a fresh output directory under the project on internal storage. The driver locks the bundle and project, checks the inventory and runs the store probes automatically before rollback. It retains logs and source evidence and releases its temporary installation and cache on exit.

```sh
out="$base/v1/pairlimit-trial-$(date -u +%Y%m%dT%H%M%SZ)"
parent=$(stat -Lc %i /proc/self/ns/net)
unshare --map-current-user --net .venv/bin/python -B benchmarks/direction_delivery.py clean_rehearsal \
  --revision pairlimit --parent "$parent" "$base/verified-full-7fdVps/bundle" "$out" "$wheel"
cmp "$out/offline.json" benchmarks/results/offline-pairlimit.json
cmp "$out/rebuilt.json" benchmarks/results/rebuilt-pairlimit.json
cmp "$out/store-probes.json" benchmarks/results/stores-pairlimit.json
.venv/bin/python -B benchmarks/direction_delivery.py textscan_delivery --revision pairlimit --wheel "$out/wheels/$(basename "$wheel")"
```

This procedure tests one host. The [21 negative controls](../benchmarks/results/controls-pairlimit.json) exercise the local evidence checker. Keep independent deployment and decision quality assessments separate.

### Checking incompatible linear equations

Use the development build with the math dependencies installed. This example has three equations in two unknowns.

```sh
model-pool analyze <<'JSON'
{"capabilities":["solve_linear"],"inputs":{"matrix":[[1,1],[1,-1],[2,0]],"values":[10,4,13]},"policy":{"risk":"critical","max_steps":2,"include_intermediate":true}}
JSON
```

The first two equations imply that twice the first unknown equals 14. The last equation gives 13. The response has `status: ok`, `consistent: false`, `solution: "EmptySet"` and null `rational_values`. Read the zero-based `result.verification.proof_rows` and corresponding rational strings in `proof_multipliers`. Here the multipliers are 1, 1 and −1. Adding the first two equations and subtracting the third cancels both unknowns and gives `0 = 1`.

The proof uses the decimal representations of the submitted numbers. Multiply each specified original row by its exact fraction and sum every column. All coefficients must vanish and the right-hand side must equal `proof_rhs`, always the string `"1"`. Use exact fractions when replaying it. Each numerator and denominator is bounded to 1,536 bits. The planner reserves a single verification step, with the possible methods under `verification_by_status`. Check the actual method in `execution.critical_checks`. An accepted contradiction uses `rational_contradiction`, a unique point uses `rational_substitution`. A missing proof, an inconsistent proposal or a consistent system with free variables cannot yield a critical decision.

### Rehearsing the linear verification package

On the matching checkout, verify the [source and regression evidence](../benchmarks/results/source-linproof.json) and the [delivery receipt](../benchmarks/results/delivery-linproof.json). Both the baseline and this development build declare 0.5.1. Identify the package by its SHA-256 digest. The first two checks can also run without the private wheel by omitting the `--wheel` argument.

```sh
set -eu
umask 077
base="$PWD/artifacts/benchmarks"
wheel="$base/v1/linproof/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
.venv/bin/python -B benchmarks/linproof_check.py --wheel "$wheel"
.venv/bin/python -B benchmarks/textscan_delivery.py --revision linproof --wheel "$wheel"
.venv/bin/python -B benchmarks/textscan_delivery.py --revision linproof --controls | cmp - benchmarks/results/controls-linproof.json
```

For a new local trial, use Linux with Python 3.12, the verified private bundle of 130 archives, baseline, local weights and system executables. Use a fresh output directory under the project on internal storage. The driver locks the bundle and project, checks the inventory and runs the store probes automatically before rollback. It retains logs and source evidence and releases its temporary installation and cache on exit.

```sh
out="$base/v1/linproof-trial-$(date -u +%Y%m%dT%H%M%SZ)"
parent=$(stat -Lc %i /proc/self/ns/net)
unshare --map-current-user --net .venv/bin/python -B benchmarks/clean_rehearsal.py \
  --revision linproof --parent "$parent" "$base/verified-full-7fdVps/bundle" "$out" "$wheel"
cmp "$out/offline.json" benchmarks/results/offline-linproof.json
cmp "$out/rebuilt.json" benchmarks/results/rebuilt-linproof.json
cmp "$out/store-probes.json" benchmarks/results/stores-linproof.json
.venv/bin/python -B benchmarks/textscan_delivery.py --revision linproof --wheel "$out/wheels/$(basename "$wheel")"
```

This procedure tests one host. The [21 negative controls](../benchmarks/results/controls-linproof.json) exercise the local evidence checker. Keep independent deployment and decision quality assessments separate.

### Rehearsing the worker identity package

On the matching checkout, verify the [source and regression evidence](../benchmarks/results/source-workeruid.json) and the [delivery receipt](../benchmarks/results/delivery-workeruid.json). Both the baseline and this development build declare 0.5.1. Identify the package by its SHA-256 digest. The first two checks can also run without the private wheel by omitting the `--wheel` argument.

```sh
set -eu
umask 077
base="$PWD/artifacts/benchmarks"
wheel="$base/v1/workeruid/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
.venv/bin/python -B benchmarks/workeruid_check.py --wheel "$wheel"
.venv/bin/python -B benchmarks/textscan_delivery.py --revision workeruid --wheel "$wheel"
.venv/bin/python -B benchmarks/textscan_delivery.py --revision workeruid --controls | cmp - benchmarks/results/controls-workeruid.json
```

For a new local trial, use Linux with Python 3.12, the verified private bundle of 130 archives, baseline, local weights and system executables. Use a fresh output directory under the project on internal storage. The driver locks the bundle and project, checks the inventory and runs the store probes automatically before rollback. It retains logs and source evidence and releases its temporary installation and cache on exit.

```sh
out="$base/v1/workeruid-trial-$(date -u +%Y%m%dT%H%M%SZ)"
parent=$(stat -Lc %i /proc/self/ns/net)
unshare --map-current-user --net .venv/bin/python -B benchmarks/clean_rehearsal.py \
  --revision workeruid --parent "$parent" "$base/verified-full-7fdVps/bundle" "$out" "$wheel"
cmp "$out/offline.json" benchmarks/results/offline-workeruid.json
cmp "$out/rebuilt.json" benchmarks/results/rebuilt-workeruid.json
cmp "$out/store-probes.json" benchmarks/results/stores-workeruid.json
.venv/bin/python -B benchmarks/textscan_delivery.py --revision workeruid --wheel "$out/wheels/$(basename "$wheel")"
```

This procedure tests one host. The [21 negative controls](../benchmarks/results/controls-workeruid.json) exercise the local evidence checker. Keep independent deployment and decision quality assessments separate.

For a trial without access to the project checkout or a user account database, use the [relocatable verification kit](../benchmarks/portable.md).

### Checking a binary rate

Use the [README example](../README.md) with the math extra on a build that advertises `contracts.estimate_rate.critical_values`. Provide 1–1,024 binary values explicitly and set `policy.risk` to `critical`. Budget one step for estimation and one for independent verification. File columns or series inferred from a prompt are outside this critical contract. A one-step budget fails before estimation.

For three successes in four trials the uniform prior gives Beta(4, 2). Check `mean_ratio` for `[4, 6]` and divide each pair of ticks in `interval_brackets` by `interval_scale`. The two pairs enclose the lower and upper quantiles separately. The [algorithm](engine.md#independent-bounds-on-a-binary-posterior) bounds each numerical error by 10⁻¹². The prior, independence and stable probability still need justification. Serial dependence in hourly readings can make an interval misleading even when the arithmetic is correct.

### Rehearsing the critical rate package

The [catalogue evaluation](../benchmarks/qualification-060.md#taxas-em-dois-catálogos-públicos) added eight benchmark tests after the clean installation. On the earlier checkout with the rate verifier and 1,000 evaluation tests, run `.venv/bin/python -B benchmarks/rateproof_snapshot.py` to verify the historical installation and all 21 controls. Optionally add `--wheel` with the local wheel path. The verifier restores the [earlier promotion test](../benchmarks/archive/test_promotion_review_rateproof.py.txt) in a temporary directory and omits the later registry test file. It checks the original suite digest and the current engine sources. The [catalogue evaluation receipt](../benchmarks/results/readme-registry.json) is separate.

On the original checkout with 992 evaluation tests, verify the [source and regression evidence](../benchmarks/results/source-rateproof.json) and the [delivery receipt](../benchmarks/results/delivery-rateproof.json). Both the baseline and this development build declare 0.5.1. Identify the package by its SHA-256 digest. The first two checks can also run without the private wheel by omitting the `--wheel` argument.

```sh
set -eu
umask 077
base="$PWD/artifacts/benchmarks"
wheel="$base/v1/rateproof/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
.venv/bin/python -B benchmarks/rateproof_check.py --wheel "$wheel"
.venv/bin/python -B benchmarks/textscan_delivery.py --revision rateproof --wheel "$wheel"
.venv/bin/python -B benchmarks/textscan_delivery.py --revision rateproof --controls | cmp - benchmarks/results/controls-rateproof.json
```

For a new local trial, use Linux with Python 3.12, the verified private bundle of 130 archives, baseline, local weights and system executables. Use a fresh output directory under the project on internal storage. The driver locks the bundle and project, checks the inventory and runs the store probes automatically before rollback. It retains logs and source evidence and releases its temporary installation and cache on exit.

```sh
out="$base/v1/rateproof-trial-$(date -u +%Y%m%dT%H%M%SZ)"
parent=$(stat -Lc %i /proc/self/ns/net)
unshare --map-current-user --net .venv/bin/python -B benchmarks/clean_rehearsal.py \
  --revision rateproof --parent "$parent" "$base/verified-full-7fdVps/bundle" "$out" "$wheel"
cmp "$out/offline.json" benchmarks/results/offline-rateproof.json
cmp "$out/rebuilt.json" benchmarks/results/rebuilt-rateproof.json
cmp "$out/store-probes.json" benchmarks/results/stores-rateproof.json
.venv/bin/python -B benchmarks/textscan_delivery.py --revision rateproof --wheel "$out/wheels/$(basename "$wheel")"
```

This procedure tests one host. The [21 negative controls](../benchmarks/results/controls-rateproof.json) exercise the local evidence checker. Keep independent deployment and decision quality assessments separate.

### Rehearsing the trace package

The [comparison](../benchmarks/results/trace-trial.json) checks planning and execution failures through CLI and MCP. The historical [rate package](#rehearsing-the-critical-rate-package) requires its own engine sources. The archived [delivery](../benchmarks/archive/textscan_delivery_rateproof.py.txt), [store probe](../benchmarks/archive/grantwatch_stores_rateproof.py.txt) and [installation](../benchmarks/archive/clean_rehearsal_rateproof.py.txt) scripts preserve the earlier checks.

On the matching checkout with 1,000 evaluation tests, verify the [source and regression evidence](../benchmarks/results/source-traceaudit.json) and the [delivery receipt](../benchmarks/results/delivery-traceaudit.json). Both the baseline and this development build declare 0.5.1. Identify the package by its SHA-256 digest. The first two checks can also run without the private wheel by omitting the `--wheel` argument.

```sh
set -eu
umask 077
base="$PWD/artifacts/benchmarks"
wheel="$base/v1/traceaudit/1/dist/model_pool_mcp-0.5.1-py3-none-any.whl"
.venv/bin/python -B benchmarks/traceaudit_check.py --wheel "$wheel"
.venv/bin/python -B benchmarks/textscan_delivery.py --revision traceaudit --wheel "$wheel"
.venv/bin/python -B benchmarks/textscan_delivery.py --revision traceaudit --controls | cmp - benchmarks/results/controls-traceaudit.json
```

For a new local trial, use Linux with Python 3.12, the verified private bundle of 130 archives, baseline, local weights and system executables. Use a fresh output directory under the project on internal storage. The driver locks the bundle and project, checks the inventory and runs the store probes automatically before rollback. It retains logs and source evidence and releases its temporary installation and cache on exit.

```sh
out="$base/v1/traceaudit-trial-$(date -u +%Y%m%dT%H%M%SZ)"
parent=$(stat -Lc %i /proc/self/ns/net)
unshare --map-current-user --net .venv/bin/python -B benchmarks/clean_rehearsal.py \
  --revision traceaudit --parent "$parent" "$base/verified-full-7fdVps/bundle" "$out" "$wheel"
cmp "$out/offline.json" benchmarks/results/offline-traceaudit.json
cmp "$out/rebuilt.json" benchmarks/results/rebuilt-traceaudit.json
cmp "$out/store-probes.json" benchmarks/results/stores-traceaudit.json
.venv/bin/python -B benchmarks/textscan_delivery.py --revision traceaudit --wheel "$out/wheels/$(basename "$wheel")"
```

This procedure tests one host. The [21 negative controls](../benchmarks/results/controls-traceaudit.json) exercise the local evidence checker. Keep independent deployment and decision quality assessments separate.
