# Ranked matching and durable reconciliation

## Scope and decisions

- The original pair-scoring implementation and its evaluation are retained for comparison. The legacy `src.ingest` path remains backward compatible; use the versioned reconciliation CLI for the new ranked policy.
- Rank candidates deterministically, retaining at most one automatic link. Require an adequate name score, corroborating address/postcode, and a margin over the runner-up. Missing comparable address or postcode fields redistribute weight; missing both prevents an automatic name-only decision. Heuristic scores are not probabilities.
- Extend blocking with rare complete name tokens, while keeping the 200-candidate scoring cap. The cap can omit true links; the fresh and corrupted evaluation measures that trade-off. Posting-list lookup itself is not bounded by the scoring cap.
- Use immutable policy fingerprints, a complete candidate snapshot revision, monotonically increasing run IDs, durable per-job payloads and a per-query database lock. New complete runs archive and replace previous predictions, even if no candidate survives. Stale runs are skipped. Approved/rejected human decisions cause a `manual_conflict` status rather than being silently overwritten. Reconcile all queries affected by a candidate snapshot change; queries omitted from a new run keep their previous predictions.
- Write snapshot replacement, run metadata and pending ledger rows in one database transaction. Publish opaque job IDs in batches of at most ten. Acknowledge messages only after transaction commit. Recover uncertain or failed publishing with explicit replay of pending ledger rows. Duplicate delivery is expected, not exactly-once queue semantics. Restart recovery depends on the database volume surviving. No automatic DLQ redrive or database disaster recovery is claimed.
- Restrict review list and mutation endpoints with an environment-provided bearer token. Fail closed when no token is set. Keep existing response list shapes and add bounded `limit`/`offset`, deterministic ordering and structured error fields. The token is local demonstration authentication, not RBAC, TLS or production identity management.
- Scrape aggregate ledger-state and multiple-auto gauges via the existing API Prometheus endpoint, and log structured reconciliation outcomes in workers. Gauges aggregate DB state across worker replicas; no per-worker performance metrics or capacity claims yet.

## Evaluation protocol

Tune on the original Phase C 3,000 development queries only. Freeze one ranked policy from a small predeclared grid. The selection goal is maximum recall subject to observed 97% development precision, otherwise highest observed precision and then recall; report whether the target was met. Use a fresh deterministic sample of 1,000 linked charities from the same raw snapshot, excluding every Phase C query ID and every Phase C reference/candidate company ID from new reference identities. Distractor candidate IDs may overlap. Compare the original threshold-65 and threshold-90 pair classifiers on the same fresh pool, measure ranked automatic links, review coverage and separate seeded corruption. Report precision, recall, F1 and bootstrap intervals, not just accuracy. Do not retune after viewing holdout metrics. All labels and source records remain outside the repository. No manual adjudication is required; do not claim verified legal root causes.

## Local operation

After starting an isolated Compose project and copying only canonical CSVs and the frozen policy into `/app/data/phase-d` in the API container:

```powershell
docker compose -p uk-charity-phase-d exec -T api python -m scripts.run_reconciliation start /app/data/phase-d/companies.csv /app/data/phase-d/charities.csv --policy /app/data/phase-d/policy.json
docker compose -p uk-charity-phase-d exec -T api python -m scripts.run_reconciliation audit
docker compose -p uk-charity-phase-d exec -T api python -m scripts.run_reconciliation replay
docker compose -p uk-charity-phase-d up -d --scale worker=2
```

`start` creates a new run and replaces the complete company snapshot atomically. `replay` republishes unfinished jobs, and is safe after publisher/queue loss provided PostgreSQL survived. Do not use a changing input snapshot or mix legacy ingestion with versioned runs during an experiment. Keep the Phase C Compose volumes and results intact. Do not run `docker compose down -v` on completed snapshots.

The Phase D kit automates a local restart experiment with workers stopped, replay of the durable ledger, duplicate delivery, two workers, a second versioned run and exact comparison with offline predictions. It verifies queue drain, zero multiple-auto queries, historical snapshots and review authentication. Capacity, forced worker crash under load, database failure and longer-running reliability experiments remain Phase E. The local SQS-compatible emulator is not actual AWS.
