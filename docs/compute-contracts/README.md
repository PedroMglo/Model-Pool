# Compute-provider contracts — research v1.1.0

Decision (2026-12-19, [#18](https://github.com/PedroMglo/Model-Pool-MCP-/issues/18)): reuse official Colab and Kaggle MCP interfaces first; official CLI/API only for proven, qualified gaps; no separate Compute-Pool MCP. This is specification-only. No adapter, new runtime, scheduler, account login, cloud activation, code execution or new package dependency is introduced. Existing offline/local-first inference is unchanged.

## Files
- `provider.schema.json`: versioned JSON Schema (Draft 2020-12) for a provider/plan and its individual resource catalogue.
- [`google-colab-free.json`](../../src/model_pool_mcp/compute/google-colab-free.json): the first declaration. CPU standard, T4 and TPU v5e-1; locked premium options are recorded separately and not selectable.
- `observation.schema.json`: local, timestamped eligibility, allocation, usable memory, limits, usage, job outcomes and workload-specific benchmark records. No real telemetry is fabricated or committed. Real observations must remain outside Git and omit secrets, account identity and private paths.

The Kaggle Free declaration records owner-observed eligibility, successful independent GPU execution on two T4s, and an unallocated TPU v5e-8 request observed queued on 2026-12-19. Modal and other future providers remain unverified. Keep declarations separate and validate actual entitlement and permitted use. Avoid a new implementation or fork of provider tooling. Existing consumer/host can invoke both MCP servers, or an optional thin MCP client can be evaluated if policy enforcement requires it; no implicit server-to-server calls.

- [`kaggle-free.json`](../../src/model_pool_mcp/compute/kaggle-free.json): second declaration; GPU T4 x2 and TPU v5e-8, distinct weekly quota scopes and no live balance inferred. TPU allocation and concurrency remain unverified; owner deferred the TPU smoke until availability, without blocking local work. Kaggle's free notebooks are restricted to ML/data science; no general-purpose compute farming or hosted endpoints.

## Contract semantics
A provider profile describes a plan and a policy boundary, not a live reservation. Each `resource_id` is unique within a provider/plan; live records join on (provider_id, plan_id, resource_id). Selectors are hints only: obtain an eligible exact spec using Google's discovery interface before an approved assignment. The initial UI evidence is not an authenticated entitlement snapshot; T4 connected per owner; TPU v5e-1 assigned with JAX 0.11.2 (one TpuDevice), and owner confirmed BF16 matrix computation succeeded on 2026-12-19. CPU-only allocation remains untested. TPU smoke confirmation is not a measured benchmark; elapsed time and numeric output were not supplied. Do not select any premium/locked option by default.

- `nominal_device_memory` is manufacturer data **per accelerator**, with GB or GiB preserved. Compare job peak memory plus reserve with **measured free bytes**; never treat aggregate device memory as contiguous or host RAM as device RAM. Unknown usable memory requires a small approved probe, or abstention.
- `peak_compute` is a theoretical precision- and operation-specific peak, not a measured job speed. Never compare FP32 with BF16/INT8 as interchangeable performance. Candidate frameworks/workloads are compatibility hypotheses; pin versions and qualify workload correctness. CPU core count and RAM are intentionally unknown until assignment.
- Provider prices/limits are inherited unless a resource has a non-null override. A declared zero incremental rate applies only to the actual verified free entitlement and allowed workload. Rates in currencies, CU/hour or other credit units are not interchangeable. Never infer free eligibility or paid credit balance from a static manifest. Unknown cost or exhausted credits must fail closed for remote allocation; no purchases, automatic upgrades, fallbacks to paid, or billable cloud add-ons.
- Colab's published up-to-12-hour session ceiling is not remaining quota or a reservation. The proposed **30 min** per-job timeout and **one** managed job at once are conservative project defaults, not Google quotas; actual allowed limits may be lower. Remaining free time, reset schedule, idle timeout, paid CU balance and provider concurrency are deliberately null. The interactive TPU smoke test passed per owner; concurrent independent notebooks remain unverified. Do not change the conservative defaults on that basis. No distributed workers on Free.
- Live records may be stale (`valid_until` or locally configured TTL), contradictory, absent, or refused; treat as unknown/no-go unless fresh positive evidence and explicit policy permit scheduling. `eligible` only says entitled to ask, not available or guaranteed. If the provider refuses, stop and surface the error; don't repeatedly probe, switch accounts or evade quotas.
- `null` in telemetry means unknown/not reported, never zero or infinity. Provider-level pricing/limits are fallbacks for null **overrides only**. All source IDs must resolve to the declaration's source list. Observation resource IDs must resolve to the corresponding provider declaration. Validate semantic invariants (including memory_free <= memory_total, active_device_seconds <= allocated_device_seconds, ordered times when present) in future consumer, not just JSON shape.

## Provider interfaces: MCP-first, CLI-fallback

Use the order of declared `interfaces` as preference, not proof of authorization or availability. For both Colab and Kaggle, first discover and qualify the official MCP via the existing compatible host/client or minimal optional local bridge. Use the official CLI/API solely for a documented functionality gap (missing tool, insufficient information or incompatible supported operation), with recorded rationale, explicit approval and the same account, policy, quota and ownership scope; do not retry an uncertain create/cancel operation through another interface or bypass refusal. Do not fork provider implementations or build another MCP. Read-only discovery before any opt-in execution; OAuth preferred, approved token fallback kept in local secure credential storage, never in declarations or logs. Manual-only/no-go where official methods cannot guarantee correct ownership and lifecycle handling.

Kaggle's [official MCP](https://www.kaggle.com/docs/mcp) at `https://www.kaggle.com/mcp` documents `get_notebook_info`, `create_notebook_session`, `get_notebook_session_status`, `cancel_notebook_session`, `list_notebook_session_output` and `download_notebook_output`. Use authenticated live discovery to validate shapes, scopes, applicable free-plan eligibility and actual output/operation semantics. Creation returns a long-running operation; cancellation uses a kernel session ID, whereas documented status uses notebook identity. Verify exact job-owned session correlation (not just last notebook status), queue transitions and cancellation/release confirmation before automation. Map provider QUEUED to queued, CANCEL_REQUESTED to cancel_pending and confirmed CANCEL_ACKNOWLEDGED to cancellation only for the matching owned session; do not equate COMPLETE or a cancel acknowledgement alone with proven allocation deallocation. Research official quota/availability discovery; if absent, manual owner observation or unknown. The declared free plan and allowed ML/data science domain remain unchanged; no automatic enablement and no general-purpose compute farming. Pending TPU smoke is not a blocker for local/mock development.

## Availability, queues and quota scopes (v1.1.0)

The additive schemas accept existing 1.0.0 documents (the Colab declaration remains unchanged); new records use 1.1.0. Resource `quota_policy` describes published per-resource-family quota windows and scope, and never a live account balance. `quota.scope_id`, `limit_seconds`, `used_seconds` and existing remaining/reset fields in observations carry actual provider-reported values when obtainable. Scope joins include the authenticated local account identity (not committed). GPU and TPU weekly scopes on Kaggle are different; GPU limit can float. Do not multiply reported quota seconds by the number of devices or sum quotas with device-hours. Hardware memory/peak figures are per device; T4 x2 and v5e-8 do not imply contiguous pooled memory. Historical owner smoke evidence does not establish current availability; observed hardware count and queue state are dynamic.

Eligibility, quota, availability, queue and allocation are separate. Availability may be `available` (positive current evidence, not guaranteed), `queued`, `unavailable`, `allocated`, `refused`, `cancel_pending`, `cancelled` or `unknown`; queued has no assigned device. Optional queue record carries an opaque request reference, state, entry time, elapsed wait, deadline/max wait and estimated remaining wait with source/sample count. Null means unknown. Do not claim ETA without official or empirical evidence; estimates are conditional, not reservations. Record queue entry/exit, cancellation confirmation and right-censored wait samples separately from actual allocations/active compute, and do not assume queue time consumes no provider quota unless confirmed.

Default suggested queue budget for Kaggle is **120 seconds** (project proposal, configurable per approved workload and fitting its end-to-end deadline, not Kaggle's queue cap). A pending allocation is not a running compute job; do not hold the MCP's local worker/execution lock while waiting. Research an asynchronous/nonblocking scheduling path, or return an explicit deferred result if the existing public request cannot safely wait. Compare total latency: queue + allocation + setup/transfer + execution + release, with freshness and uncertainty. If wait budget expires or next candidate is preferable, cancel the pending owned request via officially supported means; confirm cancellation/terminal state before placing another remote allocation or releasing the managed-job slot. Handle late assignment by promptly releasing it; surface unresolved cancellation and stop new unattended allocations. Local equivalent fallback only if approved, semantically compatible and no duplicate logical execution. No alternative account or repeated probe to evade quota; quota/ineligibility denial is not a queue timeout. If cancellation cannot be verified or requires interactive action, manual-only/no-go for automatic dispatch. The official Kaggle MCP documents notebook status and cancellation; exact queued/interactive session correlation, cancellation confirmation, free entitlement, quota discovery and actual release remain to be qualified. CLI is a fallback only for proven gaps. Current Kaggle profile is disabled and automation unqualified.

## Selection procedure (future implementation, not enabled)
1. Filter by owner-authorized workload, confidentiality, cost/budget ($0 out of pocket by default), supported execution mode and actual entitlement. Local/private remains the default. Do not expose arbitrary code execution through Model Pool.
2. Filter for required device class, frameworks, precision, usable per-device memory (+ reserve) and proven correctness. Prefer local if feasible; don't choose remote just because theoretical FLOPS are higher.
3. Estimate end-to-end job time including allocation, dependencies, upload/download, execution, setup and result persistence from comparable measured benchmarks. Reject jobs exceeding conservative job timeout or known provider limits. If no comparable benchmark exists, abstain or ask for approval to perform a short representative measurement; distinguish estimate from measurement. Free quota unknown is not a commitment; an optional short interactive experiment may proceed only with authorization and verified free entitlement, without promising completion.
4. Rank eligible options by cost and expected time under the job's constraints, then reliability (observed completion/interruptions), preserving provenance; do not compare vendor compute-unit balances directly or silently change precision. If no safe match, report reason and request owner decision rather than relaxing policies.
5. Execute via official supported tooling in interactive mode for now, preserve local logs of redacted measurements and authorized artifacts; release only experiment-owned resources as authorized. Headless/automatic dispatch remains blocked until #18 validates Free-tier terms and owner approves.
6. Accounting: track elapsed wall-clock vs allocated device-seconds vs active device-seconds (all per job, summing across assigned devices only when measured). For two independent one-device jobs lasting one hour concurrently: 1 hour elapsed across the pair, 2 allocated accelerator-hours. CPU core-hours must not be added as GPU-hours. Keep by device kind, metric, precision and scope. Credit balances and burn rates are account-level when aggregate; never use aggregate rate as an individual device's rate.
7. For a known paid balance and positive aggregate burn rate, balance / rate estimates **hours at current allocation**, not a guarantee or per-device quota. For Colab Free remaining hours = unknown. Display historical usage and empirical availability ranges only with sample counts, observation dates and uncertainty. Record refusal/interruption without aggressive quota exhaustion.

## Validation
Prerequisite: Python with `jsonschema[format]` available (for full format validation) (development environment only; no runtime dependency added). From repo root:

```bash
python - <<'PY'
import json
from pathlib import Path
from jsonschema import Draft202012Validator, FormatChecker
root = Path("docs/compute-contracts")
for name in ("provider.schema.json", "observation.schema.json"):
    Draft202012Validator.check_schema(json.loads((root / name).read_text()))
schema = json.loads((root / "provider.schema.json").read_text())
validator = Draft202012Validator(schema, format_checker=FormatChecker())
for profile in Path("src/model_pool_mcp/compute").glob("*-free.json"):
    instance = json.loads(profile.read_text())
    validator.validate(instance)
    ids = [r["resource_id"] for r in instance["resources"]]
    assert len(set(ids)) == len(ids), "duplicate resource_id"
    sources = {s["id"] for s in instance["sources"]}
    assert len(sources) == len(instance["sources"]), "duplicate source ID"
    for r in instance["resources"]:
        assert set(r["source_ids"] + r["initial_evidence"]["source_ids"]) <= sources
        if r.get("quota_policy") is not None:
            assert set(r["quota_policy"]["source_ids"]) <= sources
        if r["pricing_override"] is not None:
            assert r["pricing_override"]["source_id"] in sources
    for r in instance["excluded_options"]:
        assert set(r["source_ids"]) <= sources
    print("Validated:", profile)
PY
```

Actual hardware/availability and integration are not validated by schema validation. Keep issue #18 open.
