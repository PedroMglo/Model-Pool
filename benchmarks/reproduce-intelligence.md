# Reproducing the document and multimodal experiments

[Protocol](complex-plan.md) · [Multimodal results](generic-multimodal-report.md) ·
[Mixed-source results](complex-report.md)

Use the project checkout and a local Python 3.12 environment with the
project's inference, evaluation, sheets and PostgreSQL extras. The full
offline trial needs the existing verified catalog snapshots. PyArrow
is a client-only dependency for the HotpotQA source conversion. FFmpeg,
eSpeak NG and Flite are used for controlled fixtures. The commands below
assume Bash, an operator-managed project directory and assets already
available locally. No inference script needs to acquire weights, connect to
a hosted model or forward a source file. Respect the original data licenses.

```bash
umask 077
export PYTHONPATH="$PWD/src:$PWD/tests:$PWD"
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
export OMP_NUM_THREADS=2 OPENBLAS_NUM_THREADS=2 MKL_NUM_THREADS=2
d=artifacts/intelligence-replay
c="$d/complex"
u="$d/uner"
a="$d/answerability"
mkdir -p "$d" "$c/holdout" "$u" "$a"
```

Run each measured client separately. For disconnected trials on Linux,
prefix Python with `unshare -Urn` if user namespaces are available.
Leave loopback networking available for database tests. Keep all raw
inputs, projections, predictions, grants and connection files outside
Git. Reuse prepared inputs for repeat queries. Some generators require a
fresh directory. Do not overwrite another run.

## Original sources and local names

* [Pirá release](https://github.com/C4AI/Pira/tree/4666d88f1ecec8c3662de3ffaa0d313d924529c2/Data)
  supplies `test.csv` and `validation.csv`. Save them as `$d/pira-test.csv`
  and `$d/pira-validation.csv`. [SciFact manifest](scifact-files.json)
  identifies the exact archive for `$SCIFACT`.
  [InferBR](https://huggingface.co/datasets/hapaxlegomenon/InferBR/tree/304b2ca358c4f315a908b69d3d0c607ee101176d)
  supplies the test CSV for `$INFERBR`. Hashes are enforced by the clients.
* `$PDFS` holds `paperless-table.pdf`, `complex-table.pdf` and `echr-pt.pdf`
  from [the public PDF manifest](public_pdf_qualification.py).
  `$ASSETS` holds `independent-mm` and `qualification-pt-en` with the
  [previous media](independent_multimodal.py) and [video set](video_qualification.py).
  `$ASSET_REPO` is the checkout containing the AMI and FalaR recordings
  expected by [the speech control](speech_terms.py).
* `$COCO` holds the original [COCO 2017](https://cocodataset.org/#download)
  `annotations_trainval2017.zip` and `val2017.zip`. The image test uses
  license ID 4 and records media attribution with the local projection.
  `$SIGLIP` is a separate, optional directory with exactly the six required
  [challenger inputs and digests](visual_challenger.py) from the
  [pinned ONNX export](https://huggingface.co/onnx-community/siglip2-base-patch16-224-ONNX/tree/dedd1e35000301332db9d8d769b3c0f9d5af72ad).
  Its presence is only required for the challenger and combined report.
* Use the [ESC-10 subset](https://github.com/karolpiczak/ESC-50/tree/33c8ce9eb2cf0b1c2f8bcf322eb349b6be34dbb6)
  and upstream credits. `$ESC_BASE` holds the [first files](esc10-acoustic-files.json),
  `$ESC_EXTRA` the [additional files](esc10-window-files.json) and
  `$ESC_NEW` the [independent recordings](esc10-independent-files.json).
  Keep filenames under each root exactly as listed.
* `$HOTPOT` is the [distractor validation parquet](https://huggingface.co/datasets/hotpotqa/hotpot_qa/tree/1908d6afbbead072334abe2965f91bd2709910ab/distractor).
  `$TAT_DEV` and `$TAT_TRAIN` are `dataset_raw/tatqa_dataset_dev.json`
  and `dataset_tagop/tatqa_dataset_train.json` from
  [TAT-QA](https://github.com/NExTplusplus/TAT-QA/tree/870accc41953dcde885aabeb963d94aabdc0fbc3).
  Use the mapped training file for both mapped and holdout trials.
* `$u` holds the [Portuguese PUD](https://github.com/UniversalNER/UNER_Portuguese-PUD/tree/cda2cf86b68d45e896aab97ceca5e91d43a86db7)
  and [English PUD](https://github.com/UniversalNER/UNER_English-PUD/tree/07ea0553144e3fcf3d6633efe2a075b725a0d262)
  test files `pt_pud-ud-test.iob2` and `en_pud-ud-test.iob2`, CC BY-SA 3.0.
  Credit [UniversalNER, Mayhew et al.](https://aclanthology.org/2024.naacl-long.243/).
  `$MINILM_STORE` holds the already provisioned research snapshot
  under `models/paraphrase-minilm`. The symmetric test uses a temporary
  model root, verifies the revision and leaves the normal store alone.
* `$a` holds `dev-v2.0.json` from [SQuAD 2.0](https://rajpurkar.github.io/SQuAD-explorer/)
  and `dev-pt.json`, the file named `dev-v2.0.json` in the
  [Portuguese translation](https://github.com/cjaniake/squad_v2.0_pt/tree/14c1f2107cf5d81af607f1207a5c45d21da4ecdd).
  The checksums and sources are in [answerability.py](answerability.py).
  Do not run any dataset scripts. Only the JSON inputs are needed.
* `$FAQUAD` points to [data/dev.json from FaQuAD](https://github.com/liafacom/faquad/blob/6ad978f20672bb41625b3b71fbe4a88b893d0a86/data/dev.json).
  The external quote trial checks the release already used in the
  [paragraph study](faquad-plan.json). Its only challenger uses the
  [quantized ONNX conversion](https://huggingface.co/onnx-community/xlm-roberta-base-squad2-distilled-ONNX/tree/484112fae76dde6ad01b640192d559cbc2d488e1)
  of [deepset's extractive QA model](https://huggingface.co/deepset/xlm-roberta-base-squad2-distilled).
  `$READER` is a private research directory containing `config.json`,
  `tokenizer.json` and `onnx/model_int8.onnx`, with SHA-256 values pinned
  in [quote_reader.py](quote_reader.py). This study imports no remote
  Python code. Do not copy the files into the service model store.

## Local preparation

```bash
python -m benchmarks.native_table_grid --folder "$PDFS" --output "$d/grid.json"
python -m benchmarks.parallel_qa --folder "$d" --bundle "$d/pira-stdio.json" --measure-device
python -m benchmarks.citation_retrieval --archive "$SCIFACT" --bundle "$d/scifact.json" --measure-device
python -m benchmarks.portuguese_claims --csv "$INFERBR" --output "$d/inferbr.json" --measure-device
python -m benchmarks.concurrent_evidence --pira "$d/pira-stdio.json" --output "$d/concurrent.json" --measure-device
python -m benchmarks.semantic_segmentation --folder "$d" --index "$d/semantic-index.json" --prepare --measure-device

python -m benchmarks.crossmodal_images --folder "$COCO" --bundle "$d/visual-inputs.json" --report "$d/visual-results.json" --measure-device
python -m benchmarks.crossmodal_images --folder "$COCO" --bundle "$d/held-inputs.json" --report "$d/held-report.json" --held-out --measure-device
for group in visual held
do
  python -m benchmarks.image_copies --folder "$COCO" --bundle "$d/$group-inputs.json" --output "$d/$group-copies.json" --measure-device
  python -m benchmarks.visual_challenger --folder "$COCO" --model "$SIGLIP" --bundle "$d/$group-inputs.json" --output "$d/$group-siglip2.json" --measure-device
done
python -m benchmarks.timeline_qualification --folder "$ASSETS" --output "$d/timeline.json" --measure-device

python -m benchmarks.acoustic_windows --base "$ESC_BASE" --extra "$ESC_EXTRA" --bundle "$d/esc-full.json" --output "$d/esc-summary.json" --measure-device
python -m benchmarks.acoustic_windows --base "$ESC_BASE" --extra "$ESC_EXTRA" --bundle "$d/esc-batched.json" --output "$d/esc-batch-summary.json" --batched --measure-device
python -m benchmarks.acoustic_encoder --base "$ESC_BASE" --extra "$ESC_EXTRA" --texture-bundle "$d/esc-batched.json" --output "$d/acoustic-encoder.json" --measure-device
python -m benchmarks.acoustic_holdout --folder "$ESC_NEW" --output "$d/acoustic-holdout.json" --measure-device
python -m benchmarks.acoustic_service --folder "$ESC_NEW" --output "$d/acoustic-service-bundle.json" --measure-device
```

The operator may separately supply a ZIP and a protected JSON mapping
exact SHA-256 digests of originals to existing reference text. The paired
client reads these arguments locally. Its results are private and do not
enter the public reports.

```bash
python -m benchmarks.paired_documents --archive "$LOCAL_ARCHIVE" --baseline-json "$LOCAL_REFERENCE" --workspace "$PRIVATE_WORKSPACE" --language pt
```

## Complex questions and parallel text

```bash
python -m benchmarks.multihop --folder "$c" --source "$HOTPOT" --prepare --measure-device
python -m benchmarks.reference_following --folder "$c/holdout" --source "$HOTPOT" --prepare --project-links --measure-device

python -m benchmarks.complex_sources --new-folder "$c/transfer"
python -m benchmarks.complex_inputs --folder "$c/transfer" --output "$c/transfer-index.json" --measure-device
python -m benchmarks.source_questions --folder "$c/transfer" --assets "$ASSETS" --output "$c/direct.json" --measure-device
python -m benchmarks.stratified_sources --folder "$c/transfer" --output "$c/selection.json" --measure-device
python -m benchmarks.source_requirements --folder "$c/transfer" --output "$c/requirements.json" --measure-device
python -m benchmarks.speech_terms --folder "$c/speech" --asset-repo "$ASSET_REPO" --output "$c/speech.json" --measure-device
python -m benchmarks.quantity_evidence --folder "$c/amounts" --generate --output "$c/quantities.json" --measure-device

python -m benchmarks.report_contexts --folder "$c" --partition dev --source "$TAT_DEV" --measure-device
python -m benchmarks.report_contexts --folder "$c" --partition mapped --source "$TAT_TRAIN" --measure-device
python -m benchmarks.report_contexts --folder "$c" --partition holdout --source "$TAT_TRAIN" --exclude-dev "$TAT_DEV" --measure-device

python -m benchmarks.parallel_entities --folder "$u" --cache "$u/mentions.json" --output "$u/entities.json" --measure-device
python -m benchmarks.answerability --folder "$a" --output "$a/questions.json" --measure-device
python -m benchmarks.quote_trial --folder "$a" --model "$READER" --output "$a/quotes.json" --measure-device
python -m benchmarks.quote_trial --folder "$a" --model "$READER" --transfer "$a/quotes.json" --pira "$d" --faquad "$FAQUAD" --output "$a/transfer.json" --measure-device
python -m benchmarks.parallel_routes --folder "$u" --output "$u/prefix.json" --measure-device
python -m benchmarks.parallel_routes --folder "$u" --symmetric-store "$MINILM_STORE" --output "$u/symmetric.json" --measure-device
```

## Disposable PostgreSQL and pgvector reference

Start the [loopback test fixture](../docs/knowledge.md#reproduce-the-pilot)
and load `tests/fixtures/knowledge/postgres.sql`. Keep it running until the
last read. Export the two disposable DSNs as `MODEL_POOL_TEST_PG_DSN` and
`MODEL_POOL_TEST_PG_ADMIN_DSN` with the fixture names, local address and
port. Only the external preparation client uses the administration DSN.
The stdio process receives a temporary read-only registration. All
`--create-new-*` flags below are for first use on the disposable cluster.
For a replay, skip database creation and omit the creation flags. The
readers check the projections. A change of contents requires a fresh
fixture or a separately versioned projection.

```bash
python -m benchmarks.public_retrieval_campaign --fixture --folder "$d" --output "$d/full-fixture.json" --create-new-fixture-tables --measure-device
python -m benchmarks.semantic_segmentation --folder "$d" --index "$d/semantic-index.json" --create-new-fixture-table --output "$d/semantic.json" --measure-device
python -m benchmarks.evidence_scope --bundle "$d/scifact.json" --output "$d/scope.json" --measure-device

python -m benchmarks.complex_databases --create-new-fixture-databases
python -m benchmarks.multihop --folder "$c" --output "$c/pilot.json" --create-new-fixture-table --measure-device
python -m benchmarks.reference_following --folder "$c/holdout" --output "$c/links.json" --create-new-fixture-table --measure-device
python -m benchmarks.cross_source --folder "$c" --output "$c/cross-source.json" --create-new-fixture-tables --measure-device
for part in dev mapped holdout
do
  python -m benchmarks.table_retrieval --folder "$c" --partition "$part" --output "$c/$part.json" --create-new-fixture-table --measure-device
done
python -m benchmarks.acoustic_service --bundle "$d/acoustic-service-bundle.json" --output "$d/acoustic-service.json" --create-new-fixture-tables --measure-device
python -m benchmarks.parallel_search --folder "$u" --output "$u/parallel.json" --create-new-fixture-tables --measure-device
python -m benchmarks.read_again --folder "$c/transfer" --assets "$ASSETS" --cache "$d/read-again" --create-new-fixture-tables --measure-device
for kind in csv video
do
  python -m benchmarks.read_again_search --folder "$c/transfer" --assets "$ASSETS" --cache "$d/read-again" --kind "$kind" --measure-device --output "$d/read-again/$kind-report.json"
done
python -m benchmarks.compound_terms --cache "$d/read-again" --measure-device --output "$d/read-again/codes.json"
```

Omit the creation flags when verifying previously created fixtures.
Time to create the full index is only known on first insertion. The
read-again comparison omits break-even if preparation reused a table.

For the optional second environment, an authorized operator supplies
`--expected-database` and a protected `--reader-dsn-file` in place of
`--fixture` on `public_retrieval_campaign`. The operator must explicitly
opt into initial table creation with `--create-new-with-admin-file` in a
previously marked evaluation schema. This path refuses existing targets.
Omit all writer flags to perform a read-only replay. Do not substitute
one run for another when checking agreement. The two-run report requires
independent full inputs named `full-fixture.json` and `live-campaign.json`.

```bash
python -m benchmarks.campaign_report --folder "$d" --output "$d/public-comparison.json"
```

## Embedding candidates on GNOME Help

The [GNOME Help comparison](results/embedding-candidates-gnome-help-v1.json)
uses the local `gnome-user-docs 50.7-1.fc44` Mallard pages in `pt` and `C`.
The fixed selection has 32 title-to-excerpt queries per language and 24
additional paired topics. Excerpts omit the title markup. Query targets
also exclude titles present verbatim in either excerpt. Targets are source
IDs. This closed task does not label all relevant excerpts or test long
input, cross-language search or question answering.

Use the disposable fixture above, including the `complex_databases` setup.
Point the three model variables to the local, pinned snapshots used by the
[Pirá comparison](results/embedding-candidates-pira-v1.json). For E5 and
MiniLM use the model directory containing `manifest.json` and `snapshot`.
For Qwen3 use the checkpoint directory containing the safetensors and
tokenizer files. Run the arms sequentially.

```bash
export OPENBLAS_NUM_THREADS=1
python -m benchmarks.embedding_candidates --gnome-help --postgres --arm e5-small --model "$E5_MODEL" --output "$d/help-e5.json"
python -m benchmarks.embedding_candidates --gnome-help --postgres --arm paraphrase-minilm --model "$MINILM_MODEL" --output "$d/help-minilm.json"
python -m benchmarks.embedding_candidates --gnome-help --postgres --arm qwen3 --model "$QWEN3_EMBEDDING" --output "$d/help-qwen3.json"
```

The client provisions a separate pgvector relation per encoding space and
checks the stored candidate fields and float32 values before starting MCP
with the read-only role. The registry bindings include the query and passage
processing identities. Retrieval preserves language, source revision,
excerpt text and offsets. Dense ranking is exact. Reported relation sizes
include table data, TOAST and the fixture indexes. MCP latency includes
transport and database lookup for precomputed query vectors.

Qwen3 retrieved 62 of 64 source IDs in the top four at both widths. The
384d relation used 848 KiB versus 1,656 KiB at 1024d. Both widths come from
the same CPU inference. Qwen3 encoded 2.35 excerpts/s and peaked at 3.80 GiB
RSS. E5 and MiniLM encoded about 80 excerpts/s and peaked at 1.15 GiB.
Dense retrieval beat hybrid on the paired task for each arm. These
results keep the current routing choices and the Qwen3 experiment separate.

The standalone JSON results can be inspected without access to a second
environment. After the disposable trials, stop the test container. Never
use fixture credentials or test setup commands against an existing service.
