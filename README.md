# Business Entity Resolution Service

**[Interactive matching demo](https://abiya-alex.github.io/uk-business-entity-resolution/demo-site/)** (exported fictional scenarios; no live backend).

Names and addresses are rarely written the same way in two databases. This service finds likely links between organisation records, leaves uncertain cases for review and keeps a history of matching decisions. The evaluation uses UK charity and company records as a practical example. Suggested links are not official identity verification.

**Python 3.12 · FastAPI · PostgreSQL · Docker · Amazon SQS · CloudFormation**

| Candidate comparisons avoided | Held-out F1 | Application coverage | Local HTTP requests |
|---:|---:|---:|---:|
| 99.86% | 92.91% | 93.21% | 7,597 (0 recorded failures) |

These measurements describe distinct controlled experiments; they are not production service guarantees.

## Architecture

```mermaid
flowchart LR
  CH[Companies House] --> ING[Normalize and ingest]
  CC[Charity register] --> ING
  ING --> DB[(PostgreSQL: records, ledger, history)]
  ING --> Q[Jobs queue]
  Q --> W[Reconciliation workers]
  DB --> W
  W --> DB
  Q --> DLQ[Dead-letter queue]
  DB --> API[FastAPI search and review]
  API --> P[Prometheus]
  P --> G[Grafana]
```

The local stack uses ElasticMQ. The temporary AWS environment used real SQS, EC2 and Systems Manager. See [architecture and engineering decisions](docs/architecture.md).

## Quick start

Requires Docker Compose, Git and Python 3.12. Use a fresh local environment for the fictional demonstration fixtures; do not run ingestion against a valuable existing database. Keep ports and credentials local.

```sh
docker compose up --build -d
docker compose ps
docker compose exec api python -m src.ingest data/companies_demo.csv data/fsa_demo.csv
```

Open [API documentation](http://localhost:8000/docs), [Grafana](http://localhost:3001) or [Prometheus](http://localhost:9090). The legacy ingestion command demonstrates the original path; the versioned reconciliation workflow is documented separately. Review endpoints require the configured bearer token. See the [runbook](RUNBOOK.md) and [demo guide](docs/demo.md). Stop with `docker compose down`; do not add `-v` unless you intend to destroy the database.

## Evaluation

The real-data study profiled 397,443 charity register records, selected 5,000 linked queries and retrieved a controlled pool of 8,165 company candidates. Official company identifiers serve as reference labels, not inputs to the matcher.

| Policy | Held-out queries | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| Tuned pair scoring | 2,000 | 91.55% | 94.30% | 92.91% |
| Conservative ranked automatic links | 1,000 fresh queries | 100% observed | 79.50% | 88.58% |

The first experiment reduced comparisons from 16,330,000 to 22,195. The second observed 795 correct automatic links and no incorrect automatic links; it trades recall for conservative decisions. The cohorts differ, so the rows are not a direct head-to-head comparison. See [evaluation methodology](docs/evaluation.md) and [ranked policy results](docs/reconciliation-results.md).

## Performance and reliability

![Measured local worker throughput and API load](docs/assets/performance.svg)

50 application tests passed with 93.21% statement coverage. Across five short paced local load scenarios, 7,597 HTTP requests recorded no failures; the 100-user scenario reached 112.59 requests/s with p95 latency of 590 ms. Two workers achieved 30.67 jobs/s versus 23.90 with one in a single trial. Local worker and database interruption experiments recovered through explicit ledger replay; no disk-loss or autonomous disaster-recovery guarantee is claimed.

See [performance measurements](docs/performance-results.md) and [benchmarking guide](docs/performance-runbook.md).

## AWS verification

```mermaid
flowchart LR
  CLI[Local deployment controller] --> CF[CloudFormation]
  CLI --> SSM[Systems Manager]
  CF --> EC2[Temporary EC2: API, PostgreSQL, worker]
  SSM --> EC2
  EC2 --> SQS[Amazon SQS]
  SQS --> DLQ[Dead-letter queue]
```

A temporary Stockholm EC2 deployment completed all three synthetic reconciliation jobs, produced two automatic matches, matched offline predictions exactly, isolated a poison message and passed five HTTP acceptance checks. The deployment used CloudFormation and Systems Manager with no public inbound ports. Stack, instance, volume and queue cleanup was verified. Final billing reconciliation was pending at measurement time. No permanent public endpoint or cloud load benchmark is claimed.

[Cloud verification report](docs/cloud-verification.md) · [Reproduction and cleanup instructions](infra/phase-f/START_HERE.md)

## Development checks

```sh
python -m pip install -r requirements-dev.txt
python -m ruff check .
python -m mypy src
python -m pytest --cov=src --cov-report=term --cov-fail-under=85
```

## Documentation

[Documentation index](docs/index.md) · [Data sources](docs/data-guide.md) · [Operational runbook](RUNBOOK.md) · [Limitations](docs/limitations.md) · [Changelog](CHANGELOG.md)

Development attribution: the project began with a generated implementation baseline and was developed with AI assistance. Subsequent experiments, verification and engineering decisions are recorded in the repository history. Raw data, credentials and reference-label files are not included.
