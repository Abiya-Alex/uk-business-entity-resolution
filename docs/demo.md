# Demonstration guide

Use the fictional bundled fixtures only. Record a short local demo without displaying credentials, real records, account identifiers or private diagnostics.

1. Start a fresh local stack using the README quick start. Show `docker compose ps` and the API documentation at http://localhost:8000/docs.
2. Call `/health` and use the Swagger interface for `/business` with the demo name ABC and postcode TN9 1AB. Explain that results are candidate links.
3. For versioned reconciliation use the documented commands in [reconciliation guide](matching-and-reconciliation.md), not the legacy ingestion path. Show a job audit and explain replay, ranking and history.
4. Show `/metrics` and the local Grafana dashboard. Discuss the measured 50-user and 100-user latency trade-off.
5. Open the committed [AWS report](cloud-verification.md) and explain the three synthetic jobs, real SQS redrive and verified cleanup. Do not redeploy to record a video.

Suggested recording duration: 3–4 minutes. No video is included; record and review your own demonstration before publishing.
