# Local evaluation, 18 December 2026

This is a pilot on one Fedora 44 ProArt PX13, Ryzen AI 9 HX 370, 30.45 GiB RAM, RTX 4060 Laptop GPU with 8,188 MiB and internal NVMe. The twelve artifact manifests passed SHA-256 verification. The two new ONNX providers needed 165,516,421 bytes of downloads. Preflight admitted 1,404,774,666 bytes including staging and reserve. No existing weights were replaced.

## Reproduction

Run from the checkout after the full setup. Tests use synthetic inputs plus an optional [public-domain NASA photograph distributed with scikit-image](https://scikit-image.org/docs/0.20.x/api/skimage.data.html#skimage.data.astronaut). To include the image, place [this pinned fixture](https://raw.githubusercontent.com/scikit-image/scikit-image/v0.24.0/skimage/data/astronaut.png) at `artifacts/astronaut.png`. The evaluator checks the hash. Install FFmpeg CLI and espeak-ng through the normal host procedure if missing. The standard test suite does not require these binaries.

```bash
mkdir -p benchmark-results
.venv/bin/python -m unittest discover -s tests
MODEL_POOL_LIVE=1 .venv/bin/python -m unittest discover -s tests
.venv/bin/python scripts/qualify.py > benchmark-results/specialists.jsonl
.venv/bin/model-pool benchmark --repeat 5 < examples/verify.json
```

The evaluator accepts optional groups `media`, `language`, `classical`. Run serially. Worker times include process startup and teardown. Provider time excludes transport. Load time includes imports and preprocessing where measured. A null means that component cannot be separated, for example lazy initialization in Docling. The RSS estimate uses the larger of worker high-water RSS and an 80 ms sample of summed process-tree RSS. It can miss short-lived peaks and double count shared pages. CPU workers disable CUDA. Device-wide sampling for helper experiments includes unrelated allocations. This design cannot prove isolation under severe pressure.

## Specialist findings

| Test | Result | Interpretation |
| --- | --- | --- |
| MiniLM NLI | 6/6 balanced PT/EN sentence pairs | Includes exact repetition. Only evidence-relative classification |
| Text classification | 2/2 topics | Three label choices per example |
| Intent | Abstained on both ambiguous and both clear requests | Good rejection on this sample, zero positive coverage. Retain the rule planner |
| GLiNER | 6/6 exact labeled spans, precision, recall and F1 all 1.0 | One short example per language with repeated names |
| mMARCO | Reciprocal rank 1 in PT and EN | One positive among three passages per query |
| E5 and Jina | Reciprocal ranks 0.5 and 1 respectively | One cross-language query and one code query, no production ranking guarantee |
| Tesseract | Normalized CER 0 | Three clean lines, punctuation and case removed |
| Native and scanned PDF | Both title and amount recovered in each | About 10 s each. Rotation remains untested |
| Synthetic invoice | Docling found one table and 0/5 target fields. Independent grid OCR recovered 5/5 | Straight grid with 20 cells. Keep both outputs for verification |
| Whisper base | Normalized WER 5/12 PT and 0/10 EN | espeak-ng synthetic speech, small sample. PT remains weak |
| YOLOS and CLIP | Person detected. Astronaut ranked above two distractors | One public photo, insufficient for average precision |
| Synthetic video | Both cuts at 2 and 4 s, three frames with OCR, one speech segment, yellow slide ranked first | 4.82 s, about 485 MiB tree RSS. No general temporal precision estimate |
| Code | Python AST import and Ruff diagnostics, two SQL tables, valid Rust/JSON/YAML parses | Structural checks only |
| SymPy, Z3, OR-Tools | Exact solution (3,1), unsatisfiable, optimum 8 | Tiny problems, no large solver benchmark |
| Isolation Forest | One injected outlier found, no other flags | Single controlled sample |
| Forecast | Seven-step MAE 0 at n=28 and n=280 | Perfect periodic fixture favors seasonal repeat. One-step trend selection MAE 11.62 and 11.10 |
| Beta posterior | Mean 2/3 for three successes in four trials | Analytical check, no real-world interval coverage claim |

## Candidate decisions

* Keep MiniLM intent selection experimental and explicit. [Multilingual mDeBERTa NLI](https://huggingface.co/MoritzLaurer/mDeBERTa-v3-base-xnli-multilingual-nli-2mil7) requires a held-out intent set before accepting additional weights. Evaluate macro-F1, calibration error and selective risk at fixed coverage. [GLiNER-Relex](https://huggingface.co/papers/2605.10108) is a candidate for typed relations once PT/EN relation annotations exist.
* Use existing AST, SQLGlot, Tree-sitter and Ruff for safe structural evidence. Jina retrieval adds a different signal. Cross-file semantic resolution, dependency graph validation and diagram topology need dedicated tests.
* [CLIP INT8](https://huggingface.co/Xenova/clip-vit-base-patch32/tree/main/onnx) supports frame search with independent text and image encoders. YOLOS covers objects. FFmpeg CLI produced fixtures and PyAV exposes timestamps without materializing video. Compare [FFmpeg scdet](https://ffmpeg.org/ffmpeg-filters.html#scdet) with the RGB heuristic on fades and camera movement. [SmolVLM2 500M](https://huggingface.co/HuggingFaceTB/SmolVLM2-500M-Video-Instruct) is an untested alternative for scene interpretation. Compare citations to sampled frames and GPU peaks before considering it.
* [YAMNet](https://www.tensorflow.org/hub/tutorials/yamnet) is a candidate for acoustic events beyond ASR. Avoid a second mandatory framework until a tagged sound corpus demonstrates incremental value. The current composition does not classify environmental sounds.
* Seasonal baselines, exact constraints and conjugate posteriors can run without language generation. Measure rolling holdout error, anomaly precision and interval coverage before expanding to heavier estimators. Pressure tests involving a resident large model remain outstanding.

[Machine-readable pilot](pilot.json) contains the dependency versions, revisions, artifact sizes, timings, input sizes and observed throughput. The first run used the in-development checkout with a 0.2.1 version string. The invoice retest used 0.3.0. Two CPU threads were requested, individual requests used fresh processes and no memory pressure was deliberately induced. The reported throughput is the reciprocal of single-request wall time. These observations lack confidence bounds. Normalized OCR and ASR metrics lowercase, remove punctuation and collapse whitespace. Ranking tests use inverse one-based rank. Chart, form and diagram accuracy remain unmeasured.

## Local helper protocol

Use a dedicated **idle** Ollama-compatible loopback endpoint with local tags, no remote forwarding and no cloud features. Pre-provision approved tags explicitly after checking the registry manifest sizes and disk space. The helper script validates the host process name and expects the PID of the Ollama server in the same process namespace. Do not point it at a shared runtime.

```bash
MODEL_POOL_OLLAMA_PORT=11547 MODEL_POOL_BENCH_OLLAMA_PID="$server_pid" \
  .venv/bin/python scripts/compare_helpers.py > benchmark-results/helpers.jsonl
```

The trial used the existing Ollama 0.40.13 binary with a transient loopback process and a separate ignored model directory under `artifacts/ollama/models`. It left the default service unchanged. The three manifest sizes were 522,653,767 bytes for Qwen3 0.6B, 397,821,516 for Qwen2.5 Coder 0.5B and 725,566,512 for SmolLM2 360M. Retain the local weights and project uv cache for offline reuse. No startup hook or global configuration was installed. To reuse the local weights, start the existing Ollama binary from the checkout in a dedicated terminal with the directory already present.

```bash
HOME="$PWD/artifacts/ollama" OLLAMA_MODELS="$PWD/artifacts/ollama/models" \
  OLLAMA_NO_CLOUD=1 OLLAMA_MAX_LOADED_MODELS=1 OLLAMA_NUM_PARALLEL=1 \
  OLLAMA_HOST=127.0.0.1:11547 ollama serve
```

The experimental adapter uses [structured outputs](https://docs.ollama.com/capabilities/structured-outputs) for bounded interpretation. The pilot compared a two-equation system, a three-item knapsack and a Python import count. Each has a known integer answer. The first free-string exact-answer trial scored zero matches in 18 generations, with both invalid outputs and non-matches. This measures a brittle output contract. A second trial constrained the answer to an integer and explicitly specified evidence indices. The initial automatic GPU attempt exceeded 45 seconds. CPU requests were used for the paired comparison. No assertion about general GPU performance follows from the timeout.

### Resident CPU load

The [resident Qwen receipt](../benchmarks/results/resident-qwen-cpu-v1.json)
uses the local Qwen3 0.6B Q4_K_M weights as a competing process. The
Ollama instance and MCP workers shared four logical CPUs in a transient
network namespace with loopback only. Six 25-second windows alternate
unloaded, resident idle and resident actively generating. Each window
reuses the existing traffic, with three connections across two consumers.
The receipt preserves the source digests of the measured
[`e3be83b`](https://github.com/PedroMglo/Model-Pool/tree/e3be83b34753e3175fd3864b5c299e7203b44fa7)
revision. The runner now attaches its observer without changing the historical
queue harness used by the earlier receipts.

| Qwen state | Completed MCP calls across two windows | E5 vectors | Highest consumer p95 |
|---|---:|---:|---:|
| Unloaded | 31 | 136 | 7.07 s |
| Resident idle | 30 | 135 | 6.72 s |
| Resident active | 24 | 108 | 9.68 s |

Both consumers completed work in every window, with identical embedding
digests across windows and zero busy refusals. The active windows recorded
1,246 Qwen tokens and up to 0.98 GiB of Ollama process-tree RSS. The model
reported zero VRAM. The runner verified unload and ended its process.
These results cover the measured 0.6B regime on Fedora. They do not predict
contention for larger models, longer contexts or the Contabo CPU.

```bash
PYTHONPATH="$PWD/src:$PWD/benchmarks:$PWD" \
unshare --user --map-root-user --net -- sh -c 'ip link set lo up && exec "$@"' bench \
  .venv/bin/python benchmarks/resident_qwen.py --ollama-models "$QWEN_STORE" \
  --seconds 25 --output "$OUT"
```

| Path | Exact integer answers | Median latency (ms) | Max observed tree RSS (MiB) |
| --- | --- | --- | --- |
| specialist  | 3/3 | 557 | 103.5 |
| qwen3:0.6b alone | 0/3 | 2113 | 856.6 |
| qwen3:0.6b paired | 2/3 | 3360 | 863.4 |
| qwen2.5-coder:0.5b alone | 0/3 | 1722 | 539.7 |
| qwen2.5-coder:0.5b paired | 1/3 | 3194 | 546.9 |
| smollm2:360m alone | 0/3 | 1736 | 864.5 |
| smollm2:360m paired | 2/3 | 3014 | 870.9 |

Each cell uses three distinct tasks and one run per task. Paired latency sums the specialist time and generation time. The memory column takes the larger observed peak of the sequential stages and excludes the caller. The comparison measures strict answer accuracy, without grading explanations or citation quality. The specialist receives structured inputs. Generators receive questions and, in paired mode, the result. This does not measure the cost of translating prose into inputs. No large-model control was run.

Across the three small models, 0/9 exact answers alone became 5/9 with evidence. Pairing increased observed peak memory for every model. Direct structured results won all three controls. Keep the specialist authoritative. In a separate synthesis test, Qwen3 treated the retrieval score as support for a claim and cited only the ranking. The adapter now withholds the ranking scores in this situation and rejects a missing verification reference. Valid references still cannot prove the generated interpretation correct.

## Local-only corpus

The optional runner reads the explicitly designated test directory. It emits aggregate counters only. It never uses the auxiliary endpoint. Keep its reports outside Git. Run `scripts/corpus_metrics.py` with the project Python, then repeat with `--video`. Inputs are unannotated, so completion and recognized-text counts are operational diagnostics.

One 171-second 1080p HEVC file decoded all 5,131 frames, sampled 24 detailed events, reported zero speech segments and used 677,424 KiB peak tree RSS in 178.1 s. The video-specific default deadline now scales with the requested analysis window. No inference about the presence of speech is warranted. Six individual pages from three out-of-bounds PDFs produced text using PDFium on two pages and OCR on four. This is partial coverage of those documents.

Of 21 PDFs, 18 returned nonempty full conversions with 59 detected tables in total. Two exceeded the transport size limit. One in-budget attempt returned a conversion failure. A separate local page count confirmed one in-budget PDF beyond 30 pages. Requests now reject excess pages explicitly. One DOCX completed and all five JPEG inputs produced some OCR text. Two other files were outside this runner's scope. Accuracy of these private outputs was not assessed. The largest measured PDF tree peak was 2,385,348 KiB.

## Bilingual abstention follow-up

Run `.venv/bin/python scripts/intent_pilot.py` for the two input-compatible operations available when text and labels are supplied. The experiment uses 24 synthetic prompts, including eight out-of-scope requests. On the 16 in-scope prompts, the highest raw score picked the expected class 6/8 times in Portuguese and 8/8 in English. The default score and margin thresholds accepted zero of the 24 prompts. This result pertains to the semantic classifier alone. Direct capability requests and the rule planner bypass it.

An exploratory grid search over 12 development prompts rewarded each correct acceptance by one point and penalized errors by three. Score 0.4 with margin 0.3 accepted three correct predictions. On the separate 12-prompt test split this pair accepted two, both correct, and missed six in-scope requests. Recall was 25%, coverage 16.7%, with zero false accepts on four out-of-scope prompts. Two positive decisions provide too little evidence to authorize a general threshold change. See [measurements](intent-pilot.json) for the individual scores, timings and memory observations.

## 0.5.0 local engine review

The [daily MCP audit](graph-daily.json) replayed 210 development and 203 final requests against the working checkout. All cases matched the expected outcome, including 58 partial results and 28 requests for clarification. Of the 203 final requests, 160 were accepted, for 78.82% coverage. All 160 met the case checks. All 385 complete or partial responses across both splits linked their results to evidence with revisions and backward dependencies. Neither split loaded models or used generation. These measurements cover the deterministic workload. They cannot establish accuracy for learned decisions.

The [M3 review](graph-monthly.json) reused the archive and split in the monthly study. It compares the serving team, single predictors, a challenger using validation MAE to choose between them, and individual removals. Each series reserved the last 18 observations. On 1,142 evaluation series the team achieved 14.04% mean sMAPE and beat every individual on 240 series. Removing the recent mean achieved 14.01%. The empirical bands covered 82.31% of held-out observations. The team's binary prediction of any exceedance of the preceding year's maximum was correct for 602 series. The recent trend alone got 717 right. These results argue against promoting the team for automatic capacity decisions. Timing measurements here cover in-process computation only.

A local concurrency exercise used the installed speech worker on the project audio fixture and a second caller requesting code inspection. During each run the second caller received `busy` and could preview. After in-flight cancellation the slot was reusable in 80 ms. Revoking a grant during a second transcription suppressed its result after 2,398 ms, when the worker finished and the grant was rechecked. Neither failure response returned the grant or a result. These are individual checks of failure handling, with no latency guarantee.

The full local suite passed 64 checks including document, vision, speech and cross-source alignment. A separate offline installation of the wheel with core dependencies passed the MCP handshake, preview, quantitative example and applicable graph checks. See [the operating guide](engine.md) for limitations and rollback.
