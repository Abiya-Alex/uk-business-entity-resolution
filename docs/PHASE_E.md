# Phase E runbook

The runner requires the verified `phase-d-complete` baseline, Python virtual environment, Docker Desktop and the local Phase C/D data. It does not require a Companies House key. It starts an isolated Compose project `uk-charity-phase-e-<attempt>` with API bound to loopback port 18000 by default. Phase D is not stopped. The separate database is retained and containers are stopped after the experiment. Never delete Phase C or D volumes.

Run the supplied PowerShell installer with `-Push`. Stages are Apply, Benchmark and Finalize. If the benchmark fails, inspect the exact error and the private `phase-e/<attempt>/partial.json`; a new attempt uses a new project and volume. Completed reports are reused. Failed experiments are not resumed mid-run, to avoid conflating measurements. No thresholds are tuned. Private inputs and Locust CSV files remain outside the repository.

The workload measures five 30-second API runs, worker scaling at 1/2/4 replicas, a sanitized PostgreSQL query plan, development-only blocking comparison, worker and DB interruption, and deliberate invalid JSON dead-lettering. Integrity and exact prediction parity are required for every successful reconciliation run. Resource samples are best effort. The existing 85% coverage gate remains. This is a local experiment, not a production SLO or statistically robust capacity estimate.
