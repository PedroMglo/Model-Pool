# Independent PT/EN multimodal evaluation

The follow-up used two recordings of Article 1 of the Universal Declaration
of Human Rights and two naturally produced videos. The Portuguese video is
an AMAERJ award announcement. The English video is archival Apollo 11 footage
of the plaque unveiling. The benchmark includes three human-written
structured summaries of public sources as retrieval targets. The pinned
inputs, source references and per-run data are in the
[results JSON](results/independent-multimodal-v1.json). [Portuguese recording](https://commons.wikimedia.org/wiki/File:Universal_Declaration_of_Human_Rights_-_por_-_as_-_Art1.ogg),
[English recording](https://commons.wikimedia.org/wiki/File:Universal_Declaration_of_Human_Rights_-_eng_-_ks_-_Article_1.ogg),
[AMAERJ announcement](https://commons.wikimedia.org/wiki/File:Comercial_Pr%C3%AAmio_AMAERJ_Patr%C3%ADcia_Acioli_de_Direitos_Humanos.webm),
[NASA Apollo 11 Video Library](https://www.nasa.gov/wp-content/uploads/static/history/alsj/a11/video11.html).

## Live PostgreSQL and MCP

An external benchmark loaded 21 E5 rows and 24 CLIP rows into
`model_pool_eval_v1.independent_text` and
`model_pool_eval_v1.independent_visual` on the existing local PostgreSQL
18.7/pgvector 0.8.2 instance. Existing pilot relations retained their data.
The MCP server connected over stdio with a scoped reader. It searched both
representations in a single request and preserved each provider's results
and rank provenance. The two temporal tests combined a source identifier
with a half-open interval. Every returned frame fell within its annotated
scope.

The two retrieval prompts shared one gold set per prompt consisting of
the structured record and frames within the annotated interval. All arms
used the same gold set and K. Timing covers the MCP call and authenticated
database queries and excludes query encoding.

| Strategy | Recall@3 | Precision@3 | MRR | nDCG@3 | p50 / p95 | Found both evidence types |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| E5 hybrid, structured records | 0.163 | 0.333 | 1.000 | 0.469 | 96 / 118 ms | 0/2 |
| CLIP dense, sampled frames | 0.365 | 0.833 | 0.750 | 0.765 | 88 / 104 ms | 0/2 |
| Combined RRF | 0.327 | 0.667 | 1.000 | 0.704 | 195 / 206 ms | 2/2 |

With two samples, the nearest-rank p95 is the observed maximum. RRF improved
cross-modal coverage and used a slot in the shortlist for the structured
record. CLIP alone recovered one more relevant frame across the two queries.
The transcripts also retrieved the related structured record first in both
video-to-record lookups. The mixed shortlist with textual reranking and NLI
took 2.24–2.47 s. Both stated claims received documentary support and both
unanswered claims received `insufficient_evidence`. The inputs checked by
NLI were structured text, OCR or transcripts. The two cases measure
functional behavior. The wider contradiction results remain in the
[document knowledge pilot](document-knowledge-pilot.md).

## Media quality and cost

Whisper Base produced 10 word edits over 29 reference words on the PT
recording (34.5% WER) and 2 over 30 on the EN recording (6.7% WER).
The references describe the text expected from the article readings.
Results depend on the recording, speaker, wording and silence.

| Sampling | PT frames / OCR phrases | EN frames | PT / EN wall time |
| --- | ---: | ---: | ---: |
| Uniform | 24 / 1 of 4 | 24 | 15.40 / 10.54 s |
| Scene only | 2 / 0 of 4 | 1 | 3.63 / 3.23 s |
| Adaptive | 12 / 1 of 4 | 12 | 8.52 / 6.43 s |
| Adaptive with thumbnail deduplication | 12 / 1 of 4 | 12 | 8.49 / 6.37 s |

All modes decoded the videos. Adaptive inference used half as many frames as
uniform on both clips. Deduplication skipped zero eligible probes in these
recordings. The adaptive PT/EN runs took about 18/8 wall seconds per minute of
video. All 90 returned frame-to-transcript links across the eight video runs
matched the segment intervals. YOLOS detected people in 13 of 14 annotated
positive frames for uniform PT sampling and reported one false positive
over five annotated graphics frames. Adaptive sampling detected people in
6 of 7 positives and reported zero false positives over one graphics frame.
This is frame-level presence scoring. Bounding box quality is pending.

The current cut threshold detected one of three independently annotated
major picture transitions in the award clip. The Apollo clip stayed on
one camera and had zero detections. In a separate probe ablation on those
same videos, reducing the normalized RGB threshold from 0.20 to 0.16
detected all three annotated transitions. At 0.08 it detected the same
three plus six additional changes. The 0.16 setting needs held-out
validation, especially on camera movement and rapid cuts.

Workers ran offline on the local CPU with two threads per request and a
zero-VRAM policy. Peak video worker-tree RSS was approximately 553 MiB.
In three simultaneous Whisper pairs the runtime admitted one request and
returned `busy` for the other in 0.7–2.1 ms. Admitted requests took
1.24–1.34 s. Standalone runs took 1.06–1.26 s. In a repeat of the admission
test, 56 device-wide RTX 4060 samples at 250 ms observed 2 MiB of memory use
and 0% utilization throughout the CPU workload. A separate
[acoustic similarity experiment](acoustic-retrieval-report.md)
measured a direct audio baseline. Sustained mixed load, learned audio/video
embeddings, sound events, speaker diarization and broader visual-model
comparisons remain qualification work.

## Reproduction

Download the four pinned assets into an operator-owned directory by their
manifest names. The benchmark verifies SHA-256 before decoding. It
converts the original NASA MPEG into a bounded MP4 in a temporary directory.
Keep installed project runtimes and model weights available locally.
[udhr-pt.ogg](https://upload.wikimedia.org/wikipedia/commons/9/93/Universal_Declaration_of_Human_Rights_-_por_-_as_-_Art1.ogg),
[udhr-en.ogg](https://upload.wikimedia.org/wikipedia/commons/f/f9/Universal_Declaration_of_Human_Rights_-_eng_-_ks_-_Article_1.ogg),
[award-pt.webm](https://upload.wikimedia.org/wikipedia/commons/4/4c/Comercial_Pr%C3%AAmio_AMAERJ_Patr%C3%ADcia_Acioli_de_Direitos_Humanos.webm),
[apollo-plaque.mpg](https://www.nasa.gov/wp-content/uploads/static/history/alsj/a11/a11v_1095240.mpg).

```sh
PYTHONPATH=src python -m benchmarks.independent_multimodal prepare \
  --assets /path/to/assets --output artifacts/mm-independent-bundle.json
PYTHONPATH=src python -m benchmarks.independent_multimodal study \
  --assets /path/to/assets --output artifacts/mm-independent-study.json
PYTHONPATH=src python -m benchmarks.independent_multimodal live \
  --bundle artifacts/mm-independent-bundle.json --expected-database home_knowledge \
  --admin-dsn-file /private/evaluation-writer.dsn \
  --reader-dsn-file /private/evaluation-reader.dsn \
  --output artifacts/mm-independent-live.json
```

The audit of the earlier [public pilot](multimodal-live-report.md) gives
the separate fixture and the previous COCO, FalAR and AMI baselines.
The live runner requires an already authorized database, pgvector and
the named read-only login. Setup uses the provided writer only for the two
benchmark relations. Keep DSN files under operator control.
