# AWS verification — temporary AWS cloud verification

- Stockholm, `c7i-flex.large`, CloudFormation + SSM, real Amazon SQS.
- 3 synthetic reconciliation jobs completed; duplicate publication attempted; offline/live parity verified.
- One poison message reached DLQ; business state unchanged.
- HTTP checks: `{"health": 200, "anonymous_review": 401, "authorized_review": 200, "invalid_page": 422, "metrics": 200}`.
- Stack deletion and selected resource checks passed. Final billing is separate and can lag.

Three bundled synthetic queries; approximate SQS queue counters; no cloud load or production availability claims.

Reproduce using `infra/phase-f/START_HERE.md`. The deployment is ephemeral; no public application endpoint or production SLA is claimed.
