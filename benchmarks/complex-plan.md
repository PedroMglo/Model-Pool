# Complex cross-source qualification protocol

Freeze the evaluation before obtaining rankings. Measure the installed models
and an explicitly configured read-only adapter. Keep the sources, computed
vectors, predictions, grants and connection information outside Git.

## Public multi-hop retrieval

Use the [HotpotQA distractor validation partition](https://huggingface.co/datasets/hotpotqa/hotpot_qa/tree/1908d6afbbead072334abe2965f91bd2709910ab/distractor)
from [Yang et al.](https://hotpotqa.github.io/) under
[CC BY-SA 4.0](https://github.com/hotpotqa/hotpot). Select 100 bridge and
100 comparison cases by ascending SHA-256 of their public IDs in each group.
Pool all paragraphs across questions. The selected 200 hard questions have
1,975 distinct titles and 475 annotated sentence references. No question gets
a list of its own ten paragraphs at inference.

* Flatten title and body with a single newline. Preserve all original
  sentence strings and retain their exact half-open offsets for evaluation.
  Keep answer fields, labels, supporting sentences and question-to-source
  membership out of search and inference. Ask MCP to read the flat CSV
  projections using grants and explicit continuation. Verify the projection.
* Use recursive slices up to 900 characters, overlap 120, one pinned E5
  space and an authorized pgvector index. All queries see the full index.
  Use the same top-four delivery budget. No manual query rewrites.
* Compare FTS (any terms), dense, hybrid and hybrid with reranking, each
  with a pool of 16. Compare an additional caller-side iterative control
  over the same dense retrieval pool. Reserve eight positions for round one
  and at most eight for related titles found by literal mentions in the
  highest-ranked passages. Use exact source filters to fetch related text.
  Record additional lookups, cost and losses. No external graph or web calls.
* Score distinct gold document recall separately from exact sentence
  coverage. Require all annotated sentence spans to be present in the
  returned evidence for a complete success. Credit adjacent slices only if
  the union actually covers the entire sentence. Keep per-type, per-arm
  successes, MRR, precision, nDCG, median and nearest-rank p95. Report
  paired gains and losses. Public evidence labels can be incomplete.
  The two question groups are balanced by design.

### Independent document set

The first trial showed 170 complete cases for title expansion against
152 for dense retrieval. Freeze a second trial before generating rankings.
Remove every question from the pilot, repeated question text and every
context that shares any title with the pilot. Take the next 200 questions
of each type by the same SHA ordering (3,914 titles, 957 references).
At projection time annotate at most five exact title mentions per excerpt.
Ignore short, numeric, self and ambiguous titles. Record the original quote,
offset and target source, document and revision. Treat matches as candidate
references, never as validation of a claim.

Use dense top four, dense with parent diversity, and explicit one-hop
reference expansion with and without diversity. All arms have a maximum of
16 fetched candidates, all use the same pinned space. Start expansion from
the first two of eight candidates. Read two passages per linked source, up to
four sources. Retain the query and all filters. A link cannot introduce a
new provider. No answers, bridge/comparison labels or gold evidence in the
request. Measure paired wins and losses and report any regression separately.
Require positive net complete coverage with no scope violations for continued
experimentation. Further languages and unrelated corpora are required for
promotion.

## Constructed multi-source tests

Use source formats that require real extraction. Include separate languages,
versions, similar identifiers, overlapping time windows, numeric values and
exceptions. Evaluate scopes with all evidence present, with removals and with
conflicting revisions or claims. Predeclare required references independently
of model predictions. Keep expected conclusions outside the inference input.
Test that a high-similarity distractor cannot satisfy a missing reference.
A correct reference alone cannot establish that a conclusion is correct.

The operator owns all table creation. Use disposable databases for additional
fixtures. Service requests carry provider IDs, capabilities and typed search
values. Reject a query with an unexpected representation. Reproduce the same
source identifiers in the consumer-provided mode. Require zero unauthorized
writes, fabricated vectors and references outside the available sources.
Label every measured gap. These experiments do not authorize a default change.

### Transfer fixture v1

The [source generator](complex_sources.py) produces eleven inputs. There
are 133 CSV records (114 near-collisions), three monthly XLSX sheets, a
three-page selectable handbook, one raster PDF, a PNG notice, a silent
24-second board with six cuts including the initial display and five WAV
announcements. The prices and routes are fictitious. Neither the file names
of the recordings nor their metadata contain the expected city or gate.

Freeze [twenty ticket labels](../tests/fixtures/knowledge/transfers.csv)
and [six manual comparisons](transfer_rules.py) independently of extraction.
Test each question in PT and EN. Nine single tickets and three comparisons
per language allow release. The other cases require a conflict or an
abstention. Apply one rate per piece and one handling charge, one zone
surcharge and one credit per transfer. Require agreement of the two gate
observations. Any conflict vetoes a comparison, followed by any missing
field. Preserve price and gate availability separately for diagnosis.

Use the first 16 distinct chunks as the delivery budget. Compare global
lexical, dense, hybrid, hybrid plus cross-encoder, and hybrid plus independent
CLIP rankings. Feed the original full question to textual search. The
explicit visual subquery requests an arrivals board using the booking IDs
alone. Raw visual vectors contribute locators only. Test a second approach
which looks up each ticket, then follows metadata from that exact row.
Validate the returned set through the consumer-provided interface, including
seven source requirements per ticket, with a second arm for scoped textual
NLI. Evaluate NLI separately from arithmetic and deterministic conflict
checks. Include negative controls for missing evidence, incompatible routes
and stale revisions. Exclude the two entirely absent booking questions from
rank metrics only. Count all 52 questions for release/abstention decisions.

### Audio follow-up

The original five announcements exposed two city substitutions. Keep this
pilot separate from the next test. Synthesize twelve journeys each with
four English and two Portuguese voices. Include eight vocabulary names and
four out-of-list cities per voice. Compare adaptive and fixed decoding via
MCP with fixed decoding and a static eight-name hint in a local diagnostic
worker. The hint is identical for every utterance of each language. Never
include a gate, target selection or expected sentence in that hint. Verify
the diagnostic unhinted baseline against the MCP fixed output. Include four
unrelated real speech excerpts from AMI and FalAR. Report WER, exact names,
gate words, unsupported in-list substitutions and resource costs. Withhold
an API addition on regressions or newly invented in-list names. An audio
hint cannot serve as corroboration of its own content.

### Cited quantities

Test a controlled cross-modal conflict task after the naturalistic NLI
pilot. Use 64 mass records in a CSV and 16 original image labels in PT/EN.
In each language generate eight groups of four items. Each group contains
an exact match, an equivalent decimal with another scale, a changed amount
in the same unit, and either an omitted item or a different unit. Keep
the list of expected relations out of inference. Read both sources through
MCP grants. Match only a unique product identifier and a literal full field.
Use scoped NLI on recognized text as the baseline. Compare it to explicit
unit and decimal checks on the two cited fields. No inference from raw
pixels, unit conversion or completion of missing digits. Charge OCR failures
to the whole experiment. Count missing values and unlike units as unresolved.
Report field and question coverage, false confirmations, contradictions,
abstentions, and per-batch cost. A text match does not establish a fact.

## Tables and narrative in real reports

Use the [TAT-QA release](https://github.com/NExTplusplus/TAT-QA/tree/870accc41953dcde885aabeb963d94aabdc0fbc3)
from [Zhu et al.](https://aclanthology.org/2021.acl-long.254/).
Keep two protocols separate. The 278 development contexts (1,668 questions)
have paragraph dependencies but no cell mappings. Measure only whether
all named paragraphs are touched and at least one table row is touched when
required. This is a coarse routing diagnostic. Separately take the first
278 training contexts by SHA-256 of table ID (1,669 questions) with explicit
cell and text mappings. No fitting. Require full coverage of every mapped
nonempty cell and paragraph span, plus contact with every other required
paragraph. Do not equate retrieval with arithmetic or correct answers.

Supply MCP with two CSV projections containing only records and questions.
Preserve table rows, column order, blanks and paragraph offsets in a
canonical text view (tab between cells and newline between records). Retain
empty rows in the address space. Compare recursive slices of the whole
view with row and paragraph bounded recursive slices. Keep size 520 and
overlap 64 in both. Use an explicit document filter matching the published
context, with one authorized projection per partition. No answer type,
table requirements, target positions, calculation or answer in the query.

Compare dense, any-term FTS and hybrid with the installed E5 model,
pool 16, top four. Rotate execution order. Count exact successes and
losses vs flat dense, and also score the prefix fitting a 900-character
delivery budget. Charge repeated characters and never cut a candidate
to fit. Report by evidence type. A hit touching an annotated cell does
not earn full credit for a partial value. Keep coarse and exact scores
separate. Require higher complete coverage at equal character budget
and no revision or scope errors before considering wider experiments.

### Independent context trial

The 520-character excerpts did better than isolated records. At the
900-character delivery budget many queries fit only one long excerpt.
Test a different set of 278 contexts with explicit span mappings. Use
the same training file and ID ordering. Skip every previously seen table,
question or long paragraph (at least 80 original characters) across the
first two partitions and within this new group. Compare exact equality
after case folding and whitespace normalization. Use all 1,669 questions
over the selected contexts. Do not select on labels, results or task type.

Keep dense flat 520 as the baseline. Add flat 440, separate the table
from the narrative with 440-character recursive windows, then use the same
separated windows with distinct parent priority. The shorter width permits
two excerpts even in the worst case. Every span is still evaluated against
the same canonical row/column and paragraph positions. Assess costs and
regressions for each step. The overall 900-character complete count and
the table-text count must improve against the matched flat control before
recommending parent selection for this scope.

## One-question interface

Test a fresh grant set and one stdio call per question with no path, expected
answer, retrieval results or labels in the request. Reuse the transfer
fixtures. Ask for the manifest, rate, handbook rule and zone notice together
for one booking in each month in PT and EN. Use six further requests for
five announcements and an absent city, each paired with the whole video.
Include a missing identifier in each language. Select one cue per public
video and use both PT and EN questions. Set the grounded cue interval
before looking at results. Keep the file order and all candidates the same
for lexical and hybrid text retrieval. Allow the hybrid arm a separate
visual shortlist. Measure the first five textual hits and charge all
extraction failures. A coincident utterance cannot replace a required OCR
observation. Check the source revision, page, record, worksheet row,
text and timestamp. Count unseen queries and empty or incomplete responses.
Do not treat term overlap as validation of a comparison or an answer.

The pilot missed every monthly price line. Within the one-question
experiment compare an explicit per-source selection. Reserve up to 16
lexical and dense slots per source before rank fusion. Use the actual
worksheet title as lexical context and keep compound keys intact. No
rewriting of source text. Repeat the pilot as a diagnostic only. Test
six unseen positive ticket questions with distinct IDs, two excluded
tickets and two distractions with the right month and the wrong product.
Keep negative decisions and the evidence retrieval metric separate.

## Acoustic alternatives

The original spectral descriptor retrieves the correct first ESC-10
class in 22/40 aligned and 17/40 shifted five-second windows. Test a new
external representation using only the installed multilingual Whisper
Base encoder. Keep the 60 exemplars and 80 probes with their original
identities and source times. Decode the same montages at 16 kHz. Pool
the mean or standard deviation across 250 encoder frames without padding,
normalize and declare distinct representations with explicit processing
and revision. No ASR generation, vocabulary, fine-tuning or labels during
encoding. Compare the two projections to texture and each one's late
rank fusion with texture via the consumer-supplied MCP interface.
Evaluate top-one class hits, Recall@3, Precision@3, MRR and nDCG separately
for aligned and shifted windows. Require independent replication of gains
before adding a service operation. A nearest example cannot validate a
sound event, a speaker identity or the absence of speech.

The mean encoder improved top-one retrieval from 22 to 31 and from 17
to 26 on the initial 40 probes. For replication remove **all original
recording IDs** from the first study, including alternative takes. The
smallest class has five eligible originals left. Take the five smallest
SHA-256 hashes of distinct original IDs per class and the lexicographically
first take per recording. Assign one recording per class to each of five
new balanced groups in that order. These are source-disjoint groups, not
the upstream folds. Each of the 50 recordings is a query once against
the 40 from the other groups. Compare top-one, MRR and nDCG at three.

For the timing perturbation, remove the first second and append silence.
No material from another group enters a probe. Use source text or labels
only for evaluation. Compare texture, Whisper mean and their RRF. Keep the
other projections out of the decision. Require higher first-hit accuracy
both aligned and shifted, with no silent or invalid input converted to a
vector, for an opt-in experimental service route. Retain the existing
acoustic default even if the gate passes.

The independent mean projection improved first hits from 30 to 37 and
29 to 34. Repeat with the public service. Compare all 200 vectors to
the independent client point by point, then project just the original
100 vectors into two isolated reference tables. Run the same 300 queries
through pgvector. Exclude the query's whole group with metadata before
ranking. Keep the 40-item pool for RRF and trace both representations.
Count order changes relative to the ephemeral collection under the same
source IDs, including ties. Reject wrong revisions, processors, modalities,
equal-dimensional spaces and implicit cross-space fusion. No device,
quality or label promotion follows from agreement between deployments.

## Required text in a named source

The per-source pilot still selected unrelated prices for a missing
product and a wrong product/month pair. Reuse those two as regressions.
Compare unqualified per-source retrieval and the same call with explicit
literal requirements, with identical question and file order. Split six
further positive scopes (6104, 6108, 6110, 6111, 6112, 6118) into two
language variants each. Require an exact ticket in the manifest, a
product and month together in the tariff sheet, the month on the manual
page and the zone on the notice. Terms come from the question. No
prices, row numbers, page numbers or answer annotations enter the
request. Measure retrieval of all four references and abstention on
the two regressions plus duplicate rate, missing month, missing zone
and missing ticket. Count ambiguity before ranking. Compare lexical
and hybrid. This is a more informative request with caller-supplied
constraints, not a claim that arbitrary questions infer their own schema.

## Independent multilingual entity evidence

Use the entire parallel test files of [UNER Portuguese PUD](https://github.com/UniversalNER/UNER_Portuguese-PUD/tree/cda2cf86b68d45e896aab97ceca5e91d43a86db7)
and [UNER English PUD](https://github.com/UniversalNER/UNER_English-PUD/tree/07ea0553144e3fcf3d6633efe2a075b725a0d262).
Retain original sentence strings, punctuation, and Unicode offsets from
the release. Require exact token alignment before comparing mentions.
Use all 1,000 sentence pairs, including negatives. Do not copy the files,
identifiers, utterances or predictions into the report. Record strict
span and label precision, recall and F1, boundary-only agreement,
empty sentence behavior, per-category counts, timings, loads and memory.
Pass the same three labels in English in both languages on the installed
GLiNER. Separately test translated labels for Portuguese. Fix plans before
inference. Group up to eight 16-input batches. Repeat 32 sentences in
each language through knowledge_v1 with nonzero offsets, checking source
and exact projected ranges. No promotional decision on this test set.

Use the shared sentence IDs strictly as evaluation keys for a second
cross-language search. Search all 1,000 opposite-language passages in each
direction with dense E5 and a distinct lexical baseline. Test source
language metadata filters and vector identity. Freeze a simple optional
entity vote from exact normalized mention strings of the same type.
Compare candidate gains and regressions at K=1 and K=4. An entity match
must never turn a retrieval score into a claim verification. No labels,
entity IDs, paired positions or answer annotations may be used for ranking.

Preflight found 1,000 distinct strings in each language and complete
alignment. The operator's existing isolated multilingual MiniLM research
store passed the pinned artifact check with a maximum of 81 tokens in
the release. Include this symmetric route next to E5, with a different
table and exact identity despite both having 384 dimensions. Check
provider RRF against the two separately returned top-16 rankings.
Form a separate client-side arm by voting on the E5 top 16 only. Rank
positive typed mention overlaps by decreasing set intersection size,
breaking ties by E5 order. Use the existing RRF implementation. Retain
E5 when there is no positive overlap. Do not query or store annotations.
Index IDs are hashes of language and text and have no cross-language key.
Report name overlap as an ablation including its additional GLiNER cost.

## Can a relevant paragraph support an answer?

Pair an answerable and a deliberately unanswerable question about the
**same** paragraph of SQuAD 2.0 development. Match the English and
Portuguese files by question ID and require the answer offset to select
exact, nonblank text in each language. Select one question of each type
per eligible paragraph by lowest SHA-256 of the ID. Keep translations of
an article together. In order of SHA-256 of the English title, reserve
the first seven articles for calibration and the remaining 28 for testing.
The Portuguese translation carries over English judgements. Count exclusions
and report it as a transfer check, without assuming independent annotation.

Read each paragraph through a short-lived text grant and call
`ask_sources_v1` in lexical mode, five slots. No hints, answer strings,
plausible spans, judgement or pair metadata in the request. Report direct
lexical acceptance, strict 50%, 75% and 100% term coverage, then a separate
cross-encoder diagnostic. Use the best local mMARCO logit across the
returned hits. Fit just one threshold, shared across languages, to keep
at most 2% of the impossible questions on **each** calibration language.
Check the resident offline scorer against the MCP on a fixed sample.
Report scoring cost separately. Never interpret a score as confidence.

An accepted positive only counts when some returned excerpt contains a
complete answer at its annotated position. Report false acceptance on
negatives even though the service only returns evidence. A review gate
would need at most 5% false acceptance and at least 25% of the answerable
questions cited correctly in **both** test languages. Do not change
defaults on this experiment. Keep extractive challengers separate.

If these methods miss that gate, compare **one** multilingual extractive
reader outside the service. Limit the evaluation to the quantized CPU
export of XLM-RoBERTa base SQuAD2 distilled, its tokenizer and metadata.
Use only fixed revisions and local inference. SQuAD 2.0 appears in that
model's own evaluation. Require a separate transfer experiment before
considering any service addition. No automatic installation or model swap.

For the challenger, use the same pairs and the same top five lexical hits
from stdio with the same contact requirement. Score each question/hit
pair separately. Consider ordered spans up to 30 context tokens. Exclude
special tokens and all question tokens. Subtract the score at the initial
classification token for a null span from the best start plus end score.
Keep the largest margin across the returned hits. Compare a positive
margin with the same conservative threshold fitted on the seven calibration
articles. Score exact original character coordinates after trimming only
outer whitespace. Count wrong and absent spans separately. Keep the 5%
false acceptance and 25% exact positive requirements on both languages.
For independent transfer test the pinned FaQuAD dev paragraphs and human
questions in Portuguese, and the labelled Pirá test and validation rows
in both languages. Freeze the threshold before any transfer. Report sample
sizes. Pirá is an answerability check without exact gold quote offsets.

## Reading the sources again or keeping a caller-owned index

Measure the incremental cost of repeating an evidence request through
stdio. Compare a multiline CSV with 133 records and a separate search
over three public videos. Use seconds 0–12 of the campaign, 0–6 of the
news and 9–21 of the award video. These windows total 30 seconds. Preserve
the source clock, full-file revisions, uniform sampling, two CPU threads
and multilingual OCR. Exclude speech and object detection in all video
arms to isolate captions and frame retrieval.

Use the same file set for every question, without identifying which video
has the relevant observation. Use the first three campaign reference
intervals, the opening news cue and the first three award intervals,
paired PT/EN prompts, and two negative questions with a missing identifier.
For the CSV use eight ticket queries in each language, including one
nonexistent ticket. Report the exact ticket location or text and source
time, lexical contact and visual time separately. An aligned frame is not
proof that a caption was legible.

Prepare immutable index rows using existing stdio tools outside the MCP.
Check every vector, source revision and location on readback. Only the
test fixture client can provision new tables. Compare repeated direct
lexical and hybrid searches with indexed PostgreSQL lexical and hybrid
searches in rotating order. Charge the indexed hybrid path for question
embeddings at every query. No batch of known questions and no cached
answers. Report the one-off cost of the same complete index separately
including the test client's verification. Estimate break-even from the
ceiling of preparation divided by paired median per-query time saved
when positive. These figures assume unchanged inputs and a running server.
Keep differences in evidence visible, including the different lexical
engines, ties and any loss of recall.

### PostgreSQL identifier follow-up

The initial index used `any_terms`. For EX-6105 the simple dictionary
stores a signed number. Splitting the query before PostgreSQL turned
the second component into an unsigned number and the first component
matched every ticket. Compare a separate opt-in mode preserving numeric
compounds as quoted terms. Keep both existing modes unchanged.

Repeat the 16 original requests, including the cost of each fresh query
vector. For a held-out test exclude every ticket family in the pilot.
For each of 12 remaining families use the parent and all six tickets
sharing its prefix. Also query a missing suffix. Ask in PT and EN,
including common column names in the English questions. These are new
query families within the same CSV. Use identical prior query embeddings
in both provider arms on this follow-up. Count first hits, top-five
hits and missing-identifier abstention separately. Keep the optional
setting only if the held-out lexical top-five improves without extra
false contacts. Verify delimiters and dates on a separate fixture.

## Can users search recordings by subject in either language?

Reuse the pinned MInDS-14 train files, 14 service intents in pt-PT and
en-US. The recordings were elicited for a study. The published transcript
is a Google ASR hypothesis. Word and character edits measure disagreement,
not accuracy against human transcription. Evaluate retrieval by the intent
labels instead. Exclude the earlier eight clips per class from the speech
recognition study and the first eight clips of each locale. Keep mono
recordings between 5 and 25 seconds with published text. Sort eligible
clips per locale and class by a new content digest order. Use seven as
candidates and three as questions. Require all 280 original byte hashes
to be different. Speaker disjointness is unknown.

Compare Whisper Base with a known locale and automatic language selection
on the full clip. Also project the first five seconds into the previously
evaluated acoustic encoder space. No padding and no new weights. Preserve
transcript segment boundaries, clock, detected language and revision. Treat
empty or unusable observations as lost coverage and keep the original
denominators. Record throughput, resource use and a per-call error count.

Compare four projections in a separate disposable database with read-only
MCP access. Use the published transcript as a text control, the two ASR
derivatives and the acoustic window. Keep source IDs independent of intent.
Rank the 98 candidate recordings in each target locale for 84 spoken
queries and 28 bilingual text prompts. Apply locale filtering before the
limit. Source-level recall, precision, reciprocal rank and nDCG use seven
relevant recordings and five slots. Contrast acoustic and transcript
search and evaluate late fusion on source IDs only. Use both same-language
and opposite-language retrieval. No direct comparison of acoustic and
text vectors. No answer generation, speaker inference or promotion.
