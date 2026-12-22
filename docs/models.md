# Model catalog

The packaged JSON catalog is the source of truth for current candidates. The first three have publisher-hosted ONNX files; the graph sizes below are indicative file sizes, not peak memory. Defaults are experimental, to be measured with Portuguese and English workloads.

| ID | Model | Role | Engine | Status |
| --- | --- | --- | --- | --- |
| nli-minilm | [Multilingual MiniLMv2 L6 NLI](https://huggingface.co/MoritzLaurer/multilingual-MiniLMv2-L6-mnli-xnli/tree/main/onnx) | NLI + zero-shot text classification | ONNX CPU | installable, not qualified |
| e5-small | [Multilingual E5 small](https://huggingface.co/intfloat/multilingual-e5-small/tree/main/onnx) | semantic embeddings | ONNX CPU | installable, not qualified |
| mmarco-minilm | [Multilingual mMARCO MiniLM L12](https://huggingface.co/cross-encoder/mmarco-mMiniLMv2-L12-H384-v1/tree/main/onnx) | relevance reranker | ONNX CPU | installable, not qualified |
| gliner-multi | [GLiNER multilingual v2.1](https://huggingface.co/urchade/gliner_multi-v2.1) | open-label named entity extraction | PyTorch CPU | provisionable, unqualified |
| jina-code | [Jina v2 base code](https://huggingface.co/jinaai/jina-embeddings-v2-base-code) | code embeddings | ONNX INT8 | provisionable, unqualified |
| docling-heron + docling-tableformer | Docling Heron + TableFormer FAST | PDF layout/table | CPU Docling | provisionable, unqualified |
| tesseract-fast | official tessdata_fast por/eng | OCR | CPU Tesseract | provisionable, unqualified |
| whisper-base | Systran/faster-whisper-base | transcription | CTranslate2 CPU int8 | provisionable, unqualified |
| clip-int8 | [Xenova CLIP ViT B/32](https://huggingface.co/Xenova/clip-vit-base-patch32) | Image embeddings and image-text cosine | ONNX CPU | experimental |
| yolos-int8 | [Xenova YOLOS Tiny](https://huggingface.co/Xenova/yolos-tiny) | COCO detection | ONNX CPU | experimental |

Source model cards and repository licenses must be reviewed before sharing weights. We do not redistribute them. At install time the exact publisher commit is recorded rather than relying on a mutable branch during inference. Local SHA-256 manifests can detect subsequent changes via the admin verify command. Publisher-signed integrity, signed catalog and upgrade workflow are follow-up items.

Candidate alternatives: mDeBERTa NLI, quantized E5 ONNX, Qwen3 reranker/embedding (reuse through existing local runtimes, never mix vector spaces), GLiNER ONNX, Docling OCR/layout, classical ML (scikit-learn), deterministic SymPy/Z3 and Tree-sitter. Compare on real tasks before adding them. No claim that these will outperform the local Qwen.

See [full profile](full-profile.md) for all capabilities, dependencies, storage checks and smoke tests.
