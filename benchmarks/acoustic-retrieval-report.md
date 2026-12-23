# Acoustic similarity experiment

`embed_acoustic` encodes one audio excerpt into a normalized 58-dimensional
vector for cosine similarity. The experimental CPU implementation uses
PyAV and NumPy, with no pretrained weights. It summarizes signal levels
and band energy over a mono 44.1 kHz window. The worker accepts excerpts
from about 47 ms to five seconds and rejects overlength inputs.
`observe_media_v1` attaches the source interval, processing method,
representation ID and revision. The space supports audio-to-audio
queries. E5 remains available for text queries over transcribed speech.

## Independent source folds

The experiment used 40 five-second ESC-10 clips across four labels
(`clock_tick`, `dog`, `rain`, `sea_waves`). Two distinct public sources
per label and fold were selected in filename order before scoring.
For each query the index consisted of the other four original folds.
The harness checks that the original recording never appears in both
the query and its index. [Dataset and original fold methodology](https://github.com/karolpiczak/ESC-50),
[pinned corpus with checksums](esc10-acoustic-files.json).

| Method | Recall@3 | Precision@3 | MRR | nDCG@3 |
| --- | ---: | ---: | ---: | ---: |
| Fixed-seed random order | 0.113 | 0.300 | 0.458 | 0.306 |
| RMS envelope | 0.213 | 0.567 | 0.775 | 0.576 |
| Spectral texture | 0.225 | 0.600 | 0.783 | 0.635 |
| Combined descriptors | 0.228 | 0.608 | 0.817 | 0.645 |

Local feature computation took 3.7 ms p50 and 7.8 ms p95, excluding input
loading and worker startup. The measured gain of combining envelope and
spectral texture over spectrum alone was 0.010 nDCG@3. Upstream notes that
source recordings can have class-dependent bandwidth. With a common 3.5 kHz
low-pass control, combined nDCG@3 was 0.585 and spectrum-only nDCG@3 was
0.541. The remaining bandwidth effect and the four-class sample limit
generalization. Broader environments, long clips, sound-event localization,
text-to-acoustic search and semantic audio representations remain
experimental research. [Upstream dataset caveats](https://github.com/karolpiczak/ESC-50/blob/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6/README.md#caveats).

## Live PostgreSQL

The stand-alone writer populated 32 vectors from folds 1–4 in
`model_pool_eval_v1.independent_acoustic`. Eight held-out fold-5 clips
were encoded by `observe_media_v1` through MCP stdio, then searched by
`knowledge_v1` using the configured SELECT role. Recall@3 was 0.203,
Precision@3 was 0.542, MRR was 0.917 and nDCG@3 was 0.602. The two
MCP calls took 295 ms p50 and 338 ms nearest-rank p95. All eight
acoustic-only claim reviews abstained. The endpoint rejected a query
with an incompatible representation revision.
[Per-query results](results/acoustic-retrieval-v1.json).

## Reproduction

Fetch the files named in the manifest from its pinned upstream revision
under `audio/`, keeping the original names and attributions. The runner
checks every input hash. Run the local comparison with the installed
project NumPy runtime.

```sh
PYTHONPATH=src python -m benchmarks.acoustic_retrieval \
  --assets /path/to/esc10-sample --output artifacts/mm-acoustic.json
```

For the live run add `--expected-database home_knowledge`,
`--admin-dsn-file /private/evaluation-writer.dsn` and
`--reader-dsn-file /private/evaluation-reader.dsn`. The external writer
uses the dedicated acoustic relation. The MCP receives only the read-only
provider connection.
