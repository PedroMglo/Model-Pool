# HPC roadmap evidence for issue #18

## Recovery and costs

Colab and Modal save creation intent before calling the provider, record exact
assignment evidence in the private SQLite ledger, and checkpoint the outcome
before cleanup. Mock restarts verified late assignments, an inconclusive empty
lookup, mismatched identities and a duplicate release. Tests also cover timeouts,
cancellation, a failed outcome write and an interruption during cleanup after
successful execution. The affected provider account stays blocked while the
resource is ambiguous.

Modal admits a bounded pilot only against current USD billing evidence.
Reservations account for pending credits and survive confirmed termination.
They are closed by attributable billing evidence or proof that Sandbox creation
was never submitted. A simulated stale observation, oversize usage cap and
insufficient unreserved balance all prevented Sandbox creation. Real Modal
billing ingestion for the historical pilot remains unconfirmed.

## Benchmark evidence

Five cold local CPU samples per size used PyTorch 2.9.1+cpu, seed 18, FP32
and the versioned T4 fixture. The input and prediction digests were consistent
within every size. End-to-end includes launching and waiting for the local
fixture process. The computation column is the timed fixture computation.

| Size | Training / held-out | CPU samples | Median compute | Median end-to-end | Comparable Colab / Modal |
| --- | ---: | ---: | ---: | ---: | ---: |
| Small | 2,048 / 512 | 5 | 13.90 ms | 2,852.17 ms | 0 / 0 |
| Medium | 8,192 / 2,048 | 5 | 34.59 ms | 2,914.28 ms | 0 / 0 |
| Large | 32,768 / 8,192 | 5 | 132.71 ms | 3,246.40 ms | 0 / 0 |

The earlier headless Colab observations for the small workload were 18.611 s
and 16.853 s through confirmed release. The earlier Modal observation was
70.047 s. These receipts predate the digest checks and provide screening
context. They do not establish three-size benefit or comparable p95.
The present session has no supplied Colab, Modal or Kaggle token and the
Modal observation is stale. No new cloud resources were requested.

## Accounting and routing

The read model exposes per-attempt phases, credit reservations and confirmed
usage, quota observations and the backlog beyond the current date window.
The CLI and five loopback dashboard views consume the same projections.
Incomplete intervals, overlapping device measurements and duplicate receipt
sequences are covered by the compute tests.

Local real-weight shadow validation checked query and passage vectors with
the installed E5 revision, English and Portuguese MiniLM label rankings and
scores, and four exact SymPy solve forms. Both Portuguese fixtures ranked the
unexpected label in both modes. The English fixture matched its expected top
label. The worker remained local in every case. The five-call median was
205 ms with the dashboard off and 218 ms with it idle. Across twelve loopback
GETs, dashboard latency was 7.84 ms at p50 and 12.53 ms at p95. These samples
screen for overhead and do not establish a regression threshold.

## Kaggle and activation

The public official MCP catalogue advertised GPU quota and notebook-session
operations. Status can be queried by notebook and version while cancellation
takes a kernel session ID. An authenticated quota read remains unresolved
after the earlier OAuth tool response. GPU quota, exact request-to-session
correlation and terminal resource release are required before scheduling the
T4 ×2 fixture. The TPU remains deferred.

No capability, implementation and provider combination has the evidence for
owner activation review. All public requests still execute locally. Issue #18
remains open for comparable provider samples, capability parity and cost,
and real lifecycle evidence. [Issue #18](https://github.com/PedroMglo/Model-Pool-MCP-/issues/18)
