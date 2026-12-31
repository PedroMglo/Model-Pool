# Model catalog

The [specialist team research inventory](team-models.json) includes proposed providers, exact upstream revisions, declared licences, parameter counts where available and local artifact sizes. See the [Portuguese research report](team-research.md) for measured combinations and the offline explorer. The serving catalog defaults to the packaged entries. Operators can declare research candidates for the existing 384d ONNX embedding adapter through the [private specialist manifest](issue-03-04-registry.md).

Serving and new evaluations require downloadable open weights, compatible
licensing, a pinned revision and verified artifacts. API-only candidates
belong in the historical research inventory. Deterministic capabilities
continue to run with their own versioned engines.

The packaged JSON catalog is the source of truth for current candidates. The first three have publisher-hosted ONNX files; the graph sizes below are indicative file sizes, not peak memory. Defaults are experimental, to be measured with Portuguese and English workloads.

| ID | Model | Role | Engine | Status |
| --- | --- | --- | --- | --- |
| nli-minilm | [Multilingual MiniLMv2 L6 NLI](https://huggingface.co/MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli/tree/main/onnx) | NLI + zero-shot text classification | ONNX CPU | installable, not qualified |
| e5-small | [Multilingual E5 small](https://huggingface.co/intfloat/multilingual-e5-small/tree/main/onnx) | semantic embeddings | ONNX CPU | installable, not qualified |
| paraphrase-minilm | [Multilingual MiniLM L12 v2](https://huggingface.co/sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2/tree/e8f8c211226b894fcb81acc59f3b34ba3efd5f42) | second embedding space | ONNX CPU | research opt-in, separate store |
| mmarco-minilm | [Multilingual mMARCO MiniLM L12](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/tree/main/onnx) | relevance reranker | ONNX CPU | installable, not qualified |
| gliner-multi | [GLiNER multilingual v2.1](https://huggingface.co/urchade/gliner_multi-v2.1) | open-label named entity extraction | PyTorch CPU | provisionable, unqualified |
| jina-code | [Jina v2 base code](https://huggingface.co/jinaai/jina-embeddings-v2-base-code) | code embeddings | ONNX INT8 | provisionable, unqualified |
| docling-heron + docling-tableformer | Docling Heron + TableFormer FAST | PDF layout/table | CPU Docling | provisionable, unqualified |
| tesseract-fast | official tessdata_fast por/eng | OCR | CPU Tesseract | provisionable, unqualified |
| whisper-base | Systran/faster-whisper-base | transcription | CTranslate2 CPU int8 | provisionable, unqualified |
| whisper-small | Systran/faster-whisper-small | Portuguese transcription | CTranslate2 CPU int8 | optional, experimental |
| whisper-ep-x | inesc-id/WhisperLv3-EP-X | European Portuguese transcription | CTranslate2 CPU int8 | optional non-commercial research, CC BY-NC 4.0 |
| clip-int8 | [Xenova CLIP ViT B/32](https://huggingface.co/Xenova/clip-vit-base-patch32) | Image embeddings and image-text cosine | ONNX CPU | experimental |
| yolos-int8 | [Xenova YOLOS Tiny](https://huggingface.co/Xenova/yolos-tiny) | COCO detection | ONNX CPU | experimental |

Source model cards and repository licenses must be reviewed before sharing weights. We do not redistribute them. At install time the exact publisher commit is recorded rather than relying on a mutable branch during inference. Local SHA-256 manifests can detect subsequent changes via the admin verify command. Publisher-signed integrity, signed catalog and upgrade workflow are follow-up items.

Candidate alternatives: mDeBERTa NLI, quantized E5 ONNX, Qwen3 reranker/embedding (reuse through existing local runtimes, never mix vector spaces), GLiNER ONNX, Docling OCR/layout, classical ML (scikit-learn), deterministic SymPy/Z3 and Tree-sitter. Compare on real tasks before adding them. No claim that these will outperform the local Qwen.

See [full profile](full-profile.md) for all capabilities, dependencies, storage checks and smoke tests.

## What changes during evaluation

The passage and entity experiments use fixed model snapshots. E5 remains the default text encoder. The research store holds a separate MiniLM encoder. GLiNER runs in evaluation mode with gradients disabled. CrossNER and MultiNERD training partitions supply a lookup table to an example consumer. The table can suggest additional spans, and the original model output stays available for comparison. The [experiment ledger](../benchmarks/results/ledger.json) records aggregate observations. It has no write path to model weights or serving profiles.

The retrospective anomaly detector fits an Isolation Forest in memory for the submitted matrix. A later request starts a new fit. This statistical step is independent of the installed neural model snapshots.

To [check the four local snapshots](../benchmarks/weight_audit.py), run the following command at the project root on Linux with the authorised stores available. It compares all listed files with the installation manifests and revisions with both study plans. The [receipt](../benchmarks/results/weight-audit.json) covers eleven files. Its output omits private paths and request content. This check covers the local files at inspection time only.

```sh
PYTHONPATH=$PWD/src:benchmarks:$PWD unshare --map-current-user --net .venv/bin/python benchmarks/weight_audit.py | cmp - benchmarks/results/weight-audit.json
```
