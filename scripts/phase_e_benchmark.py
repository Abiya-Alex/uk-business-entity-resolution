"""Isolated, reproducible local performance experiments; aggregate output only."""
import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import platform
import secrets
import statistics
import subprocess
import sys
import threading
import time
import urllib.request

from scripts.phase_d_live import canonical_predictions, expected_predictions, read_records


def command(*args):
    return subprocess.check_output(args, encoding='utf-8', errors='replace').strip()


def save(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=2)+'\n', encoding='utf-8')
    tmp.replace(path)


def digest(rows):
    return hashlib.sha256(json.dumps(rows, sort_keys=True).encode()).hexdigest()


def wait(fn, timeout=180):
    deadline = time.monotonic()+timeout
    last = None
    while time.monotonic() < deadline:
        try:
            result = fn()
            if result:
                return result
        except (OSError, subprocess.CalledProcessError, ValueError) as exc:
            last = exc
        time.sleep(1)
    raise RuntimeError('Readiness/acceptance timeout') from last


def summarize(samples):
    return {key: {'median': statistics.median(values), 'max': max(values)}
            for key, values in samples.items() if values}


class Experiment:
    def __init__(self, root, data, output, project, port):
        if not project.startswith('uk-charity-phase-e-'):
            raise ValueError('Dedicated Phase E project required')
        self.root, self.data, self.output = root, data, output
        self.project, self.port = project, port
        self.compose = output/'compose.json'
        self.config = json.loads((data/'phase-d/policy.json').read_text(encoding='utf-8-sig'))
        self.fresh = data/'phase-d/fresh'
        from scripts.evaluate_charity import fingerprint
        frozen = json.loads((data/'phase-d/evaluation.json').read_text(encoding='utf-8-sig'))
        if frozen['fresh_fingerprint'] != fingerprint(self.fresh) or self.config['phase_c_input_fingerprint'] != fingerprint(data/'processed/full'):
            raise ValueError('Frozen input fingerprints differ')
        if frozen['policy_fingerprint'] != self.config['policy_fingerprint'] or frozen['config_sha256'] != hashlib.sha256((data/'phase-d/policy.json').read_bytes()).hexdigest():
            raise ValueError('Frozen policy differs')
        self.expected = expected_predictions(self.fresh, self.config)
        self.n = len(read_records(self.fresh/'charities.csv'))
        self.pool = len(read_records(self.fresh/'companies.csv'))
        self.token = secrets.token_urlsafe(32)
        os.environ['PHASE_E_REVIEW_TOKEN'] = self.token
        env = {'DATABASE_URL': 'postgresql+psycopg://app:localdev@db:5432/business', 'SQS_ENDPOINT': 'http://queue:9324'}
        build = {'context': str(root), 'dockerfile': 'Dockerfile'}
        depends = {'db': {'condition': 'service_healthy'}, 'queue': {'condition': 'service_started'}}
        save(self.compose, {'services': {
            'db': {'image': 'postgres:16', 'environment': {'POSTGRES_USER':'app','POSTGRES_PASSWORD':'localdev','POSTGRES_DB':'business'}, 'volumes':['dbdata:/var/lib/postgresql/data'], 'healthcheck':{'test':['CMD-SHELL','pg_isready -U app -d business'],'interval':'2s','timeout':'3s','retries':40}},
            'queue': {'image':'softwaremill/elasticmq-native:1.6.12','volumes':[str(root/'infra/elasticmq.conf')+':/opt/elasticmq.conf:ro']},
            'api': {'build':build,'environment':{**env,'REVIEW_API_TOKEN':'${PHASE_E_REVIEW_TOKEN:?required}'},'ports':[f'127.0.0.1:{port}:8000'],'depends_on':depends},
            'worker': {'build':build,'environment':env,'command':['python','-m','src.worker'],'restart':'on-failure','depends_on':depends}},'volumes':{'dbdata':{}}})

    def dc(self, *args):
        return command('docker','compose','-f',str(self.compose),'-p',self.project,*args)

    def cli(self, *args):
        return self.dc('exec','-T','api','python','-m','scripts.run_reconciliation',*args)

    def audit(self):
        return json.loads(self.cli('audit'))

    def health(self):
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f'http://127.0.0.1:{self.port}/health',timeout=5) as response:
            return response.status == 200

    def setup(self):
        self.dc('up','-d','--build','--scale','worker=0')
        wait(self.health)
        wait(self.audit)
        self.dc('exec','-T','api','mkdir','-p','/app/data/phase-e')
        for path in (self.fresh/'companies.csv',self.fresh/'charities.csv',self.data/'phase-d/policy.json'):
            self.dc('cp',str(path),'api:/app/data/phase-e/'+path.name)
        if self.audit()['runs']:
            raise RuntimeError('Experiment project already contains runs; choose a new attempt name')

    def start(self):
        result = self.cli('start','/app/data/phase-e/companies.csv','/app/data/phase-e/charities.csv','--policy','/app/data/phase-e/policy.json')
        return json.loads(result.splitlines()[0])['run_id']

    def drain(self, run, expected_dead=0):
        def ready():
            report = self.audit()
            if report['ledger_jobs'] != {'complete':run*self.n}:
                return None
            if any(int(v) for v in report['jobs_queue'].values()):
                return None
            if int(report['dead']['ApproximateNumberOfMessages']) != expected_dead:
                return None
            if report['multiple_auto_queries'] or report['quarantine'] or report['history_snapshots'] != run*self.n:
                raise RuntimeError('Integrity invariant failed')
            actual = canonical_predictions(json.loads(self.cli('export')))
            if actual != self.expected:
                raise RuntimeError('Offline/live parity failed')
            return report
        return wait(ready,900)

    def monitor(self, fn):
        stop = threading.Event()
        samples = {}
        def sample():
            while not stop.is_set():
                try:
                    ids = self.dc('ps','-q').splitlines()
                    if ids:
                        rows = command('docker','stats','--no-stream','--format','{{json .}}',*ids)
                        for line in rows.splitlines():
                            row = json.loads(line)
                            name = row['Name'].removeprefix(self.project+'-')
                            samples.setdefault(name+' CPU %',[]).append(float(row['CPUPerc'].rstrip('%')))
                            samples.setdefault(name+' memory %',[]).append(float(row['MemPerc'].rstrip('%')))
                except (subprocess.CalledProcessError, ValueError, KeyError):
                    pass
                stop.wait(2)
        thread = threading.Thread(target=sample,daemon=True)
        thread.start()
        try:
            result = fn()
        finally:
            stop.set()
            thread.join(timeout=15)
        return result, summarize(samples)

    def workers(self, count):
        self.dc('up','-d','--scale',f'worker={count}')
        wait(lambda: len(self.dc('ps','-q','worker').splitlines())==count)

    def speed(self, count):
        self.workers(0)
        run = self.start()
        def execute():
            start = time.monotonic()
            self.workers(count)
            self.drain(run)
            return time.monotonic()-start
        elapsed, resources = self.monitor(execute)
        return {'workers':count,'jobs':self.n,'seconds_including_worker_start_and_poll':elapsed,'jobs_per_second':self.n/elapsed,'resources':resources}

    def failure(self, kind):
        self.workers(0)
        run = self.start()
        # Observe a pending workload after starting the consumer.
        self.workers(1)
        # Observe actual in-flight messages, not merely a running container.
        before = wait(lambda: (r if int(r['jobs_queue']['ApproximateNumberOfMessagesNotVisible'])>0 and r['ledger_jobs'].get('pending',0)>0 else None) if (r:=self.audit()) else None,60)
        start = time.monotonic()
        if kind == 'worker':
            self.dc('kill','-s','SIGKILL','worker')
            self.workers(1)
        else:
            self.dc('stop','-t','0','db')
            time.sleep(5)
            self.dc('start','db')
            wait(lambda: self.dc('exec','-T','db','pg_isready','-U','app','-d','business'))
            self.workers(1)
        wait(self.audit)
        self.cli('replay','--run',str(run))
        after = self.drain(run)
        return {'fault':kind,'pending_before':before['ledger_jobs'].get('pending',0),'inflight_before':int(before['jobs_queue']['ApproximateNumberOfMessagesNotVisible']),'recovery_seconds_including_poll':time.monotonic()-start,'completed_total':after['ledger_jobs']['complete'],'parity':True}

    def poison(self):
        self.workers(1)
        self.dc('exec','-T','api','python','-c',"from src.queue import client,queue_url; s=client(); s.send_message(QueueUrl=queue_url(s),MessageBody='phase-e-invalid-json')")
        baseline = self.audit()['ledger_jobs']
        result = wait(lambda: r if (r:=self.audit()) and int(r['dead']['ApproximateNumberOfMessages'])==1 and not any(int(v) for v in r['jobs_queue'].values()) else None,300)
        if result['ledger_jobs'] != baseline:
            raise RuntimeError('Poison message changed durable ledger')
        return {'dead_letter_messages':int(result['dead']['ApproximateNumberOfMessages']),'ledger_unchanged':result['ledger_jobs'],'retry_limit_configured':3}

    def load(self, users):
        prefix = self.output/f'load-{users}'
        env = os.environ.copy()
        env['NO_PROXY'] = '127.0.0.1,localhost'
        env['no_proxy'] = env['NO_PROXY']
        env['PHASE_E_QUERY_FILE'] = str(self.fresh/'charities.csv')
        def execute():
            subprocess.run([sys.executable,'-m','locust','-f',str(self.root/'scripts/phase_e_locust.py'),'--headless','-u',str(users),'-r',str(min(users,10)),'-t','30s','--host',f'http://127.0.0.1:{self.port}','--csv',str(prefix),'--exit-code-on-error','0'],env=env,check=True)
            with Path(str(prefix)+'_stats.csv').open(encoding='utf-8-sig',newline='') as f:
                rows = list(csv.DictReader(f))
            return {k: row[k] for row in rows if row['Name']=='Aggregated' for k in ('Request Count','Failure Count','Requests/s','50%','95%','99%')}
        result, resources = self.monitor(execute)
        if int(result['Request Count']) <= 0:
            raise RuntimeError('Load test issued no requests')
        return {'users':users,'stats':result,'resources':resources}

    def query_plan(self):
        # Use a real query with parameters without exporting names or addresses.
        code = '''import json
from sqlalchemy import text
from src.db import engine
with engine.connect() as c:
 row=c.execute(text("SELECT postcode, normalized_name FROM matches WHERE status='auto_match' LIMIT 1")).one()
 plan=c.execute(text("EXPLAIN (ANALYZE, BUFFERS, FORMAT JSON) SELECT fsa_id,company_id,name,postcode,score,status FROM matches WHERE postcode=:p AND normalized_name LIKE :n ESCAPE '!' AND status IN ('auto_match','approved') ORDER BY score DESC,fsa_id,company_id LIMIT 50 OFFSET 0"),{'p':row[0],'n':row[1].replace('!','!!').replace('%','!%').replace('_','!_')+'%'}).scalar_one()
 def nodes(p):
  return [{'node':p['Node Type'],'index':p.get('Index Name'),'actual_rows':p.get('Actual Rows'),'shared_hit_blocks':p.get('Shared Hit Blocks'),'shared_read_blocks':p.get('Shared Read Blocks')}]+[x for child in p.get('Plans',[]) for x in nodes(child)]
 print(json.dumps({'planning_ms':plan[0]['Planning Time'],'execution_ms':plan[0]['Execution Time'],'nodes':nodes(plan[0]['Plan'])}))'''
        return json.loads(self.dc('exec','-T','api','python','-c',code))


def blocking_comparison(data, config):
    from scripts.evaluate_charity import load
    from src.matching import CandidateIndex
    from src.ranking import RankedIndex, Policy, rank
    queries, _, companies, truth = load(data/'processed/full')
    policy = Policy(**config['policy'])
    reports = []
    for label, factory in [('legacy', CandidateIndex), ('expanded', RankedIndex)]:
        timings = []
        for _ in range(3):
            start = time.perf_counter()
            index = factory(companies)
            pairs = hits = correct = false = 0
            for q in queries:
                candidates = index.candidates(q)
                pairs += len(candidates)
                hits += any(c.id == truth[q.id] for c in candidates)
                for m in rank(q, candidates, policy):
                    if m.status == 'auto_match':
                        correct += m.record.id == truth[q.id]
                        false += m.record.id != truth[q.id]
            timings.append(time.perf_counter()-start)
        reports.append({'blocking':label,'queries':len(queries),'candidate_pairs':pairs,'reference_hits':hits,'blocking_recall':hits/len(queries),'correct_auto':correct,'incorrect_auto':false,'median_seconds_including_index_and_ranking':statistics.median(timings),'trial_seconds':timings})
    return reports


def main():
    p = argparse.ArgumentParser()
    p.add_argument('data',type=Path); p.add_argument('output',type=Path)
    p.add_argument('--attempt',default='01'); p.add_argument('--port',type=int,default=18000)
    a = p.parse_args()
    a.output.mkdir(parents=True,exist_ok=True)
    final = a.output/'report.json'
    if final.exists():
        print('Existing benchmark evidence preserved.'); return
    e = Experiment(Path.cwd(),a.data,a.output,'uk-charity-phase-e-'+a.attempt,a.port)
    report = {'environment':{'platform':platform.platform(),'python':platform.python_version(),'docker':command('docker','version','--format','{{.Server.Version}}'),'baseline':command('git','rev-parse','phase-d-complete^{}')},'queries':e.n,'candidate_pool':e.pool,'prediction_digest':digest(e.expected)}
    def checkpoint():
        save(a.output/'partial.json',report)
    try:
        report['development_blocking'] = blocking_comparison(a.data, e.config); checkpoint()
        e.setup()
        report['worker_scaling'] = []
        for n in (1,2,4):
            report['worker_scaling'].append(e.speed(n)); checkpoint()
        report['api_load'] = []
        for n in (1,10,25,50,100):
            report['api_load'].append(e.load(n)); checkpoint()
        report['query_plan'] = e.query_plan(); checkpoint()
        report['faults'] = []
        for kind in ('worker','database'):
            report['faults'].append(e.failure(kind)); checkpoint()
        report['poison_message'] = e.poison(); checkpoint()
        report['limitations'] = ['One trial per load and worker level; local hardware only; timings include orchestration and polling.','HTTP load includes ramp-up and rate limiting; failures are reported, not hidden.','Database interruption is process/container loss, not disk loss. Fault injection observes in-flight messages before issuing the fault, not exact transaction timing.','DLQ experiment leaves one deliberate poison message in isolated infrastructure.','CPU and memory percentages are sampled Docker metrics, not host-wide utilization.']
        save(final,report)
    finally:
        # Stop only this experiment; preserve its database and logs.
        e.dc('stop')


if __name__=='__main__':
    main()
