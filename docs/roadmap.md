# Roadmap

Issues are grouped by milestone identifiers in titles, not native GitHub milestones (the available connector cannot create milestones). Keep issues open for unverified acceptance. Do not integrate Coucou unless the owner explicitly authorizes it; standalone validation alone does not trigger integration.

| Group | Issues | Outcome |
| --- | --- | --- |
| M0 — Foundation | #1, #2 | Standalone package, catalog, local provisioning |
| M1 — Core capabilities | #3, #4, #5 | Capability resolver, ONNX adapters, MCP/CLI |
| M2 — Enrichment | #6, #7 | Documents/code and evidence composition |
| M3 — Local qualification | #8, #9 | Hardware/quality benchmarks and lifecycle |
| M4 — Follow-up | #10, #11 | Coucou and additional research |

Dependency order: #1 → #2 and #3 → #4 and #5 → #6 and #7; #8 and #9 gate #10. #11 may be researched independently. Tesy inference research remains in the Tesy repo, with no change made by this project.

## Definition of done
- Versioned interface and tests; no arbitrary model name in consumer requests.
- Explicit model provenance; no model downloads during serving; model scores carry limitations.
- Model-specific acceptance includes real offline execution and PT/EN fixtures, measured resource peaks and comparison against baseline.
- Integration is opt-in and does not change existing routers/runtimes.

Version 0.2.0 implements the experimental full profile and SSD admission; see [full profile](full-profile.md). New models must pass local real-weight acceptance before promotion.
