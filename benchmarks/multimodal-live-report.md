# Public multimodal pilot on the local PostgreSQL instance

This is a bounded integration and quality pilot. The dataset contains six
public Python tutorial pages (English and Portuguese), six licensed COCO
validation images and captions, two short COCO montages with known cuts, two
FalAR excerpts and two AMI headset excerpts. The montages supply controlled
visual ground truth. The recordings contain real speech. The PostgreSQL
result rows include only those public sources and derived outputs.
[Python documentation licence](https://docs.python.org/3/license.html),
[COCO terms](https://cocodataset.org/#termsofuse),
[FalAR manifest](falar-files.json),
[AMI manifest](ami-audio-files.json).

## Live database proof

PostgreSQL 18.7 and pgvector 0.8.2 ran on the user's existing local instance.
The external runner populated `model_pool_eval_v1.text_passages` and
`model_pool_eval_v1.visual_evidence` in `home_knowledge`. The current
evaluation batch has 62 E5 passages (44 document chunks and 18 transcripts)
and 24 CLIP vectors (six images, 12 sampled frames and six captions).
Repeated experiments scope queries by `metadata.evaluation_batch`.
The original `search.chunk_embeddings` tables inspected in `home_knowledge`
and `personal_knowledge` had no indexed rows to compare. The two evaluation
tables and a dedicated expiring SELECT role are the database changes.

The MCP stdio test discovered both approved providers, produced a 512-dimensional
CLIP query, returned the correct horse category first, and abstained on
a claim when supplied with visual observations alone. The tests rejected
an E5 query against the CLIP index and rejected a writer connection in the
read-only adapter. The external runner used the existing local Unix
transport and kept server authentication in place. The MCP performed the
search using the scoped reader identity.

## Retrieval, K=3

Relevance is source-topic or annotated category membership. These scores
measure retrieval of the right material. The topical document labels do not
measure answer accuracy. The image-to-image query excludes its own image.
The image-to-caption test can retrieve the original associated caption.
Latency includes an authenticated database connection and the temporary
local transport. These search timings exclude query-vector encoding.

| Arm | Queries | Recall | Precision | MRR | nDCG | p50 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Documents, FTS with all terms | 6 | 0.000 | 0.000 | 0.000 | 0.000 | 78 ms |
| Documents, FTS with any term | 6 | 0.141 | 0.667 | 0.917 | 0.716 | 66 ms |
| Documents, dense E5 | 6 | 0.197 | 0.944 | 1.000 | 0.951 | 82 ms |
| Documents, hybrid with any-term FTS | 6 | 0.193 | 0.889 | 1.000 | 0.922 | 69 ms |
| Documents, all-term hybrid + reranker | 6 | 0.192 | 0.889 | 1.000 | 0.912 | 1,483 ms |
| Text → image | 6 | 0.833 | 0.556 | 0.917 | 0.833 | 68 ms |
| Text → video frame | 6 | 0.625 | 0.833 | 1.000 | 0.883 | 67 ms |
| Image → other image | 6 | 1.000 | 0.333 | 1.000 | 1.000 | 64 ms |
| Image → caption | 6 | 1.000 | 0.667 | 1.000 | 1.000 | 70 ms |
| Text → transcribed audio | 4 | 0.475 | 0.667 | 1.000 | 0.765 | 69 ms |

For text → image, the top result belonged to the requested class for five of
six prompts. YOLOS found the target class in five of six photos. The dense
document baseline led this pilot. The earlier synthetic pilot favored a
reranked shortlist on Recall@3. The measured trade-off depends on the corpus
and relevance definition. The suite keeps the selectable baselines and
reports the cost of each stage.

## Video and speech

| Sampling on each 12 s montage | Selected PT / EN | Expected cuts recovered | Correct OCR scenes PT / EN | Wall time PT / EN |
| --- | ---: | ---: | ---: | ---: |
| Uniform | 24 / 24 | 4/4 | 2 / 3 | 10.11 / 11.42 s |
| Scene only | 3 / 3 | 4/4 | 2 / 2 | 1.56 / 1.55 s |
| Adaptive | 6 / 6 | 4/4 | 2 / 2 | 2.75 / 2.83 s |
| Adaptive with thumbnail deduplication | 5 / 5 | 4/4 | 2 / 2 | 2.57 / 2.32 s |

The cut matches were within 0.3 s. Scene-only selection used 87.5% fewer
inferred frames than uniform on these static montages. All arms decoded the
same underlying media. The reduction in inference did not recover the
English OCR event found by uniform sampling. Thumbnail deduplication
suppressed nine repeated eligible probes per clip and reduced the final
adaptive selection by one frame. Peak worker-tree RSS for these runs was
approximately 480 MiB. The two clips combining real speech with a controlled
still yielded 12 frame-to-transcript links. Independent interval checks
verified all 12 against `start ≤ frame < end`.

Whisper Base produced weighted WER of **38.0% PT** (35/92 word edits on FalAR)
and **18.7% EN** (14/75 on AMI). These are small, different corpora, so they
do not establish a language-level comparison. Audio retrieval uses text
representations of transcribed segments. A native acoustic space,
diarization, native video embeddings, scene classification and external
generative-answer evaluation remain research work. The CPU pilot does not
establish peak attributable VRAM or concurrent-load behavior.

[Results and per-case evidence](results/multimodal-live-postgres-v1.json).

## Reproduction

The first command reads the two verified COCO archives from an existing,
authorized cache and fetches the six public Python tutorial pages. The second
reuses verified local FalAR and AMI material. Neither command provisions
model weights. The third is an external benchmark runner. Use existing
operator-controlled DSN files and a dedicated reader role. The runner
creates or updates only its marked evaluation schema in the expected
database and grants access to the named reader.

```sh
PYTHONPATH=src python -m benchmarks.multimodal_pilot \
  --coco /path/to/verified/COCO-cache --output artifacts/mm-public.json
PYTHONPATH=src python -m benchmarks.multimodal_derivatives \
  --asset-repo /path/to/verified/benchmark-assets \
  --input artifacts/mm-public.json --output artifacts/mm-expanded.json
PYTHONPATH=src python -m benchmarks.public_postgres_pilot \
  --admin-dsn-file /private/evaluation-writer.dsn \
  --reader-dsn-file /private/evaluation-reader.dsn \
  --expected-database home_knowledge \
  --input artifacts/mm-expanded.json --output artifacts/mm-postgres-results.json
```

Use the versioned representation descriptors in the report and the approved
source checksums in the input manifest. Keep DSNs, certificates and credentials
in operator-owned storage.

## Verification

The full project suite completed 712 tests with five skips. The benchmark
suite passed all 1,000 tests. The ten multimodal tests, including the live
CLIP and video scene worker checks, also passed in a network namespace
with only an inactive loopback interface.
