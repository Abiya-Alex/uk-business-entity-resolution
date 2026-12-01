"""Small deterministic synthetic cloud acceptance test, executed on EC2."""
from http.client import HTTPException
import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

COMPOSE = ['docker', 'compose', '-p', os.getenv('PHASE_F_PROJECT', 'uk-phase-f'), '-f', 'cloud-compose.yaml']
if os.getenv('PHASE_F_LOCAL') == '1':
    COMPOSE += ['-f', 'local-overlay.yaml']


def dc(*args):
    return subprocess.check_output(COMPOSE + list(args), text=True, timeout=180)


def cli(*args):
    return dc('exec', '-T', 'api', 'python', '-m', 'scripts.run_reconciliation', *args)


def audit():
    return json.loads(cli('audit'))


def wait_for(predicate, seconds=180):
    end = time.monotonic() + seconds
    last_error = None
    while time.monotonic() < end:
        try:
            result = predicate()
            if result:
                return result
        except (subprocess.CalledProcessError, urllib.error.URLError, HTTPException, OSError, json.JSONDecodeError) as exc:
            last_error = type(exc).__name__
        time.sleep(4)
    raise RuntimeError('Acceptance timeout; last retryable error: ' + str(last_error))


def http(path, token=None):
    req = urllib.request.Request(os.getenv('PHASE_F_HTTP', 'http://127.0.0.1:8000') + path, headers={'Authorization': 'Bearer ' + token} if token else {})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=8) as res:
            return res.status, res.read()
    except urllib.error.HTTPError as exc:
        return exc.code, b''


def drained(n):
    a = audit()
    if a['ledger_jobs'] != {'complete': n}:
        return None
    if any(int(v) for k in ('jobs_queue', 'dead') for v in a[k].values()):
        return None
    return a


def main():
    wait_for(lambda: http('/health')[0] == 200, 180)
    wait_for(lambda: audit(), 120)
    # Worker intentionally stopped for deterministic duplicate publish.
    cli('start', 'data/companies_demo.csv', 'data/fsa_demo.csv')
    cli('replay')
    before = audit()
    if before['ledger_jobs'] != {'pending': 3}:
        raise RuntimeError('Expected three durable pending jobs')
    dc('up', '-d', 'worker')
    first = wait_for(lambda: drained(3), 240)
    if first['history_snapshots'] != 3 or first['multiple_auto_queries'] or first['quarantine'] or first['auto_matches'] < 1:
        raise RuntimeError('Unexpected ranked reconciliation state')
    # Verify exactly the expected offline predictions using the actual app code.
    predictions = json.loads(cli('export'))
    code = """import json,csv; from src.matching import Record; from src.ranking import Policy,RankedIndex,rank; read=lambda p:[Record.model_validate(r) for r in csv.DictReader(open(p))]; idx=RankedIndex(read('data/companies_demo.csv')); print(json.dumps(sorted((q.id,m.record.id,round(float(m.score),2),m.status) for q in read('data/fsa_demo.csv') for m in rank(q,idx.candidates(q),Policy()))))"""
    expected = json.loads(dc('exec','-T','api','python','-c',code))
    actual = sorted([r['fsa_id'],r['company_id'],round(float(r['score']),2),r['status']] for r in predictions)
    if actual != expected:
        raise RuntimeError('Offline/live mismatch')
    # Send malformed JSON to the real SQS jobs queue and let redrive policy isolate it.
    poison = "from src.queue import client,queue_url; s=client(); s.send_message(QueueUrl=queue_url(s),MessageBody='not-json')"
    dc('exec','-T','api','python','-c',poison)
    def redriven():
        a = audit()
        return a if int(a['dead'].get('ApproximateNumberOfMessages','0')) == 1 and not any(int(v) for v in a['jobs_queue'].values()) else None
    final = wait_for(redriven, 300)
    if final['ledger_jobs'] != first['ledger_jobs'] or json.loads(cli('export')) != predictions:
        raise RuntimeError('Poison message altered business state')
    token = next(line.split('=',1)[1] for line in Path('.env').read_text().splitlines() if line.startswith('REVIEW_API_TOKEN='))
    checks = {label:http(path, credential)[0] for label,path,credential in [('health','/health',None),('anonymous_review','/review',None),('authorized_review','/review?limit=1',token),('invalid_page','/review?limit=101',token),('metrics','/metrics',None)]}
    if checks != {'health':200,'anonymous_review':401,'authorized_review':200,'invalid_page':422,'metrics':200}:
        raise RuntimeError('HTTP acceptance failed: '+str(checks))
    if b'business_reconciliation_jobs' not in http('/metrics')[1]:
        raise RuntimeError('Ledger metrics missing')
    result = {'synthetic_queries':3,'synthetic_companies':3,'duplicate_publish_attempted':True,'completed_jobs':first['ledger_jobs']['complete'],'auto_matches':first['auto_matches'],'review_matches':first['review_matches'],'multiple_auto_queries':first['multiple_auto_queries'],'history_snapshots':first['history_snapshots'],'offline_live_exact_parity':True,'dead_letter_visible':1,'poison_ledger_unchanged':True,'http_checks':checks,'limitations':'Three bundled synthetic queries; approximate SQS queue counters; no cloud load or production availability claims.'}
    print('PHASE_F_RESULT='+json.dumps(result,separators=(',',':')),flush=True)


if __name__ == '__main__':
    main()
