# Architecture and design decisions

The service normalizes names and postcodes, limits candidate comparisons through blocking, and ranks candidates with weighted similarity. Conservative ranking adds a minimum name score and a margin between candidates; uncertain results can enter review. The legacy ingestion path remains available and does not inherit all ranked-policy guarantees.

The versioned reconciliation path stores durable job intent in PostgreSQL, publishes work to the queue and persists current decisions and historical snapshots. Queue delivery is at least once; duplicate delivery is handled through durable reconciliation rather than assuming exactly-once transport. A candidate revision allows workers to refresh their index when the canonical data changes. Explicit replay is the recovery mechanism demonstrated in local fault experiments.

FastAPI exposes search, review, health and metrics. Review uses a shared bearer token, not a production multi-user identity system. PostgreSQL provides transaction boundaries and indexed lookup; local Prometheus and Grafana provide observability.

The cloud overlay uses one disposable EC2 instance running application containers and PostgreSQL, real SQS and a dead-letter queue. CloudFormation provisions resources and Systems Manager runs the smoke test. It is a temporary single-instance experiment, not a highly available cloud architecture.

Further detail: [database decision](decisions/001-postgres.md), [queue decision](decisions/002-queue.md), [matching decision](decisions/003-matching.md), [ranked reconciliation](matching-and-reconciliation.md), [cloud evidence](cloud-verification.md).
