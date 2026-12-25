# Multimodal intelligence extension

## 23 December 2026 · Current evidence

The [public comparison](../benchmarks/generic-multimodal-report.md)
exercises exact image and time projections, a versioned acoustic encoder,
independent COCO concepts, interval filters, source gaps, speech and OCR.
The [complex-source study](../benchmarks/complex-report.md) combines
spreadsheets, native and scanned documents, video, speech and tables in
separate databases. A [bounded question](adr/0007-granted-source-questions.md)
can use one to four granted sources without a persistent index. Require
paired per-source controls before changing selection or presentation.
Original-document comparisons ran locally, separately from all public
results. The public PostgreSQL pilot verified value parity as well as
ranked results. The MCP receives only a registered reader.

## Follow-up audit and release gates

The local worktree already contains the first three ADRs, the v1 knowledge
tools, a PostgreSQL projection, the public PDF and video study, and separate
CLIP, E5 and acoustic experiments. The 720 project and 1,000 benchmark tests
from the previous pass missed a real image OCR projection failure. The
structured analysis returns a page summary while the worker operation
carries the OCR flags. An actual image must survive the full MCP round trip.

| Work | Required evidence | Issue |
| --- | --- | --- |
| Original-document matching | Match only exact original digests in an operator-supplied export. Count missing, duplicate, empty and failed inputs independently. Distinguish extraction agreement from accuracy. | #6, #14 |
| Normalization and references | Replay images, timed media, structured records and document pages. Preserve excerpt identity, processing, quality, root source and source-local coordinates. Explicitly exclude unavailable and non-textual material from NLI. | #7, #16 |
| Retrieval and representation safety | Validate processing and modality as well as vector identity before searching. Test common retrieval over independent public data with scoped read-only pgvector, alternate methods and diagnostic negatives. | #4, #21 |
| Measured additions | Compare subsegment retrieval, source diversity, deterministic evidence checks, entity linking, temporal coverage and visual similarity against existing baselines. Promote only after a measured benefit on independent inputs. | #7, #16, #21 |
| Runtime | Retain supervision and per-operation limits, report latency, memory, failures and concurrent load. Keep the hardware campaign and broader qualification open where evidence is incomplete. | #8, #15 |

Use the existing issues. The MCP receives neither credentials nor writable
resources from callers. Private comparisons are local, separate from the
public qualification tables. No consumer integration is part of these gates.

The audit of [#16](https://github.com/PedroMglo/Model-Pool/issues/16)
found live PyAV sampling, Whisper timestamps, Tesseract frame OCR, YOLOS
detections and CLIP image/text scoring. The existing field report covers
cut timing, OCR and part of the speech evaluation. COCO/Open Images studies
found that the value of fusion depends on the ranking metric and corpus.
The weak Portuguese speech and rapid-cut cases remain acceptance items.
Docling/GLiNER and the v1 source-linked document pipeline operate on
textual derivatives. See [field results](field-review.md) and
[capability readiness](../benchmarks/readiness.md).

| Phase | Acceptance |
| --- | --- |
| Common evidence | The v1 contract handles modality, temporal and spatial locators, derivation, exact representation identity, and model provenance. The multi-provider path and temporal filters passed the disposable and live PostgreSQL checks. |
| Visual and temporal | Reuse installed CLIP for independent text queries and frame vectors in its shared image/text space. Compare uniform, scene-only and adaptive coverage at the same inference budget. |
| Public-data real PostgreSQL pilot | The external experiment creates dedicated evaluation objects. PostgreSQL holds each exact representation separately. The read-only retrieval adapter and consumer composition use the same normalized contract. |
| Audio and video evidence | Independent public footage qualifies bounded cut sensitivity and caller-selected OCR regions as experimental options. Four AMI intervals measure the experimental voice activity detector. Character-level OCR and wider language and camera coverage remain acceptance work. |
| Extensions | The spectral-envelope descriptor passed independent-fold and live pgvector similarity tests. After replication a [separate encoder projection](adr/0008-acoustic-projections.md) is available experimentally. SigLIP2 remains an external challenger. One AMI speaker clustering control scored below the majority baseline. Further work needs sound event annotations, a new vocabulary for visual transfer and a use case for video-native spaces. |
| Promotion | Require independent PT/EN test corpora, paired retrieval metrics, error analysis, RAM and VRAM with hardware/load context, and repeatable read-only database and MCP evidence. |

The contract fuses ordinal rankings across independent spaces only when
requested explicitly. A shared embedding space requires an exact matching
identity, model revision, dimensionality and processing definition. Video
frame vectors inhabit the CLIP image space. Acoustic texture uses a dedicated
experimental space. The learned acoustic mean has its own identity and a
strict five-second window. Whole-video temporal spaces remain unqualified. Text NLI
reviews extracted transcripts, OCR and other source-linked text. Visual
detections and generated inferences remain directly traceable evidence.

[Architecture decision](adr/0003-multimodal-evidence.md) ·
[First public-data PostgreSQL pilot](../benchmarks/multimodal-live-report.md) ·
[Independent PT/EN media and mixed search](../benchmarks/independent-multimodal-report.md) ·
[Acoustic similarity experiment](../benchmarks/acoustic-retrieval-report.md) ·
[Held-out PDFs, cuts, OCR regions and voice activity](../benchmarks/public-qualification-report.md).

The [cut-cadence trial](../benchmarks/results/video-cut-cadence-v1.json)
held the earlier annotations, threshold (0.16), cooldown (0.70 s) and
tolerance (0.32 s) fixed on both public clips. The 0.24 s interval matched
22 of 27 annotated cuts with zero unmatched detections. Doubling comparison
frequency to 0.12 s matched 21 with zero unmatched detections. The 0.48 s
interval matched 18 with four unmatched detections. Keep the existing
interval. The result covers these clips and the offline frame-difference
probe. It supports no change to default cut detection or production routing.

```bash
python -m benchmarks.video_qualification --assets "$ASSETS" --cadence-only --output "$OUT"
```
