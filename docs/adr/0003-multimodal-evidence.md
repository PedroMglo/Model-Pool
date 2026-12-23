# Multimodal evidence and independent vector spaces

Status: accepted for experimental implementation.

Extend the existing knowledge contract with media modalities, exact source
locators, temporal intervals and normalized spatial regions. Preserve
derivation and specialist revisions alongside returned candidates. A single
source may supply independently attributable observations, OCR, detections
and transcripts. Temporal overlap links those observations and carries no
semantic interpretation.

Use the installed CLIP projection for compatible image and text vectors.
An indexed video frame or a scene's representative frame uses the same
image projection, with its distinct processing method and timestamp or
interval recorded. Use E5 for native text and textual derivatives. Retain
exact representation comparisons along every dense lane. Explicit fusion
across lanes uses ordinal positions and records each lane's representation.
The same contract accepts up to four explicitly named provider searches in
one request. Each receives its own approved scope and vector. Apply temporal
overlap before ranking so the database's top K budget is used within scope.
Independent ranks require explicit fusion. Queries share a deadline and
return a per-search receipt. Independent providers retain separate snapshots.
Maintain textual evidence input for the cross-encoder and textual NLI.
The common contract can carry other representations when qualified.
The experimental acoustic texture encoder uses a separate 58-dimensional
cosine space with its own immutable processing revision. Its acoustic
nearest neighbors carry timestamps and stay outside text NLI.

The PostgreSQL reference stays behind an operator-configured provider. The
database experiment owns schema creation and loading in an external runner.
The provider uses only a read-only role across the explicitly configured
relations. This division permits repeatable testing with public data
without introducing a storage dependency into the MCP.

The public pilot supports the contract and exposes weaknesses in OCR
coverage, speech recognition and FTS. It keeps existing defaults and
supports further paired comparisons before promotion.
[First live experiment](../../benchmarks/multimodal-live-report.md) ·
[Independent media experiment](../../benchmarks/independent-multimodal-report.md).
