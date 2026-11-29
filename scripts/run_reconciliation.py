"""Create durable runs, republish unfinished jobs, or inspect aggregate state."""
import argparse
import csv
import json
from pathlib import Path

from src.db import engine, init_db
from src.matching import Record
from src.queue import client, queue_url
from src.ranking import ALGORITHM, Policy
from src.reconcile import audit, create_run, publish_pending, replace_companies
from sqlalchemy import text


def read_records(path):
    with open(path, encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if set(reader.fieldnames or []) != {'id','name','address','postcode'}:
            raise ValueError('Expected exactly the four canonical matching fields')
        rows = []
        for row in reader:
            if None in row or any(v is None for v in row.values()):
                raise ValueError('Malformed canonical CSV row')
            rows.append(Record.model_validate(row))
        return rows


def main():
    p = argparse.ArgumentParser()
    sub = p.add_subparsers(dest='action', required=True)
    new = sub.add_parser('start')
    new.add_argument('companies'); new.add_argument('queries'); new.add_argument('--policy', type=Path)
    replay = sub.add_parser('replay'); replay.add_argument('--run', type=int)
    sub.add_parser('audit')
    sub.add_parser('export')
    args = p.parse_args(); init_db()
    if args.action == 'export':
        with engine.connect() as conn:
            rows = [dict(r) for r in conn.execute(text('SELECT fsa_id,company_id,score,status FROM matches ORDER BY fsa_id,company_id')).mappings()]
        print(json.dumps(rows)); return
    if args.action == 'audit':
        with engine.connect() as conn:
            report = audit(conn)
        report['ledger_jobs'] = report.pop('jobs')
        sqs = client()
        for name in ('jobs','dead'):
            url = sqs.get_queue_url(QueueName=name)['QueueUrl']
            report['jobs_queue' if name == 'jobs' else name] = sqs.get_queue_attributes(QueueUrl=url, AttributeNames=['ApproximateNumberOfMessages','ApproximateNumberOfMessagesNotVisible','ApproximateNumberOfMessagesDelayed'])['Attributes']
        print(json.dumps(report, indent=2)); return
    run = args.run if args.action == 'replay' else None
    if args.action == 'start':
        records = read_records(args.queries)
        companies = read_records(args.companies)
        policy = Policy()
        if args.policy:
            config = json.loads(args.policy.read_text(encoding='utf-8-sig'))
            policy = Policy(**config['policy'])
            if config['algorithm'] != ALGORITHM or config['policy_fingerprint'] != policy.fingerprint():
                raise ValueError('Frozen policy is invalid')
        with engine.begin() as conn:
            revision = replace_companies(conn, companies)
            run = create_run(conn, records, policy)
        print(json.dumps({'run_id':run,'companies_accepted':len(companies),'revision':revision,'jobs':len(records),'policy':policy.fingerprint()}), flush=True)
    sqs = client()
    with engine.connect() as conn:
        result = publish_pending(conn, sqs, queue_url(sqs), run)
    print(json.dumps(result, indent=2))
    if result['failed']:
        raise SystemExit('Partial send; use replay to recover pending jobs')


if __name__ == '__main__':
    main()
