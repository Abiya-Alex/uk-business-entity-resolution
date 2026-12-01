# Limitations and next steps

- The evaluation uses a reference-seeded candidate pool and official registration identifiers, not independent nationwide search or manually adjudicated identity truth. The fresh holdout comes from the same snapshot, not a later time period.
- Similarity scores are heuristics, not calibrated probabilities. Observed zero incorrect automatic links does not imply zero population risk. Blocking can exclude true candidates.
- Performance measurements are short local trials, not capacity limits or an SLA. Worker scaling is not necessarily linear. The local fault experiments use explicit replay and do not cover disk loss.
- The cloud experiment uses three synthetic queries and approximate SQS counters; no production cloud throughput, multi-AZ availability or disaster recovery was tested.
- Review authentication is a shared token; production identity, authorization, secret rotation, monitoring, backup restoration and representative temporal evaluation are future work.
- Billing settlement was not verified in the cloud report. The deployment is not a continuously hosted service.
