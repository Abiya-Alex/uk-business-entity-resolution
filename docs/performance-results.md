# Performance and reliability — local performance and reliability

Baseline: `e6a3b0e2cccef727e6cef379d352c7d3c3e41a08`; 1000 queries, 2362 companies.

## Worker scaling

| Workers | Jobs | Seconds (including startup/poll) | Jobs/s |
|---:|---:|---:|---:|
| 1 | 1000 | 41.84 | 23.90 |
| 2 | 1000 | 32.61 | 30.67 |
| 4 | 1000 | 34.14 | 29.29 |

## API load

| Users | Requests | Failures | RPS | P50 ms | P95 ms | P99 ms |
|---:|---:|---:|---:|---:|---:|---:|
| 1 | 53 | 0 | 1.9596167598814822 | 11 | 20 | 54 |
| 10 | 538 | 0 | 18.621876981354237 | 13 | 87 | 170 |
| 25 | 1341 | 0 | 46.471604652988944 | 13 | 52 | 130 |
| 50 | 2436 | 0 | 86.26417144155955 | 18 | 130 | 240 |
| 100 | 3229 | 0 | 112.58810164051131 | 190 | 590 | 800 |

## Fault recovery

- worker: 1000 pending, 1 in flight before fault; 35.95 s to drain; exact prediction parity.
- database: 1000 pending, 1 in flight before fault; 35.20 s to drain; exact prediction parity.

- Poison message: one message reached the isolated dead-letter queue; durable ledger unchanged.

## Development-only blocking comparison

| Strategy | Comparisons | Blocking recall | Correct auto | Incorrect auto | Median seconds |
|---|---:|---:|---:|---:|---:|
| legacy | 33379 | 98.7667% | 2350 | 0 | 5.639 |
| expanded | 147840 | 98.9000% | 2350 | 0 | 21.251 |

No production policy or frozen held-out result was changed.

## PostgreSQL plan and resource sampling

See aggregate JSON for sanitized EXPLAIN ANALYZE nodes and sampled per-container CPU/memory percentages.

## Limitations

- One trial per load and worker level; local hardware only; timings include orchestration and polling.
- HTTP load includes ramp-up and rate limiting; failures are reported, not hidden.
- Database interruption is process/container loss, not disk loss. Fault injection observes in-flight messages before issuing the fault, not exact transaction timing.
- DLQ experiment leaves one deliberate poison message in isolated infrastructure.
- CPU and memory percentages are sampled Docker metrics, not host-wide utilization.

Reproduction: see [Performance and reliability runbook](performance-runbook.md).
