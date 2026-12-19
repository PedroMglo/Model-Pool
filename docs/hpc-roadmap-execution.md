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
insufficient unreserved balance all prevented Sandbox creation. A later
read-only Starter workspace check showed USD 30.00 in credits, USD 0.00
in displayed aggregate usage and a USD 0.00 net spend limit. Usage and
resource breakdowns supplied no exact cost for the historical sandbox.
The ledger therefore retains the workspace observation and leaves the
cost of that execution unknown.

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
70.047 s. Those receipts predate the digest checks and provide screening
context.

A subsequent pass measured one cold CPU worker and one independent Colab
runtime per size with the current fixture. All input and prediction digests
matched the corresponding CPU result. The request-to-release measurement
includes the provider preflight for Colab and process exit for the CPU.

| Size | Held-out accuracy | CPU compute | Colab compute | CPU end-to-end | Colab end-to-end |
| --- | ---: | ---: | ---: | ---: | ---: |
| Small | 98.44% | 16 ms | 311 ms | 2.423 s | 19.888 s |
| Medium | 99.61% | 17 ms | 476 ms | 2.044 s | 26.861 s |
| Large | 99.69% | 95 ms | 387 ms | 2.377 s | 21.326 s |

PyTorch versions were 2.9.1+cpu and 2.14.1+cu130. All three Colab
runtimes were independently confirmed released and Google Cloud reported
billing disabled before and after the pass. The measured result supports
keeping this fixture on the CPU. The series has one remote sample per size
and leaves p95 and current Colab quota unknown. Modal has yet to supply
digest-qualified samples for these sizes.

The local `embed` baseline used the installed E5 model, short synthetic
passages and a cold worker per request. All five calls per batch size
completed. Median wall times were 1.865 s for one passage, 2.340 s for four
and 2.157 s for sixteen. Peak worker RSS was 1,174 MiB across the three
batches. These are local service timings for small inputs. They leave the
accelerated adapter and its representation parity to a separate test.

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
