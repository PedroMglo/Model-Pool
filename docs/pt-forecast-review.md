# Portuguese speech and seasonal forecast review

## Monthly demand and historical temperatures

The [results](monthly-results.json) compare 0.4.1 with the revised implementation. For a known seasonal cycle and sufficient history, the forecast combines several methods. Each method receives a weight proportional to the inverse square of its mean absolute error on shared historical windows. This reduces sensitivity to a single winner. A new component estimates the average seasonal pattern over the last three cycles and centres it on the most recent cycle. Exact historical fits, short series and series without a known cycle retain single-method selection. The result includes weights, the period, validation horizon, origin count and per-method errors. These errors are for selection and can be optimistic.

The request can specify a monthly or quarterly cadence in English or Portuguese. The planner considers an annual cycle after at least three years of observations. An explicit structured period takes precedence. Input order must already represent equally spaced observations. With fewer than four cycles, fewer than eight validation origins or an exact historical fit the ensemble stays off.

For the previously examined temperature series, mean absolute error across 72 held-out monthly values dropped from 0.1591 to 0.1274. Persistence scored 0.1461. This was development data. The annual series remained at 0.1022.

We also evaluated the [M3 monthly archive](https://zenodo.org/records/4656298) from the Monash Time Series Forecasting Repository. Each series withheld the last 18 observations. Every fifth series starting at index zero was used for development. The other 1,142 series were reserved for comparison. The metric averages 200 times absolute prediction error divided by the sum of absolute actual and predicted values. Two zeroes contribute zero. Lower is better.

| Split | Series | Previous sMAPE | Revised sMAPE | Repeat last | Repeat last year |
| --- | ---: | ---: | ---: | ---: | ---: |
| Development | 286 | 15.22% | 14.07% | 18.19% | 17.28% |
| Evaluation | 1,142 | 16.08% | 14.04% | 18.18% | 17.23% |

Of the 1,142 evaluation series, 700 improved, 441 got worse and one tied. The comparison runs the statistical provider directly. In a separate end-to-end check, 24 of those series were requested through MCP with monthly forecasts, median, outlier checks and row privacy constraints. All 24 returned the requested structure with the inferred period and no model loads. The samples overlap with the larger benchmark.

### Reproduce offline after obtaining the public archive

```bash
curl -fLsS https://zenodo.org/api/records/4656298/files/m3_monthly_dataset.zip/content -o artifacts/m3_monthly_dataset.zip
.venv/bin/python scripts/monthly_review.py dev
.venv/bin/python scripts/monthly_review.py test
.venv/bin/python scripts/field_review.py operations history monthly
```

The monthly script checks the archive digest before reading it. Run the same script from the previous wheel to recreate the baseline. The project keeps the downloaded archive under ignored artifacts for repeat evaluation.

## Portuguese recordings

For a project checkout with the full Python environment, the launcher selects the Portuguese profile for a local CLI session or an MCP client. The client can set the command to the absolute path of `scripts/model-pool-pt` and supply the single argument `mcp`. Ask in natural language and identify the spoken language when known.

```bash
scripts/model-pool-pt ask 'Mede a duração, transcreve o áudio em português europeu e procura "energética" na transcrição.' --file debate.wav
scripts/model-pool-pt mcp
```

The launcher uses `artifacts/full-pt` unless `MODEL_POOL_HOME` is set. This checkout reuses the twelve installed artifacts and their execution lock via local links. On a fresh checkout, create the project store first or set `MODEL_POOL_HOME` to an existing trusted store. A speech-only setup with the normal audio dependencies and install extra needs the following explicit downloads.

```bash
mkdir -p artifacts/full-pt
scripts/model-pool-pt install audio
scripts/model-pool-pt install whisper-small
scripts/model-pool-pt verify whisper-small
```

[Whisper Small](https://huggingface.co/Systran/faster-whisper-small) uses about 486 MB of model weights. The launcher enables `MODEL_POOL_PT_UPGRADE=1`. When the request specifies Portuguese speech, the resolver prefers Small if installed, within budget and allowed by the quality threshold. It can fall back to Base. English and unspecified speech retain multilingual support through Base. Running the usual CLI or server with the opt-in variables unset restores the original provider set. Both optional providers are excluded from `install full`. Downloading, verifying and activating a provider are separate operations. Inference stays offline. The project keeps verified snapshots, resumable downloads and the public evaluation inputs under ignored artifacts for repeat use. Switching profiles does not delete data.

The [INESC-ID WhisperLv3-EP-X model card](https://huggingface.co/inesc-id/WhisperLv3-EP-X) specifies CC BY-NC 4.0 and normalized text. This 3.09 GB candidate requires separate non-commercial research opt-in for both installation and use. It only takes precedence with an explicit European Portuguese cue such as “português europeu” or “pt-PT”. It does not supply reliable punctuation. Keep this option disabled for ordinary use.

### Measurement

The [aggregate speech results](pt-speech-results.json) cover a sample of [FalAR from INESC-ID](https://huggingface.co/datasets/inesc-id/FalAR) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The preparation script checks the audio source revision. In each official split it takes two adjacent rows at each of six evenly spaced offsets. The 24 clips contain 549 seconds of parliamentary speech from seven speaker IDs in total. The development clips contain 493 words and the evaluation clips contain 615. These are small, correlated samples of formal speech. They cannot establish accuracy for everyday conversations, other accents, overlapping voices or noisy calls.

Each MCP request asks for timing and a transcript, excludes unrelated inference and uses a temporary grant. The score is total word edits divided by reference word count, using the published `wrd` field. Case and punctuation are ignored. Spelling, diacritics and written versus numeric forms still count. An empty transcript counts as all deletions. The time checks verify ordering and bounds only. They do not measure word alignment.

All speech runs used CPU INT8. Base and Small used two threads. The regional candidate used six threads, greedy decoding, aligned words and grouping at pauses. The comparisons describe these configurations. Latency includes worker startup and model loading. Explicit Portuguese enables voice activity detection with 500 ms minimum silence. Segment ends are limited to the decoded audio. The three synthetic meeting scripts from the earlier review are a separate stress test.

| Configuration | Dev WER | Test WER | Test edits | Median test latency | Peak test RSS | Synthetic WER |
|---|---:|---:|---:|---:|---:|---:|
| 0.4.1 Base | 51.52% | 39.51% | 243 | 2.85 s | 447 MiB | 75.44% |
| Base with voice detection | 47.67% | 39.19% | 241 | 2.92 s | 371 MiB | 75.44% |
| Small with voice detection | 37.73% | 28.29% | 174 | 6.12 s | 630 MiB | 29.24% |
| EP-X with voice detection | 45.44% | 32.68% | 201 | 30.87 s | 3,054 MiB | 21.64% |

Small reduced errors relative to 0.4.1 on all 12 reserved clips. Compared with the revised Base it improved 11 clips and made one worse. EP-X won on the three synthetic recordings taken together. Base produced one empty synthetic transcript. Both optional providers returned speech on every clip. All revised providers passed the time bounds check. The original Base exceeded bounds on one development clip. The recommended Portuguese profile uses Small. Review any transcript against the audio before quoting it.

### Search and timestamp limitations

In a 42-second Portuguese slide briefing, the narration error fell from 29% to 21% with Small. An existing literal-search check still failed. The speaker said “equipa” twice and the recognizer wrote “equipe” both times. The strict meeting and concurrency run passed 11 of 12 checks with Small. Base passed all 12. The English narration scored 1.6% error in both configurations.

For a transcript search with a single word of 5 to 40 letters, the service can return up to five separately labelled spelling suggestions. It folds accents and case and allows a one-character insertion, deletion or substitution. These suggestions can be unrelated words. They never change the transcript, exact matches or counts. Requesting literal or exact search suppresses them. With Small, separate audio and video reviews located both candidate segments at 5 and 22 seconds while retaining zero exact hits. These four review and suppression checks do not replace the strict test.

### Editing a longer recording

The editing review joins the same 12 test clips in order, inserting half a second of silence at each join. It creates a 294.222-second compilation, with no additional independent recordings. The task combines duration, transcription and a search for “energética” while excluding OCR and objects. The two relevant clips start at 97.239 and 115.743 seconds. The scorer allows a five-second lead-in to each clip and counts each segment start at most once.

With a 2,100 MiB admission budget, the launcher selected Base and returned two exact hits. With a 2,300 MiB budget it selected Small. Small scored 28.46% WER and returned a single exact hit at 97.18 seconds. Base scored 36.75% on the initial run and 37.72% on repeat, with the same search hits. Transcripts may vary across runs. It transcribed the second occurrence as “energético” at 127.67 seconds. This prompted the change to retain spelling suggestions even when a different segment contains an exact hit. On repeat, the second timestamp appeared as a separate review suggestion. In literal mode only the exact match remained. A separate run requiring qualified speech providers returned only duration with partial status and zero model loads. The budgets govern estimates at admission. They are not measurements of actual memory consumption.

### Reproduce the speech comparison

The review scripts use the full project environment, ffmpeg and espeak-ng. The preparation step uses the public dataset viewer. It fails if the viewer no longer serves the reviewed revision. The explicit regional model installation below is only for research compatible with its licence. Allow time for CPU inference and run one comparison at a time with the execution slot available.

```bash
.venv/bin/python scripts/falar_sample.py
MODEL_POOL_PT_RESEARCH=1 scripts/model-pool-pt install whisper-ep-x
MODEL_POOL_PT_RESEARCH=1 scripts/model-pool-pt verify whisper-ep-x
export MODEL_POOL_HOME="$PWD/artifacts/full-pt" HF_HUB_OFFLINE=1
for split in dev test synthetic; do
  MODEL_POOL_THREADS=2 MODEL_POOL_PT_UPGRADE=0 MODEL_POOL_PT_RESEARCH=0 .venv/bin/python scripts/falar_review.py "$split" > "artifacts/trim-$split.json"
  MODEL_POOL_THREADS=2 MODEL_POOL_PT_UPGRADE=1 MODEL_POOL_PT_RESEARCH=0 .venv/bin/python scripts/falar_review.py "$split" > "artifacts/small-$split.json"
  MODEL_POOL_THREADS=6 MODEL_POOL_PT_UPGRADE=1 MODEL_POOL_PT_RESEARCH=1 .venv/bin/python scripts/falar_review.py "$split" > "artifacts/ep-$split.json"
done
.venv/bin/python scripts/falar_summary.py
.venv/bin/python scripts/provider_profiles.py
.venv/bin/python scripts/falar_edit.py
MODEL_POOL_PT_UPGRADE=1 .venv/bin/python scripts/field_review.py speech-search
```

The summary script checks row pairs, word counts and provider revisions. It retains the published 0.4.1 baseline unless the original `base-dev.json` and `base-test.json` runs are available locally. Rebuild the wheel after updating the source profiles to use new measurements in an installed environment. All provider cards remain experimental.

### Installed package checks

The [local validation report](validation-042.json) includes the editing and briefing checks and the aggregate outcomes for the installed 0.4.2 wheel. In the isolated code and math environment, `scripts/daily_audit.py dev` matched 192 expected outcomes and `scripts/daily_audit.py final` matched 168. There were 286 complete answers. The remaining 74 were expected partial answers or clarifications. No models or generative calls were needed. The operations, history and monthly reviews matched 51 expected outcomes including 47 complete answers. These workloads overlapped in time with speech testing in a separate store. Timings reflect that load. The daily audit derives cases from the checkout, so its counts can change with the files. See the [audit method](daily.md).
