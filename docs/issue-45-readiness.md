# HPC operational readiness · #45

The candidate is local work based on `cdc83a449ecf90c0f4588a0b9e66b4992f47ea30`.
Model Pool is based independently on `6fd84504876dc05f49118263b4d5f7b45c094af1`.
Their merge base is `ba2383cf34909843071715191488cbf2565e76d4`. HPC has 49
unique commits and Model Pool has 24. The last documented HPC deployment is
`726976610f539d5b0823eda941baa583df57fb6b`. On 31 Dec 2026 the VPS loopback
dashboard returned HTTP 200 on port 8890 through the existing read-only
SentinelX connection. The agent could not read the HPC user's service bus or
Docker socket. The running source digest, ledger identity and provider
entitlements therefore remain unverified.

## Convergence order

1. Keep the #19 provider profile and dynamic observation schemas as the
   discovery and research vocabulary. Runtime uses the existing
   `compute.contracts` for selections and receipts and `AccountEvidence` for
   observed private account facts. A catalogue entry such as Kaggle GPU/TPU is
   inventory. Use `hpc_capabilities` for reviewed workloads that an adapter can
   serve and `hpc_usage_report` for fresh observations or explicit unknowns.
2. Keep the lifecycle, attempt UUID, private recovery handles and compatibility
   writer together. HPC changes since the deployed baseline include the
   operator E5 probe, reference isolation and timing (#32, #33, #35, #37),
   owned bootstrap (#38), pinned wheel and portable receipts (#39), then
   workspace-bound accounting (#40). Rehearse each release against the
   existing ten-tool MCP and old ledger reader.
3. Use a reviewed, signed source archive and its own
   `deploy/hpc/requirements-vps.lock` for HPC. Keep the Model Pool lock,
   worker environment, entrypoint and release independent. Keep account
   evidence and provider credentials with the private HPC store. The
   signed integration can carry narrow, reviewed changes from each base.
   The store and previously verified release directory remain available
   across a release pointer change.
4. Before activation, rehearse a static source pin, an isolated copy of
   the ledger, and cloud-disabled stdio discovery, usage and job status.
   Exercise rollback to the old reader with the candidate-written ledger
   copy. Report any live smoke and allocation as separate gates.

## Candidate policy

Colab requires observed Free subscription and the reviewed standard hardware
spec at preflight. It rechecks their timestamps inside the existing ledger
write transaction immediately before the recorded allocation intent.
Evidence at the 15-minute boundary, from the future or without an aware
timestamp is ineligible. Pending or ambiguous provider releases remain an
account-level veto. Local rolling hours are an estimate and the official
remaining hours stay unknown.
T4 and TPU use separate local windows. T4 keeps the configured GPU ceiling.
The TPU research ceiling defaults to zero and a positive value requires
separate authorization. Kaggle GPU and TPU observations remain read-only.

The candidate also requires a private `HPC_COLAB_BILLING_EVIDENCE` file from
the operator. It is a JSON array with at most 32 entries. An entry uses
`schema_version` 1, an opaque `account`, the existing
`colab_credential_scope(project, token, refresh_grant=...)` digest,
`resource` (`t4` or `tpu-v5e1`), a list of reviewed `workloads`,
`billing_disabled` true, an aware UTC `observed_at`, and `source`
`operator-verified-google-cloud-billing`. Record it only after the
operator verifies the project and authorizes those workloads. Use one
entry per account, credential scope and resource. File owners should
write new evidence atomically with mode 0600. A refresh grant can keep
the scope stable through token refresh, and neither token nor grant
belongs in this file. The approval is checked before preflight and again
before allocation. Expiry has no effect on access to reconciliation.

Modal's report derives its estimated USD and GPU hours from the same
workspace-scoped headroom as the reservation gate. The initial reserve
and recheck still enforce the Starter cycle, zero spend cap and 10%
margin. A free credit balance or runtime eligibility observation is not
proof that a device is available to this workload now. Kaggle retains
read-only GPU and TPU quotas and stays outside the executor registry.

## Gate evidence

| Gate | State | Evidence |
|---|---|---|
| Current candidate source and branch ancestry | PASS | Both GitHub revisions verified locally, including the branch delta and #19/#39/#40 roles. |
| Local provider controls | PASS | 163 regressions with one skip in the existing Python 3.12 environment. The tests use fixtures for provider calls, with a Python socket guard allowing loopback only. Coverage includes expired or wrong-scope approval, late expiry, exhausted budgets, resubmission, provider failure, cancellation and release. |
| Local package and rollback | PASS | The 68 pinned packages installed in an isolated Fedora Python 3.13.18 environment and passed dependency validation. The same 163-test suite ran with five optional skips under that lock. Two source archives reproduced the same digest. The extracted candidate and the previous `7269766` reader both exposed the same ten tools, reported cloud disabled and read a synthetic confirmed release in the same SQLite copy. The ledger digest stayed identical across the readback and pointer rollback. |
| Live dashboard route | PASS | HTTP 200 through the VPS loopback only. No submit, refresh or reconcile attempt. |
| Running tag, process, ledger and provider credentials | BLOCKED | SentinelX cannot read the application account's bus or ledger. Current provider billing, quotas and account availability require separately authenticated read-only discovery. |
| Signed release, production smoke and rollback | BLOCKED | Signing, Debian-specific installation and an authorized production smoke remain gates. The source and account evidence are available for local review. |

Production resource validation on Contabo waits until the Mesh
consumers are live and the VPS shows its normal production demand.
The authorized smoke and fresh provider account evidence remain
separate operational gates.
