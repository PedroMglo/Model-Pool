# One reference hop and cited scalar comparisons

Experimental additions to [evidence validation](0004-evidence-boundaries.md).

## Motivation

Many bridge questions require a second source that is named only in the
first retrieved passage. A caller-side test on 200 pooled HotpotQA queries
covered all annotated sentences in 170 cases, compared with 152 using
dense retrieval. The separate evidence study also found that a confident
NLI contradiction is often about the wrong premise. A caller can frequently
identify comparable quantitative fields more precisely than a text model.

## Decision

A consumer or the operator can annotate an excerpt with versioned target
identifiers and exact mentions in that excerpt. A link is data. It grants no
permission to open anything. Literal checking prevents stale offsets and
edited mentions. It cannot prove the identity of the named subject.

An explicit `follow_references` request reserves part of one dense candidate
budget. Search the top seeds once, using at most four additional filtered
lookups. The provider, filter restrictions, encoding route, query, deadline
and authorization scope remain in force. A caller-supplied collection can
exercise the same operation in memory. Do not follow links recursively.
Track which excerpt led to each secondary result and distinguish an empty
lookup from an unavailable lookup. Interleave the local source ranks and
use reciprocal rank fusion with the primary list. Original dense scores
are retained for inspection. This procedure remains opt-in because it also
displaces useful candidates, especially in comparison questions.

An explicit `quantities` request groups citations to the same caller-defined
field, period and unit. Require an exact quote at its specified offset and
a source revision. Accept whole delimited decimal fields only. Apply
base-ten equality using the declared separator and unit. Two distinct
source identifiers are necessary. Missing or inadmissible observations make
the entire comparison unresolved. A difference or unresolved comparison
requires abstention. The caller must handle subject identity, units,
effective dates, conversions and arithmetic rules. A shared origin can
still exist behind two different identifiers.

## Boundaries and verification

* No schema discovery, SQL from callers, external dereferencing, persistent
  graph or generated answer. The optional adapter receives ordinary bounded
  filters. External clients own link extraction and storage.
* An observation derived from raw vision, translation, model inference or
  truncated text cannot support a direct claim or quantity check. The
  service checks only eligible source text and explicitly attributed OCR,
  structured records or transcripts.
* Verify reference expansion on title-disjoint data, score exact span unions
  and report wins and losses by question type. Verify quantities against
  separately generated labels and a scoped NLI control. Include stale
  revisions, incomplete numbers, incompatible units, missing evidence,
  provider failure, cancellation and scoped collections in regression tests.
* The [evaluation protocol](../../benchmarks/complex-plan.md) and
  [measured results](../../benchmarks/complex-report.md) define the current
  evidence. Successful structured checks do not qualify general contradiction
  detection, numerical reasoning or factual truth.
