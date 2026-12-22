# Historical full capability profile (0.2.1)

For 0.3.0 see the [operation changes](operations.md) and [local evaluation](evaluation.md). The installation cache now defaults to the internal user store.

This release extends the *standalone* MCP. Coucou integration remains dormant until Pedro explicitly authorizes it. No router, runtime replacement, or changes to Paperless.

## Capability mapping

| Capability | Provider | Evaluation state |
| --- | --- | --- |
| verify_claim, classify | existing multilingual MiniLM NLI (ONNX CPU) | original local smoke passed |
| classify_intent | existing multilingual MiniLM NLI, candidate labels | new experimental path; abstains on low/marginal score |
| embed | existing multilingual E5 small (ONNX CPU) | original local smoke passed |
| rerank | existing mMARCO MiniLM (ONNX CPU) | original local smoke passed |
| inspect_python, inspect_code | Python AST, Tree-sitter Python/Rust/JSON/YAML, SQLGlot; optional Ruff diagnostics | new structural adapters, not code execution |
| embed_code | jinaai/jina-embeddings-v2-base-code quantized publisher ONNX | new experimental adapter, English/code retrieval; Portuguese quality unverified |
| extract_entities | urchade/gliner_multi-v2.1 safetensors + Microsoft mDeBERTa config/tokenizer, GLiNER CPU PyTorch | new experimental offline adapter |
| analyze_document | Docling CPU, docling-layout-heron + TableFormer FAST + Tesseract | new experimental PDF/DOCX/XLSX/PPTX adapter |
| ocr | Tesseract + official tessdata_fast eng/por | new experimental image OCR |
| solve_linear, check_constraints | SymPy and Z3 | bounded numeric linear systems/inequalities, no arbitrary expression eval |
| optimize_selection | OR-Tools CP-SAT | bounded binary selection/knapsack, not autonomous decision making |
| forecast, detect_anomalies | scikit-learn LinearRegression and IsolationForest | fitted on supplied data; baseline, no downloaded pretrained weights |
| transcribe | Systran/faster-whisper-base (multilingual CTranslate2, int8 CPU compute) | new experimental local ASR adapter |

The new specialized model adapters are implemented and provisionable but have **not** been run against the actual weights in this cloud environment. No claim of full qualification or semantic superiority. The three original model receipts remain compatible. Docling uses a bounded parser/layout pipeline, not general image understanding. New models are not interchangeable with existing embedding representations. No general VLM/agent/chat model is introduced.

## Installation and disk policy

Use `bash scripts/setup.sh /existing/model/storage full` from repository root (or omit the path for the existing default model store). The script checks system Tesseract first for documents/full; install on Fedora with `sudo dnf install tesseract` only if missing. It installs optional Python packages using uv CPU PyTorch backend. Optional `MODEL_POOL_VENV` can place the Python environment on a different existing filesystem. The uv download cache is placed on the chosen model filesystem. Package reserve is an estimate, not exact package resolution size.

The CLI supports:
- `model-pool --home /existing/model/storage plan full`: metadata only, exact sizes, selected filesystem and free bytes, no model weights downloaded.
- `model-pool --home /existing/model/storage install full`: checks the entire pending profile before downloads, then rechecks remaining weights before each model. Skips valid installations, pins publisher revisions, downloads only allowlisted files, confirms sizes and records SHA-256; a failed artifact does not publish an incomplete manifest.
- `model-pool --home /existing/model/storage status`, `verify MODEL_ID`: inspect installed files.
- Profiles: core (original three), documents (GLiNER, Docling, OCR and dependencies), code (Jina), audio (Whisper), full (all catalog artifacts). Math and code tooling dependencies are installed via full; no extra weights.
- `MODEL_POOL_HOME` selects the same model store for every invocation. CLI --home accepts only an existing directory. Always verify the external SSD is mounted with `findmnt -T /chosen/path`. A missing volume will not be substituted by a different configured directory. Do not select an unmounted but existing mount point.
- HF authentication unchanged; HF Hub/Xet and temporary caches are redirected to the selected store before SDK import and Xet disabled for bounded staging. The disk rule reserves twice the pending artifact bytes plus 1 GiB when any download is needed. It is conservative, not a filesystem quota; changes by other programs can still cause failure. Check venv/cache space separately. The installer does not migrate or delete existing stores automatically. If switching SSDs, existing models on another store are not counted as installed.

## Run examples

```bash
model-pool run < examples/extended/entities.json
model-pool run < examples/extended/code.json
model-pool run < examples/extended/code-embedding.json
model-pool run < examples/extended/intent.json
model-pool run < examples/extended/math.json
model-pool run < examples/extended/constraints.json
model-pool run < examples/extended/decision.json
model-pool run < examples/extended/forecast.json
model-pool run < examples/extended/anomalies.json
model-pool file analyze_document /path/to/sample.pdf --language pt
model-pool file ocr /path/to/sample.png --language pt
model-pool file transcribe /path/to/sample.wav --language pt
```

MCP callers use `analyze` or `specialized` tools with a typed request; file content is bounded base64 and file type, not arbitrary local paths. CLI file accepts explicit local paths and reads bytes. All file input limited to 16 MiB, PDF parsing limited to 30 pages, result clipping documented. Individual capabilities can fail independently. File parsing is not a security sandbox: use trusted files for tests. The model pool never grants the consumer arbitrary shell, network or filesystem access. HF offline flags are used; full network-isolated acceptance remains required.

## Local acceptance
Run the above commands with non-sensitive fixtures. Compare against original models and manually verified annotations. For each capability capture installed revision, correctness, elapsed time, worker RSS, failures, CPU/GPU contention and offline behavior. Distinguish model scores from calibrated probabilities and never treat forecasts as guaranteed. New defaults are experimental until accepted. GLiNER/Docling may need several GiB RAM; estimates are provisional, default model admission max is 6000 MiB, reserve 2048 MiB. Existing resource policy still serializes operations; no hard memory quota.

## Troubleshooting 0.2.1

Initial local profile installation on Fedora/Python 3.12.13 completed. SQLGlot
(661 ms / 70,128 KiB), SymPy (622 ms / 73,180 KiB), OR-Tools (1,898 ms /
114,400 KiB) and LinearRegression (1,536 ms / 136,772 KiB) returned expected
results for the supplied examples. OCR exited successfully on a photograph but
there was no recognized text (not a positive OCR quality test). GLiNER returned
AttributeError, Docling returned ConversionError, and Whisper returned TypeError.
These three failures remain open until real local retests succeed.

The repository now excludes PyAV 19+ (see
[upstream faster-whisper #1738](https://github.com/SYSTRAN/faster-whisper/issues/1738))
and constrains Transformers to the 4.x family for the legacy GLiNER/Docling
profile (see [GLiNER #324](https://github.com/urchade/GLiNER/issues/324) and
[Docling #3090](https://github.com/docling-project/docling/issues/3090)).
GLiNER's local tokenizer directory also includes the existing backbone
configuration. These are compatibility fixes/precautions, not confirmation of
the original failures' causes. No model catalog artifacts or manifests changed.

Update without downloading weights:

```bash
git pull --ff-only
bash scripts/setup.sh --dependencies-only
.venv/bin/model-pool doctor
```

As with normal setup, supply the existing model-store directory and profile if
using an external SSD. The dependency-only path checks package space and skips
all model metadata/download operations. Run with the selected store as before.

Create non-sensitive fixtures (Pillow from the documents extra):

```bash
.venv/bin/python scripts/make_test_documents.py
.venv/bin/model-pool --debug run < examples/extended/entities.json
.venv/bin/model-pool --debug file analyze_document artifacts/smoke-fixtures/native.pdf --language pt
.venv/bin/model-pool --debug file analyze_document artifacts/smoke-fixtures/scanned.pdf --language pt
.venv/bin/model-pool file ocr artifacts/smoke-fixtures/ocr.png --language pt
```

Expect recognizable text including `MODEL POOL TEST` and `123.45 EUR` in the
document/OCR outputs. The PNG and scanned PDF share the same visual fixture;
the native PDF contains selectable text. For audio, use a short known speech
sample, set its actual spoken language, and compare the transcript manually.
Check `text_detected` before treating OCR success as a useful extraction.

Debug diagnostics are explicitly CLI-only and write at most the last 16 KiB
(approximately) of worker stderr to the terminal, while JSON responses remain
unchanged except for additive OCR metadata. Worker logs and exception details
may reveal sensitive data, so do not enable diagnostics on private documents
when collecting shared logs. Use the synthetic fixtures instead. The MCP
request schema does not expose a debug field. Run `doctor` to capture package
versions without model imports or contents. Full inference qualification is
still required on the machine with the installed artifacts.
