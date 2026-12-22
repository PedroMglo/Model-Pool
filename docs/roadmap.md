# Roadmap

Native milestones M0–M4 track active standalone issues. Historical entries and deferred integrations retain their original title groups. Keep issues open for unverified acceptance. Do not integrate Coucou unless the owner explicitly authorizes it; standalone validation alone does not trigger integration.

| Group | Issues | Outcome |
| --- | --- | --- |
| M0 — Foundation | #1, #2, #12, #13 | Standalone package, catalog, local provisioning |
| M1 — Core capabilities | #3, #4, #5 | Capability resolver, ONNX adapters, MCP/CLI |
| M2 — Enrichment | #6, #7, #14, #16 | Documents/code and evidence composition |
| M3 — Local qualification | #8, #9, #15 | Hardware/quality benchmarks and lifecycle |
| M4 — Follow-up | #10, #11, #17 | Coucou and additional research |

Dependency order: #1 → #2 and #3 → #4 and #5 → #6 and #7; #8 and #9 gate #10. #11 may be researched independently. Tesy inference research remains in the Tesy repo, with no change made by this project.

## Definition of done
- Versioned interface and tests; no arbitrary model name in consumer requests.
- Explicit model provenance; no model downloads during serving; model scores carry limitations.
- Model-specific acceptance includes real offline execution and PT/EN fixtures, measured resource peaks and comparison against baseline.
- Integration is opt-in and does not change existing routers/runtimes.

Version 0.2.0 implements the experimental full profile and SSD admission; see [full profile](full-profile.md). New models must pass local real-weight acceptance before promotion.

## 0.3.0 workstreams

| Phase | Acceptance and issues |
| --- | --- |
| 1 Stabilization | #14, #15. Repeat the real-weight scan, NER and ASR tests on a clean environment |
| 2 Qualification | #8, #14. Add held-out labeled data and report per-language coverage |
| 3 Specialist expansion | #6, #11. Measure grid OCR, uncertainty and seasonal methods against baselines |
| 4 Multimodal | #16. Validate video, sound and image retrieval with time-coded truth |
| 5 Composition | #3, #7, #17. Check evidence selection, abstention and unsupported synthesis claims |
| 6 Resources | #9, #13, #15. Measure pressure under a resident workload and validate external media |
| 7 Comparison | #8, #17. Compare standalone and paired helpers under identical load |
| 8 Distribution | #2, #12, #13. Reproduce installation, CI matrix and artifact receipts |

The new operations remain experimental. No integration follows from an issue closing.
