# What this service does

Finding a company by name sounds simple until two databases describe the same organisation differently. One might include a legal suffix, another might abbreviate the street name, and an address may be missing altogether. A similar name can also belong to a completely different business.

The service narrows down possible matches, compares the available details and ranks the results. It can suggest an automatic link when the evidence is strong enough, or leave uncertain cases for review. PostgreSQL keeps a history of reconciliation decisions, while queue-based workers process jobs asynchronously.

## The data behind the project

The working example connects entries from the Charity Commission for England and Wales with Companies House records. The evaluation uses a seeded sample of charities with official company references and a controlled candidate pool containing reference companies and same-postcode distractors. Company numbers are reserved for evaluation, rather than supplied to the matching algorithm.

This makes the experiment reproducible but does not establish nationwide search accuracy. The architecture can be adapted to other datasets; the matching rules would need to be tested again.

## What I wanted to investigate

- How much unnecessary comparison can candidate blocking eliminate?
- When should a matching service abstain rather than choose a weak result?
- How can a worker recover after an interruption without creating duplicate reconciliation results?
- How does local API performance change as concurrent demand increases?

## Where the service stops

The output is a suggested link, not legal identity certification. The local stack supports development and reproducible experiments. A temporary AWS deployment verified EC2 and SQS integration; it was removed afterwards. The public website is an interactive replay of fictional examples, not a hosted backend or a real-time lookup service. Production availability, independent nationwide accuracy and cloud-scale performance have not been established.
