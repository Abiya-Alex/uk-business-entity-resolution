# Ranked reconciliation — ranked matching and durable reconciliation

- Implementation commit: `d22b29766bdb951ae8d6c7f3b814bb13dcba92d5`
- Environment: Windows-11-10.0.26200-SP0; Python 3.12.10
- Hardware: 11th Gen Intel(R) Core(TM) i5-1135G7 @ 2.40GHz; 15.7 GB RAM
- Algorithm: `ranked-v1`; policy fingerprint `fc1c27c8c9cb56535a63e226299a23ff8481758b42c30d61c740d89639ca0296`
- Frozen policy: `{"auto": 80, "margin": 3, "min_name": 85, "review": 65}`
- Development queries: 3000; development precision target: 97.00%; met: True
- Fresh held-out queries: 1000; candidate pool: 2362
- Retrieved reference companies: 995; unavailable: 5; distractors: 1367
- Fresh reference or query identity overlap with Phase C: 0; shared candidate IDs: 38

## Same fresh dataset: matching quality

| Method | Precision | Recall | F1 | TP | FP | FN |
|---|---:|---:|---:|---:|---:|---:|
| Phase C threshold 90 (multiple pairs possible) | 99.53% | 63.50% | 77.53% | 635 | 3 | 365 |
| Phase C threshold 65 (multiple pairs possible) | 92.63% | 95.50% | 94.04% | 955 | 76 | 45 |
| Phase D ranked (at most one automatic link) | 100.00% | 79.50% | 88.58% | 795 | 0 | 205 |
| Phase D synthetic corruption (separate) | 100.00% | 66.70% | 80.02% | 667 | 0 | 333 |

- Automatic-link coverage: 795/1000 (79.50%).
- Queries with at least one review candidate (may also have an automatic link): 211.
- Reference present among auto or review candidates: 960/1000.
- Blocking recall: 99.30%; candidate comparisons: 34100; reduction: 98.56%.
- Phase C blocking recall on same queries: 99.30%.
- 95% query-bootstrap intervals: `{"precision": [1.0, 1.0], "recall": [0.769, 0.821], "f1": [0.8694177501413227, 0.9017023613399231]}`.

## Local recovery and reconciliation

- Queue attributes before restart: `{"ApproximateNumberOfMessages": "1000", "ApproximateNumberOfMessagesNotVisible": "0", "ApproximateNumberOfMessagesDelayed": "0"}`.
- Queue attributes after restart: `{"ApproximateNumberOfMessages": "0", "ApproximateNumberOfMessagesNotVisible": "0", "ApproximateNumberOfMessagesDelayed": "0"}`.
- Durable pending jobs after restart: 1000.
- Queue attributes after deliberate duplicate replay: `{"ApproximateNumberOfMessages": "2000", "ApproximateNumberOfMessagesNotVisible": "0", "ApproximateNumberOfMessagesDelayed": "0"}`.
- Completed ledger jobs across two runs: 2000; history snapshots: 2000.
- Current automatic matches: 795; review matches: 242; multiple-auto queries: 0.
- Running worker replicas: 2; exact offline/live prediction parity: True; identical rerun: True.
- Final job queue: `{"ApproximateNumberOfMessages": "0", "ApproximateNumberOfMessagesNotVisible": "0", "ApproximateNumberOfMessagesDelayed": "0"}`; dead-letter queue: `{"ApproximateNumberOfMessages": "0", "ApproximateNumberOfMessagesNotVisible": "0", "ApproximateNumberOfMessagesDelayed": "0"}`.
- HTTP acceptance checks: `{"health": 200, "anonymous_review": 401, "incorrect_token": 401, "authorized_review": 200, "invalid_page": 422, "metrics": 200}`.

## Limitations

Controlled pool; linked charities only; distractor pools may overlap; one reference per query; thresholds selected on Phase C development only; precision target not guaranteed on holdout. Scores are not probabilities.
Local ElasticMQ restart, operator-triggered ledger replay; not an AWS durability or load test. Replica count does not establish equal work distribution.
The ranked policy trades automatic-link coverage for conservative decisions. The precision target is a development objective, not a guarantee. The fresh sample is drawn from the same charity snapshot; temporal and nationwide generalization are not established. The candidate pool is reference-seeded. Review candidates were not manually adjudicated. The shared local review token is not production identity management. The recovery workflow requires explicit replay; PostgreSQL itself was not subjected to disk or volume loss. Legacy ingestion is retained for Phase C compatibility and does not provide the ranked single-auto invariant. No paid or AWS deployment claims.

See [Phase D runbook](matching-and-reconciliation.md) and `docs/verification/phase-d-*.json` for aggregate evidence.
