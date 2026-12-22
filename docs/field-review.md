# Operational review · 0.4.1

This local evaluation uses the installed package through MCP stdio. The [case report](field-results.json) contains measurements and issue codes. Each request must return a trace and a nonempty answer without generative assistance. Separate CPU trials use the same supervised workers through an internal benchmark entry point.

**18 December 2026.** The operational review matched all 67 expected outcomes. There were 48 complete answers, 15 partial answers, three clarification requests and one expected busy response. The remaining cases include intentionally inconsistent invoices and requests that would change the original time order. Matching the expected outcome can mean correctly withholding a conclusion. Forecast accuracy and speech accuracy need separate interpretation.

| Review | Cases | Outcome checked |
| --- | ---: | --- |
| Operations and release review | 12 | Aggregates, privacy, sorting, source differences |
| Annual and monthly history | 15 | 112 held-out values plus an incomplete series |
| Month-end reconciliation | 16 | 4 balanced ledgers including scans and 12 incomplete or inconsistent ledgers |
| Technical support | 12 | Correct evidence first for 10 questions, second for 2. MRR 0.917 |
| Meeting editing and search | 10 | Both languages, 12/12 hard cuts, OCR, transcription, timed searches and clarification |
| Contention and recovery | 2 | Refusal while occupied, suppressed result after revocation and successful retry |

The 0.4.0 baseline matched 12 of the first 19 operational and annual cases. The revised implementation matched all 19 before the monthly and additional operating checks were added. On the original handbook the earlier support run found the target in the first three passages for 11/12 queries, MRR 0.875. The revised run reached 12/12 on that same set before subsequent documentation edits. This is a development comparison.

Two 42-second slideshows had zero normalized OCR character errors on sampled events after punctuation, case and whitespace normalization. WER on the two narrations was 29.0% PT and 1.6% EN. The operational thresholds for this exercise are mean event CER below 10%, WER below 35% and each cut within 0.30 seconds. The broader speech evaluation below exposed much higher errors. An additional live MCP check on the failed Portuguese clip preserved its duration with partial status and an `empty_result` speech issue. Its English counterpart yielded both duration and speech.

Across the 66 timed cases, server p50 was 462 ms, p95 was 5,847 ms and peak worker tree RSS was 1,202,068 KiB. The busy response has no worker timing. The first run reused the English recording during contention because the encoder found an existing file. After isolating the recording directories, all 12 meeting and contention cases were repeated. Status, issues, model counts, quality scores and timing of cuts agreed. The report lists this repeat separately from the 67 cases.

## Reproduce locally

Use a checkout with Git history and the full project environment, local weights, ffmpeg, espeak-ng and Tesseract. These commands create temporary input files. Run one command at a time against an idle pool.

```bash
.venv/bin/python scripts/field_review.py operations history invoices retrieval briefing concurrency --scans
.venv/bin/python scripts/speech_review.py
.venv/bin/python scripts/daily_corpus.py
```

The last command needs the approved private corpus. It emits aggregate counts only. The first command accepts any subset of the six suite names. The optional scan variants require Pillow. Git HEAD, current sources, the installed SciPy data, pilot measurements and handbook wording affect the inputs. The staged and unstaged trees can differ. The regression and field cases were used during development. Their scores cannot estimate success on an independent population of users.

## Planning and evidence

- The operations review builds a job ledger from measured worker times and memory in the pilot. It checks group membership, top jobs, percentile calculations, explicitly withheld rows, ambiguous filters, conflicting order, missing measurements and static API differences between HEAD and the checkout. The independent oracles use source records, Python AST and sorted order statistics.
- For CSV ask for one explicit numeric target. Median and p50 use the ordinary median. p95 and p99 use nearest rank. A top limit accepts 1 through 100. Sorting before prediction requires clarification. A missing target must never silently turn another column into the forecast variable.
- The support review checks 12 bilingual deployment questions against specific lines in four handbooks. Each question also requests a word count and excludes an unrelated operation. The reference metric uses one target passage per query. Long lines are split into overlapping chunks up to 900 characters, with one-based source columns. Up to 256 chunks are considered. A small Portuguese technical glossary expands some questions before embedding and reranking.
- Simulated monthly invoices bill observed CPU times and artifact sizes at fictional rates. A separate integer-cent calculation checks gross total, discounts, tax, advance and balance. Two raster versions exercise OCR. The 14 native cases include a one-cent error, two invoice IDs, repeated payments, missing tax, malformed decimals and inconsistent currencies. Each rejected result must carry the correct reason while retaining independent evidence. These checks cover labelled amounts. They do not validate line items, tax law or arbitrary layouts.

## Forecast evaluation

Each origin withholds all future values. The source is the global land/ocean temperature anomaly file shipped with the installed SciPy signal examples. Both series describe the same underlying observations. Errors are mean absolute errors in the file's units.

| Series | Targets | Selected method per origin | Repeat last | Repeat last year |
| --- | ---: | ---: | ---: | ---: |
| Annual, 3 and 7 steps | 40 | 0.1022 | 0.1640 | — |
| Monthly, 12 steps | 72 | 0.1591 | 0.1461 | 0.1682 |

The annual horizons overlap in calendar time. The monthly run uses the last 60 complete years and six non-overlapping forecast years. The automatic choice lost to persistence on the monthly series. The checks validate chronology, output dimensions and selection evidence separately from forecast error. The internal validation score is optimistic after model selection.

## Recorded meetings and access controls

Seven slides use observed peak memory and latency. Each bilingual scenario uses the same English slide labels, alternating backgrounds, six seconds per slide and synthetic narration. Editing requests check JPEG samples and cut times with all models excluded. Indexing requests verify temporal links, OCR, speech and exactly one shared analysis pass. Literal video search requires a track. Quote the phrase and specify on-screen text or the transcript. Results cite sampled frame times or segment starts. Repeated frames can produce multiple matches. Absence from the samples cannot establish absence from the recording.

```bash
model-pool ask 'Localiza "Storage" no ecrã e indica a duração sem transcrever nem identificar objetos.' --file meeting.mp4
model-pool ask 'Procura "equipa" na transcrição da narração em português e indica a duração sem OCR.' --file meeting.mp4
```

The concurrency exercise starts an archive analysis, checks preview availability during the active job, expects a competing editor request to receive `busy`, revokes the first grant and verifies that the response contains no results. A fresh grant must then allow the editor to finish. This covers a single overlapping pair. It does not simulate sustained memory pressure.

The private review covered 21 PDFs, five images and a 5,131-frame video. All page counts and the duration agreed with independent utilities. Six final pages needed OCR, the other 15 had text. All images yielded text. All 27 revoked references were refused. Only two final pages carried a candidate monetary amount, neither arithmetically verifiable. This collection lacks ground truth for transcription, recognition and monetary accuracy.

### Paired speech measurements

The [speech report](speech-results.json) compares CPU arithmetic for one installed Whisper base revision. It uses three espeak-ng recordings in each language, covering a performance meeting, invoice reconciliation and access controls during editing. Each clip runs once per mode in a new worker, with alternating order. Clip zero is shared with the video exercise. The other two use different speaking rates. WER divides the total normalized word edits by the total reference words in that language, counting an empty result as all deletions. The measurements describe synthetic speech only.

| Language | CPU | WER | Median worker step | Peak tree RSS |
| --- | --- | ---: | ---: | ---: |
| PT | INT8 | 75.4% | 2,487 ms | 345,192 KiB |
| PT | FP32 | 56.7% | 3,357 ms | 529,400 KiB |
| EN | INT8 | 1.7% | 2,136 ms | 347,052 KiB |
| EN | FP32 | 2.9% | 2,771 ms | 533,632 KiB |

Portuguese INT8 omitted one entire recording and produced more edits than reference words on another. Changing the temperature to zero in a separate run left the error rates unchanged. FP32 cost more time and memory, and accuracy moved in opposite directions between languages. The public path keeps the existing experimental INT8 setting. Check Portuguese transcripts against the audio. The public tools must flag empty speech and preserve independent results where possible.

### Deterministic regression under the installed wheel

The separate [daily audit](daily.md) ran in the isolated code and math environment. Both local project environments passed offline dependency checks. Source files and package data matched the installed 0.4.1 wheel. The earlier 0.4.0 wheel remains available locally.

| Split | Outcomes matched | Complete answers | p50 / p95 | Requests/s | Peak tree KiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 186/186 | 149 | 208 / 585 ms | 6.22 | 65,756 |
| Evaluation | 145/145 | 115 | 207 / 616 ms | 5.98 | 65,764 |

Neither split loaded a model or used generation. The 115 accepted evaluation answers passed the source-based checks. Complete coverage was 79.3%. The initial evaluation expected an unrestricted response for a query with more than 1,600 literal matches. The contract returns the full count and only the first 500 excerpts. The revised evaluator checks partial status, total, truncation and the exact ordered positions of every returned match. This rerun is a regression result after evaluator correction.

Separate checks verified a multi-CTE SQL cost report, an artifact budget compared with exhaustive selection, file replacement, expiry, revocation and CLI parity over the 44 pilot observations. These checks complement the sampled tasks. They provide no assurance of universal routing accuracy or private-data safety.
