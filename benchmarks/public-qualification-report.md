# Public PDF, video and speech qualification

This pass adds four downloaded PDFs, two held-out public videos and four
additional minutes from one AMI meeting. Source documents and media are
pinned by checksum. The reports contain aggregate measurements, query
scores and evidence locators. The recordings and extracted document bodies
stay in the benchmark workspace.

## Documents and PostgreSQL

The ten selected pages cover native Portuguese legal text across two
columns, an English historical scan with an inherited text layer, and two
differently structured English tables. `read_page` returned all ten pages,
including native extraction on the six born-digital pages and selective
OCR on the four historical pages. Docling projected source-page
references for all requested pages. The simple table recovered text for
all five reviewed rows, with 19 of 25 cells in the exact reference
positions. The complex table recovered both reviewed rows. Peak Docling
worker-tree RSS was about 1.44 GiB in this corpus.
[Portuguese ECHR publication](https://www.echr.coe.int/documents/d/echr/convention_por),
[NASA press kit](https://science.nasa.gov/wp-content/uploads/2023/09/Apollo_11.pdf),
[W3C simple table](https://www.w3.org/WAI/WCAG22/working-examples/pdf-table-headers/table-example-repaired.pdf),
[W3C complex table](https://www.w3.org/WAI/WCAG21/working-examples/pdf-complex-table/complex-table.pdf).

Three chunking strategies shared the same E5 revision and the same
560-character cap. Fixed and recursive variants used the page extraction.
The layout arm segmented Docling blocks and independently encoded
table rows with their inferred headers. It produced 162 chunks for a
comparable input character count. Fixed used 39 chunks and recursive used
42. Encoding the layout arm took about 5.0 s, compared with about 1.8 s
for the two page-based approaches.

An external runner loaded 243 E5 vectors into the dedicated
`model_pool_eval_v1.public_pdf_passages` relation on the existing local
instance. The MCP performed read-only retrieval over stdio. The table
uses eight PT/EN questions with reviewed page references and short answer
anchors. nDCG ranks all chunks from the correct page as relevant. The
answer metric requires the expected anchors together in a returned chunk.
These measures score proximity to the source and textual coverage.

| Chunking and retrieval | Page nDCG@4 | Answer anchor in top four | MCP p50 / p95 |
| --- | ---: | ---: | ---: |
| Fixed dense | 0.674 | 8/8 | 79 / 102 ms |
| Recursive dense | 0.647 | 8/8 | 78 / 129 ms |
| Layout and table rows dense | 0.442 | 7/8 | 74 / 95 ms |
| Recursive lexical, any term | 0.277 | 5/8 | 77 / 111 ms |
| Recursive hybrid | 0.446 | 7/8 | 80 / 123 ms |
| Recursive hybrid with reranking | 0.705 | 8/8 | 1,388 / 1,685 ms |

The nearest-rank p95 is the observed maximum with eight cases. Fixed
dense delivered every answer anchor at lower latency than the reranked
route. The naive layout arm fragmented the evidence and remains a
benchmark comparator. Test paragraph packing and hierarchical expansion
under the same index and context budgets before changing defaults.

### Claim review

The MCP also reviewed eight labeled claims against their scoped source
pages. Four dense excerpts and two reranked excerpts both produced five
correct judgments, including three correct abstentions. In the first arm
the NLI model labeled a supported Portuguese claim as contradicted. The
reranked shortlist changed that judgment to insufficient evidence. Both
arms abstained on the supported Apollo inscription and on the intentionally
incorrect school enrollment count. These cases keep claim and citation
accuracy open for qualification.

### Isolated comparison with the installed Paperless OCR engine

The same public PDF pages were rasterized to 1,800 pixels on the longest
edge. The comparison ran OCRmyPDF 17.12.1 from the installed Paperless
container image in a one-off container with networking disabled. Both
engines used the appropriate PT or EN language. The OCRmyPDF profile
enabled rotation, deskew and PDF/A output. Text from that output and
the publisher text reference was read with Poppler. This compares the
container's OCR engine and a fixed profile. The installed application
database and its consumption workflow are outside this run.

| Raster case | Model Pool CER / WER | OCRmyPDF CER / WER | Model Pool / OCRmyPDF unordered word recall |
| --- | ---: | ---: | ---: |
| Portuguese two-column page | 0.17% / 0.85% | 56.8% / 68.2% | 99.2% / 98.9% |
| English table | 0.0% / 0.0% | 0.64% / 3.03% | 100% / 97.0% |
| English NASA historical page | 2/2 anchors | 2/2 anchors | — |

The Portuguese page's comparable unordered scores show that reading
order dominates the large gap in CER and WER. The NASA legacy text
layer was unsuitable as exact ground truth, so the benchmark scores
two visually verified anchors. OCRmyPDF produced files with searchable
text for these cases. PDF/A conformance was outside this evaluation.
[OCRmyPDF processing options](https://ocrmypdf.readthedocs.io/en/latest/cookbook.html).

## Held-out video

The 30-second Brazil campaign clip supplies fast cuts, motion and English
subtitles. The 63-second Brazilian news clip supplies an animated intro,
a long speaker shot and a closing title. One reviewer annotated the cuts.
The evaluation uses a 0.32-second matching tolerance. Each prediction and reference can match
once. These clips were separate from the initial threshold development
clip.
[Brazil campaign](https://commons.wikimedia.org/wiki/File:Government_Actions.webm),
[Minuto Brasil](https://commons.wikimedia.org/wiki/File:Minuto_Brasil_-_11-07-19.webm).

| RGB threshold / cooldown | Campaign cuts matched / reference | Unmatched campaign detections | News cuts matched / reference |
| --- | ---: | ---: | ---: |
| Standard, 0.20 / 0.70 s | 8/25 | 0 | 2/2 |
| Sensitive, 0.16 / 0.70 s | 20/25 | 0 | 2/2 |
| 0.16 / 0.24 s | 20/25 | 2 | 2/2 |

The sensitive mode is opt-in. The lower cooldown produced two extra
detections without recovering another annotated cut. The fixed-frame
OCR comparison recovered all eight English phrases with either full-frame
or subtitle-region input. Median OCR time fell from 163 to 82 ms on those
same frames. On the news clip the full frame recovered both Portuguese
labels and the selected region recovered one of two. A region is useful
when consumers know where the relevant text appears.

The real worker decoded the campaign in both modes. Standard produced
9 sampled frames and scene intervals in 8.96 s. Sensitive plus region
OCR produced 21 sampled frames and scene intervals in 12.25 s. All 20
OCR excerpts from the second run kept their normalized region. The tram
query recovered the expected interval in the top three for both modes.
Peak worker-tree RSS was about 508 MiB across these two runs.

## Speech activity and speaker clustering

Four non-overlapping 60-second intervals from AMI ES2004a were scored
on a 20 ms grid against the manual speech segments. The installed
Faster Whisper package supplied its bundled Silero VAD.
[AMI audio and annotations](https://groups.inf.ed.ac.uk/ami/download/).

| Activity method | Precision | Recall | F1 | p50 per minute |
| --- | ---: | ---: | ---: | ---: |
| Fixed RMS threshold | 0.894 | 0.222 | 0.355 | 0.27 ms |
| Bundled Silero VAD | 0.998 | 0.635 | 0.776 | 76.2 ms |

The experimental `detect_speech_activity` operation returned five
source-timed detections from a 16-second AMI excerpt in 197 ms through
the supervised worker. The same excerpt returned five detections through
MCP stdio. The capability returns intervals independently of transcription.
This English meeting leaves quiet and overlapping speech as an important
recall gap.

The speaker diagnostic supplied an oracle choice of 104 mostly
single-speaker windows and the known count of four speakers. Cepstral
K-means obtained 49.0% accuracy after optimal label permutation. The
majority-speaker control was 62.5%. This failed the acceptance gate for
adding a diarization capability. Independent PT/EN speaker and event
localization benchmarks remain open.

## Reproduction

Fetch the named assets by the manifest URLs and verify through the
benchmark loaders. The PDF runner uses Poppler and installed Model Pool
weights. To compare OCR, supply the existing Paperless image digest to
`--paperless-image`. The held-out video runner accepts
`--tessdata` for the installed Tesseract files and `--runtime` for actual
model-worker tests. The AMI experiment accepts the cached original mix and
the official v1.6.2 annotation archive. Its script records both checksums.

```sh
PYTHONPATH=src python -m benchmarks.public_pdf_qualification prepare \
  --assets /path/to/public-assets --paperless-image "$PAPERLESS_IMAGE" \
  --output artifacts/public-pdf-bundle.json
PYTHONPATH=src python -m benchmarks.public_pdf_qualification live \
  --bundle artifacts/public-pdf-bundle.json --expected-database home_knowledge \
  --admin-dsn-file /private/evaluation-writer.dsn \
  --reader-dsn-file /private/evaluation-reader.dsn \
  --output artifacts/public-pdf-live.json
PYTHONPATH=src python -m benchmarks.video_qualification \
  --assets /path/to/public-assets --tessdata /path/to/tessdata --runtime \
  --output artifacts/public-video.json
OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 PYTHONPATH=src python -m benchmarks.speech_activity_qualification \
  --audio /path/to/ES2004a.Mix-Headset.wav \
  --annotations /path/to/ami_public_manual_1.6.2.zip --runtime \
  --output artifacts/ami-activity.json
```

[Measured rows](results/public-qualification-v1.json).
