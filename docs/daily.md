# Daily use · experimental 0.4.0

## Public contract

Use `model-pool ask INSTRUCTION` or the MCP tool `ask`. The CLI prints the answer and returns 0 for success or preview, 2 for a response needing attention, and 1 for invalid CLI inputs. Add `--json` for structured output or `--diagnostic` for the decision, issues, provenance, provider versions and worker measurements. `--preview` validates the selection and shows predicted steps without inference. Actual provider availability, document contents and column types are checked at execution.

MCP takes the same fields directly, with structured output by default.

```json
{
  "schema_version": 1,
  "instruction": "Calcula a média e identifica anomalias sem fazer previsão.",
  "inputs": {"values": [9936, 10256, 11302, 460, 1794, 1634, 4821, 746, 880, 884, 857]},
  "presentation": "structured",
  "preview": false
}
```

Only `instruction` is mandatory. The optional `inputs` object uses the existing Inputs schema. The CLI accepts it via stdin with `--inputs`. Presentation may be `normal`, `structured` or `diagnostic`. Status is `ok`, `preview`, `partial`, `clarify`, `abstain` or `error`. Read `issues` before using a partial result. A single completed goal returns its fields in `result`. Multiple successes use goal names as keys. Normal mode omits the result payload. Execution lists steps and generative calls. Model counts measure successful provider activations including OCR components. They do not count individual weight files or language packs. Failed workers can leave the count unknown.

## Granting access

```bash
model-pool grant /absolute/path/to/recording.mp4 --ttl 600
model-pool ask 'Quanto dura o vídeo e onde há mudanças de cena?' --file-ref "$REF" --json
model-pool revoke "$REF"
```

Use the returned `file_ref` value as `REF` or pass it directly as the MCP field `file_ref`. The reference is a bearer secret. Keep it out of logs, chat transcripts and shell history. Only the CLI issues grants. Use `--file` for a single direct local request without creating one.

The CLI and server need the same Linux account and runtime directory. A private directory in XDG_RUNTIME_DIR, falling back to the account runtime directory under /run/user and then the temporary directory, stores a hash-named grant with the path, file identity and expiry. No source bytes are stored in the grant. Default lifetime is 300 seconds with a 3600 second maximum. Expired records are removed on lookup or swept on later issuance once an hour old. Revocation removes the grant. The file must be regular, nonempty and unchanged since approval. Final symlinks are refused. Workers receive a pinned read-only descriptor for streaming. Identity and grant validity are rechecked before returning results. Revocation cannot retract data already returned. Protect the account and give parsers trusted documents. Workers are supervised processes and do not provide OS sandboxing.

## Supported tasks

- UTF-8 plain text files including Markdown, code, JSON, YAML and CSV have a 400,000-byte limit including any byte order mark. The usual 100,000-character limit also applies. In the development build, requests limited to counting and literal search can use the full byte limit even above 100,000 characters. An oversized file cannot supply a partial count. Quote literal search targets. Matches are case-sensitive with one-based columns and lines, up to 500 excerpts. The CLI displays the first ten. Ask for semantic passages with a quoted question. At most 256 nonblank lines are considered. Above 16 lines E5 shortlists candidates for reranking. Token limits can still prevent ranking.
- Python AST includes symbols, imports and references. Ask for diagnostics to add Ruff. SQLGlot distinguishes physical tables from CTE references. Rust, JSON and YAML expose up to 500 named nodes. For a structural name comparison supply the first source as `inputs.code`, the second as `inputs.text`, and the language as `inputs.code_language`. No source code or SQL is executed.
- CSV accepts a header, up to 64 columns and 10,000 records. Use simple identifiers in a condition such as `filter elapsed_ms>500 and sort by elapsed_ms descending`. Structured output provides JSON rows with the first 100 source record numbers. For aggregates specify one numeric column, for example `média de elapsed_ms agrupada por language`. Multiple numeric candidates require clarification. Descriptive statistics use population deviation. Univariate outliers use 1.5 IQR with at least five values. Forecasting and the uniform-prior binary posterior use the existing statistical providers.
- Linear systems accept signed sums of single-letter variables and decimal coefficients. No arbitrary expression evaluation. For integer constraints, optimization, labels, evidence or passage lists, provide the typed data in `inputs`. Missing inputs can trigger clarification while independent work proceeds.
- PDF page counts use PDFium. Reading starts with native text and conditionally uses OCR on empty layers. Name a page or process up to 30 pages with a 400,000-character combined limit. Invoice extraction requires a labelled amount with two decimal places. Conflicting amounts, mixed currencies and failed subtotal plus tax checks prevent a conclusion. A label-only amount produces partial status and an explicit warning. Fields support single-line key/value labels. Ask for layout or tables to use Docling.
- Audio/video metadata and duration do not decode a visual sequence. Video cuts use incremental RGB probes. Frame extraction returns time-stamped JPEGs in structured output. Object, text, visual search and speech requests activate only the requested providers. For scene search give a quoted description. A full multimodal request shares the sampling pass. See [limits and evidence semantics](operations.md). Base64 input and full layout conversion are limited to 16 MiB. File grants allow larger streamed PDFs and media.
- PT/EN planning uses bounded rules. Use explicit goals, simple negation clauses and quoted search phrases. Check previews when requests contain nested negatives or multiple objectives. No automatic intent model, online fallback or generative synthesis runs. A separate consumer may still use its own LLM.

## Admission and evidence

The catalog reports supported formats, estimates, restrictions, revisions and pilot profiles. Rebuild the profiles with `python scripts/provider_profiles.py`. Only measurements matching revision, task and language are attached. A missing measurement is unknown. All installed specialists remain experimental. The default minimum is experimental. Operators can set MODEL_POOL_MIN_QUALITY or a task-specific override such as MODEL_POOL_MIN_VERIFY_CLAIM_PT to qualified or preferred. Higher thresholds may leave no candidate. The resolver compares admitted peak estimates then observed latency. It never silently substitutes incompatible embedding spaces.

Workers share a 420-second request budget by default. Per-operation limits and process-tree RSS monitoring remain active. Cancelling an MCP ask signals the worker supervisor. CLI interruption also terminates the worker group. Memory estimates exclude the parent and cannot guarantee a hard cap. No persistent model cache is enabled.

## Reproduction

The tested code and math package set is pinned for Linux x86-64 CPython 3.12 in [daily-python312.txt](daily-python312.txt). It excludes the separate document and media dependencies. Use local wheels or a populated uv cache for offline installation.

```bash
uv venv --python 3.12 .venv-review
uv pip install --python .venv-review/bin/python -c docs/daily-python312.txt '.[code,math]'
uv pip check --python .venv-review/bin/python
.venv-review/bin/python -m unittest discover -s tests -p test_daily_workflows.py
.venv-review/bin/python scripts/daily_audit.py dev
.venv-review/bin/python scripts/daily_audit.py final
```

The audit generates bilingual requests from the current checkout and pilot observations. Source modules are used in development, scripts and tests in evaluation. Documentation files alternate between splits. Timing and memory questions reuse the underlying pilot with different target columns. The checker compares AST names and locations, references, literal offsets, file sizes in words and lines, filtered and sorted rows, outlier labels, and solutions reconstructed from measured costs. Repeated question patterns are correlated. The results describe these workflows, with limited evidence for general language understanding.

The optional `scripts/daily_corpus.py` requires the full profile, pdfinfo, ffprobe and the approved local Model-Pool-Tests directory. It reports aggregate measurements only. It checks page counts, conditional reading, recognition, duration, cut processing and revocation. No OCR transcription or scene boundary ground truth is implied. See [specialist quality and helper experiments](evaluation.md) for the separate pilot.

## Local results on 18 December 2026

The 0.4.0 wheel was built offline and installed into the project environment and a fresh code/math environment. Both passed dependency checks. The clean environment ran the following audits through MCP stdio.

| Split | Requests | Expected outcomes matched | Fully resolved without generation | p50 / p95 | Requests/s | Peak worker tree |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Development | 177 | 177 | 142 | 184 / 551 ms | 6.51 | 65,772 KiB |
| Evaluation | 127 | 127 | 102 | 181 / 542 ms | 6.22 | 65,716 KiB |

Of the 127 evaluation requests, 102 had all required inputs and an unambiguous supported goal. All 102 returned the checked result. The remaining 25 produced the expected clarification or partial response. This gives 80.3% complete coverage and 100% measured precision among accepted answers **on this workload**. No model loads or generative calls occurred in either deterministic split. Each request had a trace. Cases reuse a small set of question patterns over changing project data. The split is a regression check, with no claim of independent user sampling. An earlier evaluation flagged a discrepancy because the evaluator rounded a filter threshold when formatting its question. The rerun used the exact threshold. More documentation and test files changed the case counts during development.

Separate release checks verified grant expiry, revocation, replacement and symlink refusal using actual project sources, SQL dependency analysis of a cost report with CTEs and windows, and optimization of measured artifact sizes against exhaustive enumeration. The optimization assesses independent item values only. Real installations also need dependency expansion and storage admission. All 12 installed manifests passed local hash verification and matched the pilot revisions.

The private run covered 21 PDFs, five images and one video. Page counts agreed with pdfinfo on all 21 documents. Native reading recovered 15 final pages and conditional OCR recovered the other six. Each image yielded text. Video duration agreed with ffprobe within 20 ms, and the cut detector processed 5,131 frames with neural components excluded. All 27 revoked references were denied. No private inputs, filenames or answers are included here. Use `--skip-video` for the document and image portion.

In a follow-up document review, 16 of 21 final pages had labelled fields. Two had a labelled total and neither had enough evidence to validate the arithmetic. Both amounts returned partial status. The other 19 pages produced no amount. These are mixed documents, so these counts do not estimate invoice recall.

Two documentation retrieval requests used E5 and the reranker with no generation. The leading passages concerned memory measurement and storage preflight respectively. This is a qualitative observation. The private corpus lacks transcripts, labelled invoices and time-coded scene annotations. Independent CER, WER, field precision and cut accuracy remain unmeasured on it. New paired quantization trials, alternate provider revisions, full clean-profile qualification and pressure tests under a resident workload remain open.

The local wheel and clean environment are retained under the ignored project paths `artifacts/daily-dist` and `artifacts/daily-clean` for repeat evaluation. The project owns both. Rebuild them from reviewed source and the pinned dependency set. To roll back a package update, install the previously reviewed wheel into the project environment. Weights and independent global tools are unchanged.

## Portuguese recordings and seasonal data in 0.4.2

For the local Portuguese profile, start `scripts/model-pool-pt mcp` or use `scripts/model-pool-pt ask` with a spoken-language cue such as “transcreve o áudio em português”. A transcript search can offer similar spellings alongside exact matches. Ask for literal search to suppress suggestions. All timings refer to sampled frames or segment starts. For time series, describe a monthly or quarterly cadence if it is known and make sure observations are equally spaced and in chronological order. See [measurements, setup and limitations](pt-forecast-review.md).
