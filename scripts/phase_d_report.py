"""Validate frozen evidence and publish only aggregate Phase D results."""
import argparse
import hashlib
import json
from pathlib import Path
import platform
import subprocess
import sys

from scripts.evaluate_charity import fingerprint
from scripts.evaluate_phase_d import code_fingerprint


def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))


def check_evidence(old, fresh, output):
    config=read(output/'policy.json'); evaluation=read(output/'evaluation.json'); live=read(output/'live-report.json'); fetch=read(fresh/'fetch-report.json')
    if config['phase_c_input_fingerprint']!=fingerprint(old) or config['code_fingerprint']!=code_fingerprint():
        raise ValueError('Frozen development data or implementation changed')
    if evaluation['fresh_fingerprint']!=fingerprint(fresh) or evaluation['config_sha256']!=hashlib.sha256((output/'policy.json').read_bytes()).hexdigest():
        raise ValueError('Frozen held-out inputs or policy changed')
    if evaluation['phase_c_overlap_query_or_reference']!=0 or evaluation['fresh_queries']!=fetch['requested_linked'] or evaluation['candidate_pool']!=fetch['candidate_pool']:
        raise ValueError('Data profile disagrees with evaluation')
    if not live['offline_live_exact_parity'] or not live['identical_rerun_predictions'] or live['worker_replicas_running']!=2:
        raise ValueError('Live acceptance failed')
    if live['signature']['policy']!=evaluation['policy_fingerprint'] or live['signature']['queries']!=evaluation['fresh_queries'] or live['signature']['pool']!=evaluation['candidate_pool']:
        raise ValueError('Live evidence differs from held-out dataset or policy')
    return config,evaluation,live,fetch


def run_checks():
    checks=[['-m','ruff','check','.'],['-m','mypy','src'],['-m','pytest','--cov=src','--cov-report=term-missing','--cov-fail-under=85']]
    logs=[]
    for args in checks:
        command=[sys.executable,*args]
        result=subprocess.run(command,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,encoding='utf-8',errors='replace')
        text='$ python '+' '.join(args)+'\n'+result.stdout
        print(text,flush=True); logs.append(text)
        if result.returncode: raise RuntimeError('Quality check failed: '+' '.join(args))
    return '\n'.join(logs)


def pct(v): return f'{100*v:.2f}%'


def render(config,evaluation,live,fetch,hardware):
    ranked=evaluation['ranked']; m=ranked['metrics']; n=evaluation['fresh_queries']; final=live['second_run']; stress=evaluation['synthetic_corruption_separate']; baseline=evaluation['phase_c_baselines_same_fresh_pool']
    lines=['# Phase D — ranked matching and durable reconciliation','',f"- Implementation commit: `{evaluation['code_commit']}`",f'- Environment: {platform.platform()}; Python {platform.python_version()}',f'- Hardware: {hardware}',f"- Algorithm: `{evaluation['algorithm']}`; policy fingerprint `{evaluation['policy_fingerprint']}`",f"- Frozen policy: `{json.dumps(evaluation['policy'],sort_keys=True)}`",f"- Development queries: {config['development_queries']}; development precision target: {pct(config['precision_target'])}; met: {config['target_met_on_development']}",f'- Fresh held-out queries: {n}; candidate pool: {evaluation["candidate_pool"]}',f"- Retrieved reference companies: {fetch['retrieved_linked']}; unavailable: {fetch['unavailable_or_invalid']}; distractors: {fetch['distractors']}",f"- Fresh reference or query identity overlap with Phase C: {evaluation['phase_c_overlap_query_or_reference']}; shared candidate IDs: {evaluation['candidate_id_overlap_with_phase_c']}",'', '## Same fresh dataset: matching quality','', '| Method | Precision | Recall | F1 | TP | FP | FN |','|---|---:|---:|---:|---:|---:|---:|']
    for label,v in [('Phase C threshold 90 (multiple pairs possible)',baseline['90']),('Phase C threshold 65 (multiple pairs possible)',baseline['65']),('Phase D ranked (at most one automatic link)',m),('Phase D synthetic corruption (separate)',stress['metrics'])]:
        lines.append(f"| {label} | {pct(v['precision'])} | {pct(v['recall'])} | {pct(v['f1'])} | {v['tp']} | {v['fp']} | {v['fn']} |")
    lines.extend(['',f"- Automatic-link coverage: {ranked['auto_queries']}/{n} ({pct(ranked['auto_queries']/n)}).",f"- Queries with at least one review candidate (may also have an automatic link): {ranked['review_queries']}.",f"- Reference present among auto or review candidates: {ranked['reference_in_auto_or_review']}/{n}.",f"- Blocking recall: {pct(ranked['blocking_recall_all'])}; candidate comparisons: {ranked['candidate_pairs']}; reduction: {pct(ranked['candidate_reduction'])}.",f"- Phase C blocking recall on same queries: {pct(evaluation['phase_c_blocking']['blocking_recall_all'])}.",f"- 95% query-bootstrap intervals: `{json.dumps(evaluation['bootstrap_95pct_query_intervals'])}`.",'','## Local recovery and reconciliation','',f"- Queue attributes before restart: `{json.dumps(live['queue_restart']['before'])}`.",f"- Queue attributes after restart: `{json.dumps(live['queue_restart']['after'])}`.",f"- Durable pending jobs after restart: {live['queue_restart']['durable_pending_after_restart']}.",f"- Queue attributes after deliberate duplicate replay: `{json.dumps(live['queue_restart']['after_duplicate_replay'])}`.",f"- Completed ledger jobs across two runs: {final['ledger_jobs']['complete']}; history snapshots: {final['history_snapshots']}.",f"- Current automatic matches: {final['auto_matches']}; review matches: {final['review_matches']}; multiple-auto queries: {final['multiple_auto_queries']}.",f"- Running worker replicas: {live['worker_replicas_running']}; exact offline/live prediction parity: {live['offline_live_exact_parity']}; identical rerun: {live['identical_rerun_predictions']}.",f"- Final job queue: `{json.dumps(final['jobs_queue'])}`; dead-letter queue: `{json.dumps(final['dead'])}`.",f"- HTTP acceptance checks: `{json.dumps(live['http_checks'])}`.",'','## Limitations','',evaluation['limitations'],live['limitations'],'The ranked policy trades automatic-link coverage for conservative decisions. The precision target is a development objective, not a guarantee. The fresh sample is drawn from the same charity snapshot; temporal and nationwide generalization are not established. The candidate pool is reference-seeded. Review candidates were not manually adjudicated. The shared local review token is not production identity management. The recovery workflow requires explicit replay; PostgreSQL itself was not subjected to disk or volume loss. Legacy ingestion is retained for Phase C compatibility and does not provide the ranked single-auto invariant. No paid or AWS deployment claims.','', 'See [Phase D runbook](matching-and-reconciliation.md) and `docs/verification/phase-d-*.json` for aggregate evidence.'])
    return '\n'.join(lines)+'\n'


def main():
    p=argparse.ArgumentParser(); p.add_argument('old',type=Path); p.add_argument('fresh',type=Path); p.add_argument('output',type=Path); p.add_argument('--hardware',required=True); a=p.parse_args()
    config,evaluation,live,fetch=check_evidence(a.old,a.fresh,a.output)
    logs=run_checks(); evidence=Path('docs/verification'); evidence.mkdir(parents=True,exist_ok=True)
    for name,data in [('policy',config),('evaluation',evaluation),('live',live),('fetch',fetch)]:
        (evidence/f'phase-d-{name}.json').write_text(json.dumps(data,indent=2)+'\n',encoding='utf-8')
    (evidence/'phase-d-tests.txt').write_text(logs,encoding='utf-8')
    Path('docs/reconciliation-results.md').write_text(render(config,evaluation,live,fetch,a.hardware),encoding='utf-8')
    readme=Path('README.md'); content=readme.read_text(encoding='utf-8-sig')
    start='<!-- phase-d-results:start -->'; end='<!-- phase-d-results:end -->'
    if start in content:
        if end not in content: raise ValueError('Incomplete Phase D README markers')
        left,rest=content.split(start,1); _,right=rest.split(end,1); content=left.rstrip()+'\n'+right.lstrip('\n')
    m=evaluation['ranked']['metrics']; n=evaluation['fresh_queries']; final=live['second_run']; ranked=evaluation['ranked']
    section=f'''{start}
## Phase D — ranked matching and durable reconciliation

On {n:,} fresh held-out charity queries, the ranked policy achieved {pct(m['precision'])} precision, {pct(m['recall'])} recall and {pct(m['f1'])} F1 for automatic links; automatic-link coverage was {pct(ranked['auto_queries']/n)}. The controlled candidate pool contained {evaluation['candidate_pool']:,} companies.

The local PostgreSQL-backed reconciliation ledger completed {final['ledger_jobs']['complete']:,} jobs across two runs, including queue restart and deliberate duplicate delivery. Two worker replicas were running, current multiple-auto queries were zero, and live predictions exactly matched offline rankings. The result is a local recovery experiment, not an AWS or production availability claim.

See [Phase D results](docs/reconciliation-results.md) and [runbook](docs/matching-and-reconciliation.md) for methodology, configuration, same-cohort baselines and limitations.
{end}'''
    readme.write_text(content.rstrip()+'\n\n'+section+'\n',encoding='utf-8')
    print('Phase D aggregate evidence generated. No raw data or reference labels written to repository.')

if __name__=='__main__': main()
