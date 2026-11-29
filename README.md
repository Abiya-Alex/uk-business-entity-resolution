# UK Business Entity Resolution Service

A local backend engineering portfolio project linking Charity Commission register entries to Companies House company records. It retains the original fictional food-premises fixtures for regression testing. Candidate links are suggestions, not official identity verification.

## Architecture

```mermaid
flowchart LR
 CH[Companies House API] --> I[Canonical company ingestion]
 CC[Charity Commission TSV] --> Q[ElasticMQ queue]
 I --> DB[(PostgreSQL)]
 Q --> W[Matching worker]
 W --> DB
 Q --> DLQ[Dead-letter queue]
 DB --> API[FastAPI search and review]
 API --> P[Prometheus]
 P --> G[Grafana]
```

## Quick start

Python 3.12, Git and Docker Compose. Local-only credentials; never expose the services publicly.

```powershell
docker compose up --build -d
docker compose exec api python -m src.ingest data/companies_demo.csv data/fsa_demo.csv
python -m ruff check .
python -m mypy src
python -m pytest --cov=src --cov-report=term-missing --cov-fail-under=85
```

API: http://localhost:8000/docs; Grafana: http://localhost:3001; Prometheus: http://localhost:9090. See RUNBOOK.md. Do not delete database volumes. See docs/DATA_GUIDE.md for real-data workflows and docs/problem.md for scope.

## Verified Phase A/B results

- 24 passing tests and 90.32% statement coverage at Phase B completion; Windows and Linux Python 3.12 CI.
- Synthetic 5,000-company, 20-query workload: 100,000 to 4,000 candidate comparisons (96% reduction), 4,904.782 ms to 127.459 ms, all 20 known candidates retained.
- SQLite cache benchmark: 10 builds to 1 over 10 unchanged polls.
- Synthetic PostgreSQL 50,000-row query: 24.421 ms to 0.087 ms, with changed substring-to-prefix semantics.
- Both expected fictional matches recovered and an unknown business returned no match.

These are single-run measurements under specific synthetic workloads, not production latency or real-world accuracy. See docs/verification and docs/decisions/phase-b-engineering.md. Phase C results are reported separately in docs/RESULTS.md after verification.

## Evaluation and limitations

Official company numbers provide reference labels; the query matcher does not see them. The corpus includes companies fetched using those labels plus same-postcode distractors, so evaluation is conditional on a controlled pool, not independent nationwide search. Incorporated charities may be cleaner than other records. Contact addresses may differ from registered offices, and different company numbers are not proof of unrelated entities. The candidate cap can omit real matches. The tuned evaluation threshold is offline unless separately deployed and tested. Scores are not calibrated probabilities. The legacy `fsa_id` field is retained as a query ID for backwards compatibility.

ElasticMQ is a local SQS-compatible emulator, not AWS. Review endpoints are unauthenticated and local-only; queue durability and snapshot reconciliation remain future work. The 85% coverage gate measures application `src`, not the separate data preparation/evaluation scripts; those scripts have focused tests. No production or cloud deployment claims.

Sources: Charity Commission for England and Wales public register and Companies House Public Data API. See docs/DATA_GUIDE.md for source URLs, attribution and privacy precautions. Raw data, API keys and truth files remain private. This project began from a generated implementation baseline; subsequent testing, benchmarking and engineering decisions are documented in the Git history.

## Real-world evaluation

The service was evaluated using official Charity Commission
and Companies House records, with company registration
numbers reserved as reference labels.

| Metric | Result |
|---|---:|
| Charity register records profiled | 397,443 |
| Charity queries | 5,000 |
| Company candidates | 8,165 |
| Held-out queries | 2,000 |
| Precision | 91.55% |
| Recall | 94.30% |
| F1 score | 92.91% |
| Blocking recall | 99.00% |
| Candidate reduction | 99.86% |
| Synthetic corruption F1 | 88.08% |

Candidate blocking reduced 16,330,000 exhaustive
comparisons to 22,195 while preserving reference-link recall.

The local asynchronous pipeline processed all 5,000 queries
with zero quarantined records and no remaining dead-letter messages.

Automated feature-level diagnostics analysed all 194 error entries.

Results describe a controlled candidate-pool experiment.
The tuned threshold was evaluated offline.
No nationwide production accuracy is claimed.

See [Evaluation Results](docs/RESULTS.md) for methodology,
baselines, diagnostics, confidence intervals and limitations.

<!-- phase-d-results:start -->
## Phase D — ranked matching and durable reconciliation

On 1,000 fresh held-out charity queries, the ranked policy achieved 100.00% precision, 79.50% recall and 88.58% F1 for automatic links; automatic-link coverage was 79.50%. The controlled candidate pool contained 2,362 companies.

The local PostgreSQL-backed reconciliation ledger completed 2,000 jobs across two runs, including queue restart and deliberate duplicate delivery. Two worker replicas were running, current multiple-auto queries were zero, and live predictions exactly matched offline rankings. The result is a local recovery experiment, not an AWS or production availability claim.

See [Phase D results](docs/phase-d-results.md) and [runbook](docs/PHASE_D.md) for methodology, configuration, same-cohort baselines and limitations.
<!-- phase-d-results:end -->

## Phase E performance and reliability

See [measured local benchmarks](docs/phase-e-results.md) and [runbook](docs/PHASE_E.md). Experiments preserve Phase D predictions and report observed results, not production capacity.
