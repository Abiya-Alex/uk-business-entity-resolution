#!/bin/bash
set -euo pipefail
umask 077
# Capture bounded local diagnostics before the controller removes the stack.
trap 'rc=$?; if [ "$rc" -ne 0 ] && [ -f /opt/phase-f/app/cloud-compose.yaml ]; then cd /opt/phase-f/app; docker compose -p uk-phase-f -f cloud-compose.yaml ps -a >&2 || true; docker compose -p uk-phase-f -f cloud-compose.yaml logs --no-color --tail=15 api db worker >&2 || true; fi' EXIT
# Install only on the disposable EC2 instance. No inbound ports or user credentials.
dnf install -y docker git >/var/log/phase-f-install.log 2>&1
systemctl start docker
mkdir -p /usr/local/lib/docker/cli-plugins
curl -fsSL --retry 2 https://github.com/docker/compose/releases/download/v2.32.4/docker-compose-linux-x86_64 -o /tmp/docker-compose-linux-x86_64
curl -fsSL --retry 2 https://github.com/docker/compose/releases/download/v2.32.4/docker-compose-linux-x86_64.sha256 -o /tmp/compose.sha256
expected=$(awk 'NR==1 {print $1}' /tmp/compose.sha256)
[[ "$expected" =~ ^[a-fA-F0-9]{64}$ ]]
echo "$expected  /tmp/docker-compose-linux-x86_64" | sha256sum -c -
install -m 0755 /tmp/docker-compose-linux-x86_64 /usr/local/lib/docker/cli-plugins/docker-compose
docker compose version
mkdir -p /opt/phase-f
cd /opt/phase-f
git clone --depth 1 --branch phase-e-complete https://github.com/Abiya-Alex/uk-business-entity-resolution.git app >/var/log/phase-f-git.log 2>&1
cd app
[[ "$(git rev-parse HEAD)" == "@COMMIT@" ]]
@WRITE_FILES@
python3 - <<'PY'
from pathlib import Path
p=Path('scripts/run_reconciliation.py'); s=p.read_text(); old="sqs.get_queue_url(QueueName=name)"; assert s.count(old)==1
s=s.replace(old,"sqs.get_queue_url(QueueName=__import__('os').getenv('SQS_JOBS_NAME' if name == 'jobs' else 'SQS_DEAD_NAME', name))")
p.write_text(s)
PY
printf 'DB_PASSWORD=%s\nREVIEW_API_TOKEN=%s\nSQS_JOBS_NAME=%s\nSQS_DEAD_NAME=%s\n' "$(openssl rand -hex 24)" "$(openssl rand -hex 32)" '@JOBS@' '@DEAD@' > .env
# Run compose using an isolated project, keep build output out of evidence.
docker compose -p uk-phase-f -f cloud-compose.yaml up -d --build db api >/var/log/phase-f-compose.log 2>&1
python3 cloud_verify.py
