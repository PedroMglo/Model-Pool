# Issue #22 validation

## Baseline and compatibility

The default branch at inspection was `2104669` (0.2.1). Its 37 tests passed in a network namespace. The working qualification checkout was on `feat/local-qualification` at `803ec8f`, with 27 modified and 220 untracked files. That work stayed in its checkout. During implementation the default branch advanced to `cec1be4` (0.5.1). The integration branch starts at that commit and reuses its graph, admission policy, worker supervision, and evidence pipeline. The comparison below uses `cec1be4` as its baseline.

| Check | Baseline | Integration branch |
| --- | --- | --- |
| Application suite on Fedora, Python 3.12.13 | 802 discovered, 28 skipped | 824 discovered, 28 skipped, zero failures |
| Installed-package CI matrix, Python 3.11.15, 3.12.13 and 3.13.14 | — | Each ran 824 application tests (42 skips) and 1,048 benchmark tests (one skip), with zero failures |
| Frozen benchmark test suite | 1,048 discovered, one skipped | 1,048 discovered, one skipped |
| Genuine MCP stdio preflight | Passed | Passed in all three Python environments. Exact tool schema and stable AST response equality against `cec1be4`. |
| Installed E5 embedding for a fixed Portuguese sentence | Passed offline | Exact result and vector equality, with the same provider provenance and representation ID |
| README and OpenCode configuration | README contract passed | README contract passed. The v2 OpenCode example validated against the published JSON Schema. |
| Knowledge PostgreSQL job | Existing workflow retained | 12 discovered, two skips, zero failures against the locally installed pgvector 0.8.2/PostgreSQL 18 image. That image is a local substitute for the workflow's pinned image digest. |

The tool suite's existing skips cover unconfigured optional fixtures, dependencies and real weights. CI-equivalent commands ran from packages built in three isolated local environments. Tests and stdio ran without external networking. GitHub-hosted CI, README, and PostgreSQL jobs on the baseline failed before starting because of the account's billing/spending configuration. No paid runners were enabled. [Baseline CI annotations](https://github.com/PedroMglo/Model-Pool/actions/runs/51360084387)

Two issues surfaced while validating the change. The workflow checksum in a synthetic benchmark test now follows the current workflow while the historical receipts remain sealed. The stdio preflight initially hit a failure at the final statistics request when run concurrently against the shared default home. Running it with an isolated home passed, including on all three Python versions.

The specialist inventory recognized 12 installed catalog entries on `cec1be4`: `nli-minilm`, `e5-small`, `mmarco-minilm`, `gliner-backbone`, `gliner-multi`, `docling-tableformer`, `docling-heron`, `tesseract-fast`, `jina-code`, `whisper-base`, `clip-int8`, and `yolos-int8`. The catalog and existing artifact data stayed in place. E5 retained `intfloat/multilingual-e5-small@614241f622f53c4eeff9890bdc4f31cfecc418b3:onnx-fp32:e5-mean-l2-v1`. The installed package name, both executables, the Python import and the existing model store remain valid.

GitHub repository ID `R_kgDOWXKOQQ` was verified before and after the rename to `PedroMglo/Model-Pool`. Existing issue URLs were updated where referenced by the project docs.

## Timing, contention and memory

Fedora 44, AMD Ryzen AI 9 HX 370, 24 logical CPUs, 31,181 MiB RAM. Times are milliseconds. Cold dispatch measured the first operation in each of 30 fresh interpreters after imports. Warm dispatch uses the actual specialist setup and home lock with a stub worker. The combined fixture includes thread handoff for a stub specialist and an in-process stub completion. The real AST row includes starting and communicating with a worker.

| Measurement | Repetitions | Baseline p50 / p95 | Integration p50 / p95 |
| --- | ---: | ---: | ---: |
| Shared specialist planner preview | 2,000 | 0.096462 / 0.124504 | 0.081894 / 0.099528 |
| Pool selection alone | 20,000 | — | 0.000481 / 0.000511 |
| Warm specialized dispatch | 10,000 | 0.072106 / 0.080672 | 0.059382 / 0.066475 |
| Cold specialized dispatch | 30 | 3.530560 / 4.145090 | 0.357705 / 0.397590 |
| Held lock rejection | 10,000 | 0.076003 / 0.114306 | 0.062538 / 0.101421 |
| Real isolated AST worker | 30 | 25.888146 / 34.835204 | 25.754373 / 36.684733 |
| Combined local fixture | 1,000 | — | 0.079130 / 0.252346 |

The typed no-prompt path avoids running the text rules. The deterministic selector is well within the 5 ms p95 target. The parent warm RSS high-water mark was 44,740 KiB before and 40,948 KiB after. Maximum AST worker RSS was 44,236 KiB before and 40,948 KiB after. The isolated worker wall clock includes OS scheduling and worker startup. Contention during an active stream is covered by a separate-process test. Tests also cover unavailable models, unsupported features, explicit capability bypass, ordered combined execution and provenance, and reservation release after timeout and cancellation.

```sh
PYTHONPATH="$PWD/src" unshare -Urn .venv/bin/python -m unittest discover -s tests -v
PYTHONPATH="$PWD/src" unshare -Urn .venv/bin/python -m unittest discover -s benchmarks -v
PYTHONPATH="$PWD/src" unshare -Urn .venv/bin/python scripts/route_benchmark.py
```

The timing script can target the baseline by pointing `PYTHONPATH` to an archive of its `src` directory.

## Real local inference

The separately managed local Ollama 0.24.0 instance listed `qwen3:8b` and `qwen3-embedding:0.6b`. The host's separate Ollama 0.40.13 endpoint listed no installed models. A transient loopback relay attached to the existing isolated instance with its model store mounted read-only and cloud disabled. The smoke used `qwen3:8b`, revision `500a1f067a9f782620b40bee6f7b0c89e17ae61f686b92c24933e4ca4b2b8b41`. It left the runtime's existing 30-second keep-alive policy in place.

On the integration branch the model was initially nonresident. The listener discovered the stable model ID, streamed three completion events and `[DONE]`, and returned HTTP 200, route `llm`, reason `explicit_model` and `OK` with finish reason `stop`. The request used 21 prompt and 2 completion tokens. It took 2,687.021 ms end to end with potentially warm filesystem cache. Pool selection took 0.031 ms, lock acquisition 0.479 ms, health and resource admission 29.086 ms, and the wait for runtime headers 2,626.967 ms. The earlier non-streaming request through the same provider adapter on the initial architecture branch also returned `OK` and took 34,187.979 ms with a previously cold model.

The API's sampled RSS went from 51.75 to 51.89 MiB and its CPU time increased by 0.01 s. The RTX 4060 Laptop GPU was at 2 MiB before and 5,468 MiB after the request. The runtime reported 5,951,328,384 resident VRAM bytes at a 4,096-token context. System available RAM bottomed at 20,797 MiB during the request. Runtime allocation and host GPU samples use different accounting.

## Evidence limits

This check establishes plumbing with installed weights. Tool-call continuation and disconnect behavior use fixtures, and the OpenCode executable was absent on the host. The OpenAI-compatible runtime response does not split model load time from generation time. Runtime residency and aggregate VRAM, where available, are observations. Model-Pool manages its own reservation and workers, and combined plans run serially. Model quality, selection, tuning and broader roadmap work remain outside this issue.
