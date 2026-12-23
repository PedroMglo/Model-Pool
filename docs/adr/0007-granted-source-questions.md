# ADR 0007 · Ask one question across granted sources

**Decision** · Experimental, 23 December 2026. Tracked by #5, #7, #16 and #21.

A person can ask where a price is stated in a spreadsheet, how a recorded
announcement compares to a sign or which page mentions a reference. They
should be able to identify the inputs and ask that question in one request.
Existing applications can already ask for individual capabilities and supply
their own ranked material. Preserve both interfaces.

## Boundary

The local CLI accepts up to four selected files. It mints short-lived grants
and revokes its grants on success and failure. The versioned MCP tool takes
only grants. It exposes no path, URL, database, model, shell or user-defined
sequence of operations. No workspace discovery, indexing service or retained
cache is needed. A consumer that manages a larger collection continues to
use the generic retrieval contracts.

The request has one wall deadline and one step allowance. The operator's
exclusions, resource limits, quality floor and cancellation apply throughout.
Keep all selected grant identities open and recheck them at delivery. A
revocation, replacement or exhausted budget invalidates the response.
Only experimental standard-risk requests are admitted. A digest identifies
the bytes observed, without authenticating the person who produced them.

## Evidence

Use the existing readers and supervised operations. Position text slices in
a named source view. Preserve page locations, record numbers and physical
lines, worksheet coordinates, or times on the original timeline. Distinguish
OCR, transcript, converted text, structured projections and visual detections.
Use the final fraction of a recording even when its container duration extends
past the last frame. Record empty detections, truncation and unavailable
observations separately.

Use the same chunk, vector collection, rank fusion and evidence contracts as
the other tools. For an explicit per-source selection, reserve candidate
slots before fusion and use the worksheet name as lexical context. The
original cell text stays intact. A typed vector route and the exact model
revision must match at each search. Visual search is independent of
textual evidence. No textual NLI applies to raw media.

The returned excerpts are material for review. Literal contact and coverage
cannot certify an inference. Return insufficient evidence when required
quoted text or identifiers are missing. Expose visual matches separately
even on abstention. A question with multiple parts can still require
additional source or field requirements. An application can supply those
requirements and citations to the existing evidence capability.

The first mixed-source study found a product in a manifest without a
matching price in the relevant worksheet. If requested, bind literals to a
single source and text chunk including its section. Count matching chunks
before the ranking limit and require a returned witness. Abstain on a
missing requirement or requested uniqueness violation. Keep observations
available for review. An explicit condition carries information from the
caller. Evaluate this separately from question-only retrieval.

## Acceptance

* Test the public CLI and stdio request with temporary grants, multiple
  formats, original locations and missing evidence. Reject direct paths,
  ambiguous windows, expired grants, changed files and late revocation.
* Preserve elapsed time, cost, worker provenance and coverage. Test a real
  video with an incomplete last second and a long table with continuation.
* Measure mixed-source completeness independently from literal contact,
  lexical and dense retrieval quality, and any downstream decisions.
  A partial or wrong result is a qualification finding.
* Preserve existing defaults, keep generated inputs and private evaluations
  local and require an independent pass before any default promotion.

[Contract](../knowledge.md#questions-over-granted-sources) ·
[Protocol](../../benchmarks/complex-plan.md#one-question-interface) ·
[Qualification](../../benchmarks/complex-report.md)
