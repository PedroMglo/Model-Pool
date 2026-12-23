# ADR 0008 · Independent projections of short acoustic intervals

**Status** Experimental option. No default change. Tracks issues #16 and #21.

## Context

Nearest-example retrieval with the spectral descriptor was sensitive to
window boundaries and weak for some classes of sound. Reuse an installed
model only if independent recordings reproduce a gain in aligned and
perturbed queries. The [predeclared study](../../benchmarks/complex-plan.md#acoustic-alternatives)
used an external challenger before admitting a second route.

## Decision

* Keep `embed_acoustic` and `observe_media_v1`. The caller selects a
  processing method. The operator controls the catalog, model exclusions,
  resource ceilings and quality floor. Never retry a failed projection
  with a different one.
* Preserve `texture` for 47 ms to five seconds. `encoder_mean` requires
  exactly 80,000 finite mono samples at 16 kHz. Produce 80 log-mel
  channels by 500 frames without appending silence. Average the 250
  frames of the final 512-channel encoder state and L2-normalize it.
  Run the existing CPU int8 speech encoder once per window with a single
  model load per isolated worker. No speech decoder or generation.
* Require the model revision, CTranslate2 and faster-whisper versions,
  processor and method in the vector identity. A shared dimension with
  another model confers no compatibility. Preserve source, revision and
  interval identity across batch boundaries and processors. Late fusion
  is explicitly opt-in. Keep each contributing projection in the rank
  trace. Refuse an inconsistent vector, processor or model identity.
* Reject short decode, empty signal and malformed states. Only a
  completed, unusable interval can produce a named gap under the explicit
  reporting policy. A gap does not demonstrate silence or absence of
  speech. The projection itself is an observation. Neither a sound label
  nor a claim about a speaker follows directly from a similarity score.

## Acceptance and consequences

Require higher first-hit accuracy in both timing conditions on disjoint
original recordings. Compare single intervals to batches, exact vector
values to the independent implementation, then consumer collections to
read-only pgvector. Exercise policy exclusion, missing model, tight
memory, silent and incomplete material. Keep model-dependent latency,
memory, classification mistakes, ties and changes in order visible.
The reference tables are prepared by an external benchmark client.

The option imposes an estimated memory reservation and a stricter input
length than texture. It does not provide diarization, event segmentation
or text-to-sound search. Those would require separate evidence and
qualification. See the [public measurements](../../benchmarks/generic-multimodal-report.md).
