"""Automate local Compose recovery, replay and offline/live parity checks.

The queue is deliberately restarted only in a separate Phase D project.
Raw inputs and private exports are never copied into Git.
"""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
import urllib.error
import urllib.request

from src.matching import Record
from src.ranking import Policy, RankedIndex, rank


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def save(path, value):
    tmp=path.with_suffix(path.suffix+'.tmp')
    tmp.write_text(json.dumps(value, indent=2)+'\n',encoding='utf-8')
    tmp.replace(path)


def read_records(path):
    with path.open(encoding='utf-8-sig',newline='') as f:
        return [Record.model_validate(r) for r in csv.DictReader(f)]


def queue_empty(report):
    return all(int(v)==0 for k in ('jobs_queue','dead') for v in report[k].values())


def canonical_predictions(rows):
    return sorted((r['fsa_id'],r['company_id'],round(float(r['score']),2),r['status']) for r in rows)


def digest(rows):
    return hashlib.sha256(json.dumps(rows,ensure_ascii=True,separators=(',',':')).encode()).hexdigest()


def expected_predictions(fresh, config):
    candidates=RankedIndex(read_records(fresh/'companies.csv'))
    queries=read_records(fresh/'charities.csv')
    policy=Policy(**config['policy'])
    return sorted((q.id,m.record.id,m.score,m.status) for q in queries for m in rank(q,candidates.candidates(q),policy))


class Compose:
    def __init__(self, project):
        if not project.startswith('uk-charity-phase-d'):
            raise ValueError('Refuse to run recovery outside a dedicated Phase D project')
        self.project=project

    def run(self,*args,capture=False):
        command=['docker','compose','-p',self.project,*args]
        if capture:
            return subprocess.check_output(command,text=True,encoding='utf-8')
        subprocess.run(command,check=True)
        return ''

    def cli(self,*args,capture=False):
        return self.run('exec','-T','api','python','-m','scripts.run_reconciliation',*args,capture=capture)

    def audit(self):
        report=json.loads(self.cli('audit',capture=True))
        # CLI keeps durable status counts in ledger_jobs, queue stats separately.
        return report


def retry(fn, timeout=120):
    end=time.monotonic()+timeout
    last=None
    while time.monotonic()<end:
        try:
            return fn()
        except (subprocess.CalledProcessError, urllib.error.URLError, json.JSONDecodeError) as exc:
            last=exc
            time.sleep(3)
    raise RuntimeError('Service did not become ready') from last


def http_status(path, token=None):
    headers={'Authorization':'Bearer '+token} if token is not None else {}
    request=urllib.request.Request('http://127.0.0.1:8000'+path,headers=headers)
    try:
        with urllib.request.urlopen(request,timeout=10) as response:
            return response.status,response.read()
    except urllib.error.HTTPError as exc:
        return exc.code,b''


def check_http(token):
    result={}
    for label,path,credential,expected in (
        ('health','/health',None,200),('anonymous_review','/review',None,401),
        ('incorrect_token','/review','not-the-token',401),('authorized_review','/review?limit=1',token,200),
        ('invalid_page','/review?limit=101',token,422),('metrics','/metrics',None,200)):
        status,body=retry(lambda:http_status(path,credential))
        if status!=expected: raise RuntimeError(f'HTTP acceptance failed: {label} got {status}, expected {expected}')
        if label=='metrics' and b'business_reconciliation_jobs' not in body:
            raise RuntimeError('Missing ledger metrics')
        result[label]=status
    return result


def verify_runs(report, n, pool, fingerprint, total_runs):
    if report['runs']!=total_runs or report['companies']!=pool:
        raise RuntimeError('Unexpected database snapshot or run count')
    if report['ledger_jobs']!={'complete':n*total_runs}:
        raise RuntimeError('Non-complete ledger jobs remain')
    if report['multiple_auto_queries'] or report['quarantine']:
        raise RuntimeError('Unexpected ambiguous automatic output or quarantine')
    if report['history_snapshots']!=n*total_runs:
        raise RuntimeError('Missing versioned history snapshots')
    if any(r['fingerprint']!=fingerprint or r['jobs']!=n or r['status']!='complete' for r in report['run_details']):
        raise RuntimeError('Unexpected run configuration or job count')
    if len({r['revision'] for r in report['run_details']})!=1:
        raise RuntimeError('Identical inputs changed company revision')
    if not queue_empty(report):
        raise RuntimeError('Queue or dead-letter queue not empty')


def drain(compose, n, pool, fingerprint, runs, timeout=900):
    end=time.monotonic()+timeout
    last=None
    while time.monotonic()<end:
        report=retry(compose.audit)
        counts=report['ledger_jobs']
        if any(status not in ('pending','complete') for status in counts):
            raise RuntimeError('Unexpected terminal reconciliation status: '+str(counts))
        if any(int(v)>0 for v in report['dead'].values()):
            raise RuntimeError('Dead-letter messages detected; inspect worker logs')
        summary=(counts.get('complete',0),counts.get('pending',0),report['jobs_queue'])
        if summary!=last:
            print('Ledger:',summary,flush=True); last=summary
        if counts.get('complete',0)==n*runs and queue_empty(report):
            verify_runs(report,n,pool,fingerprint,runs)
            return report
        time.sleep(5)
    raise RuntimeError('Pipeline drain timed out; inspect logs and resume')


def run(fresh, config_path, output, project):
    config=read_json(config_path); fingerprint=config['policy_fingerprint']
    n=len(read_records(fresh/'charities.csv')); pool=len(read_records(fresh/'companies.csv'))
    expected=expected_predictions(fresh,config)
    state_path=output/'live-state.json'; final_path=output/'live-report.json'
    output.mkdir(parents=True,exist_ok=True)
    signature={'project':project,'policy':fingerprint,'queries':n,'pool':pool,'expected_digest':digest(expected)}
    if final_path.exists():
        previous=read_json(final_path)
        if previous['signature']!=signature: raise ValueError('Existing live evidence has different inputs')
        print('Live report already complete; preserving it.'); return
    state=read_json(state_path) if state_path.exists() else {'signature':signature}
    if state['signature']!=signature: raise ValueError('Existing live state has different inputs')
    save(state_path,state)
    compose=Compose(project)
    # A fresh local token is supplied only via environment; no output or Git file.
    token=os.getenv('REVIEW_API_TOKEN') or secrets.token_urlsafe(32)
    os.environ['REVIEW_API_TOKEN']=token
    subprocess.run(['docker','compose','-p','uk-charity-phase-c','stop'],check=True)
    compose.run('up','--build','-d','--scale','worker=0')
    retry(lambda:http_status('/health'))
    compose.run('exec','-T','api','mkdir','-p','/app/data/phase-d')
    for path,name in ((fresh/'companies.csv','companies.csv'),(fresh/'charities.csv','charities.csv'),(config_path,'policy.json')):
        compose.run('cp',str(path),'api:/app/data/phase-d/'+name)
    start_args=('start','/app/data/phase-d/companies.csv','/app/data/phase-d/charities.csv','--policy','/app/data/phase-d/policy.json')
    report=retry(compose.audit)
    if report['runs']>2 or (report['runs']==0 and (report['companies'] or report['matches'])):
        raise RuntimeError('Not an empty or resumable Phase D database; use a new dedicated project')
    if report['runs']==0:
        compose.cli(*start_args)
        report=retry(compose.audit)
    recovery_just_run=False
    if not state.get('recovery_verified'):
        if report['runs']!=1 or report['ledger_jobs']!={'pending':n}:
            raise RuntimeError('Cannot establish controlled restart experiment from current state')
        state['before_queue_restart']=report
        save(state_path,state)
        compose.run('restart','queue')
        state['after_queue_restart']=retry(compose.audit)
        # Publish twice while workers are stopped to exercise at-least-once delivery.
        compose.cli('replay','--run','1')
        compose.cli('replay','--run','1')
        state['after_duplicate_replay']=retry(compose.audit)
        state['recovery_verified']=True
        recovery_just_run=True
        save(state_path,state)
    compose.run('up','-d','--scale','worker=2')
    report=retry(compose.audit)
    started_second=False
    if report['runs']==1:
        if report['ledger_jobs'].get('pending',0) and not recovery_just_run: compose.cli('replay','--run','1')
        first=drain(compose,n,pool,fingerprint,1)
        actual=canonical_predictions(json.loads(compose.cli('export',capture=True)))
        if actual!=expected: raise RuntimeError('First live run differs from offline rankings')
        state['first_run']=first; state['first_digest']=digest(actual); save(state_path,state)
        compose.cli(*start_args)
        started_second=True
    elif 'first_run' not in state:
        raise RuntimeError('Missing first-run evidence; cannot verify parity of rerun')
    # A crashed publisher can leave pending ledger rows; republish safely.
    report=retry(compose.audit)
    if report['ledger_jobs'].get('pending',0) and not started_second: compose.cli('replay','--run','2')
    second=drain(compose,n,pool,fingerprint,2)
    actual=canonical_predictions(json.loads(compose.cli('export',capture=True)))
    if actual!=expected or digest(actual)!=state['first_digest']:
        raise RuntimeError('Rerun changed predictions or disagrees with offline ranking')
    workers=compose.run('ps','-q','worker',capture=True).splitlines()
    if len(workers)!=2: raise RuntimeError('Expected two running worker containers')
    http=check_http(token)
    result={'signature':signature,'queue_restart':{'before':state['before_queue_restart']['jobs_queue'],'after':state['after_queue_restart']['jobs_queue'],'after_duplicate_replay':state['after_duplicate_replay']['jobs_queue'],'durable_pending_after_restart':state['after_queue_restart']['ledger_jobs'].get('pending',0)},'first_run':state['first_run'],'second_run':second,'offline_live_exact_parity':True,'identical_rerun_predictions':True,'worker_replicas_running':len(workers),'http_checks':http,'limitations':'Local ElasticMQ restart, operator-triggered ledger replay; not an AWS durability or load test. Replica count does not establish equal work distribution.'}
    save(final_path,result)
    print(json.dumps(result,indent=2))


def main():
    p=argparse.ArgumentParser(); p.add_argument('fresh',type=Path); p.add_argument('config',type=Path); p.add_argument('output',type=Path); p.add_argument('--project',default='uk-charity-phase-d'); a=p.parse_args()
    run(a.fresh,a.config,a.output,a.project)

if __name__=='__main__': main()
