**Updated workflow: follow RUN_ALL.md first. The Local stage must pass before Deploy.**

# AWS verification — temporary AWS cloud verification

## Budget and scope

Strict personal spend target £0. Use existing Moonshot Mode Free plan only; never activate advanced features, upgrade, buy a subscription or manually bypass a denied operation. AWS Free plan credits cover eligible usage while the plan remains active. The runner checks the plan programmatically (global billing API, us-east-1; all resources Stockholm), requires at least USD 5 remaining, and refuses a paid/unknown plan. The USD 2 credit target is an estimate, not a hard spending cap. Billing updates may lag. If the billing API is denied in your project-based account, stop; no deployment takes place. Do not change account plan to fix it.

One c7i-flex.large, 16 GiB encrypted gp3, temporary public IPv4 for outbound internet, zero inbound rules, no public API, two encrypted SQS queues, narrowly scoped queue role + SSM managed-node permissions. No RDS, NAT gateway, load balancer, persistent log service, or access keys. EC2 role credentials are temporary; user CLI credentials never leave laptop. SSM runs the deployment privately. Uses only the three bundled synthetic queries and companies, not your real data or Companies House API key. Phase E source is fetched from public GitHub and exact tag commit checked. A cloud-only overlay selects real AWS SQS, preserves local emulator behavior and uses unique queue names. The code is not a production deployment, and Docker/Python dependencies are not all hash-pinned.

## Run (Windows PowerShell)

Extract outside repository, e.g. `C:\AI\UK_Business_Resolution_Phase_F_Kit`. Run from the existing project terminal:

```powershell
cd C:\AI\uk-business-resolution
Set-ExecutionPolicy -Scope Process RemoteSigned
.\.venv\Scripts\Activate.ps1
$kit='C:\AI\UK_Business_Resolution_Phase_F_Kit'
Get-ChildItem $kit -Recurse -File | Unblock-File
& "$kit\Run-Phase-F.ps1" -Stage Preflight
```

Preflight is read-only. If authentication expired, run `aws login --profile uk-business-resolution --region eu-north-1` and choose Moonshot Mode. Check AWS Settings > Projects and Billing manually before launch. If preflight passes and the Free plan still shows active, run:

```powershell
& "$kit\Run-Phase-F.ps1" -Stage Deploy
```

Type `FREE-DEPLOY` only after reading the cost notice. This is the only step that creates resources. Keep terminal open until cleanup verification. Stack creation, SSM registration, installation, build, test and cleanup can fail due to account guardrails, network, capacity or software compatibility. Normal errors trigger cleanup. The guest schedules poweroff after 60 minutes, configured to terminate the instance; this is best-effort and not a guarantee or a budget cap. The stack and queues still need deletion even if the instance self-terminates. Do not rerun Deployment to fix a failure before cleanup. A forced termination, computer crash, or expired auth may prevent automated deletion.

## Emergency cleanup (always available independently)

```powershell
& "$kit\Run-Phase-F.ps1" -Stage Cleanup
```

If auth expires, sign in again and retry. Preserve `private-state.json` until cleanup succeeds; it identifies only this run's stack and account. In AWS Console, Stockholm > CloudFormation > Stacks, find the `uk-phase-f-...` stack from that journal and delete it; inspect Events if DELETE_FAILED. Verify EC2 instances terminated, EBS volumes removed, SQS queues with that exact prefix absent, and no unexpected resources. No unrelated resource should be deleted. Run Cleanup again to verify. If the create request timed out and stack not yet visible, verify console again later. No guarantee of automatic cleanup if AWS is inaccessible. Check Billing immediately and again after data settles. Do not close account until cleanup verified. You may close account afterward through AWS Settings.

## Evidence and GitHub

Only on successful cloud checks and cleanup, `phase-f-results.json` is produced. Share that aggregate file, not private logs, journal or authentication URLs. Billing final status is deliberately false until manually verified. The kit itself is static/local-tested only; no live deployment was performed by its author.

Optional publication after success:

```powershell
& "$kit\Run-Phase-F.ps1" -Stage Publish
python -m ruff check src tests scripts
python -m mypy src
python -m pytest --cov=src --cov-report=term --cov-fail-under=85
git diff --cached --check
git status
```

Publish creates a branch and stages allowlisted reproducibility files and aggregate results. It does not commit or push. Inspect staged files before commit. The cloud overlay does not change the default local application. Use `python -m unittest discover -s <kit-folder> -p test_phase_f.py` for local kit tests. These tests verify template invariants and plan refusal, not actual AWS. No live performance claims. Do not commit `private-*.json`, credentials, tokens, account IDs, or raw logs.

Official references: https://aws.amazon.com/free/free-tier-faqs/ ; https://docs.aws.amazon.com/accounts/latest/reference/supported-services-sign-up-new.html ; https://docs.aws.amazon.com/cli/latest/reference/freetier/get-account-plan-state.html
