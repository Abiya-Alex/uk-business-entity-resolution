"""Tune only on Phase C development queries; evaluate on disjoint fresh identities."""
import argparse
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
import subprocess

from scripts.convert_charity import convert, write_csv, FIELDS
from scripts.evaluate_charity import read_csv, load, fingerprint, counts, metrics, interval, blocked, corrupt
from src.matching import Record
from src.ranking import ALGORITHM, Policy, RankedIndex, rank


def code_fingerprint():
    root=Path(__file__).resolve().parents[1]
    names=('src/ranking.py','src/matching.py','scripts/evaluate_phase_d.py','scripts/evaluate_charity.py')
    # Normalize CRLF for identical fingerprints on Windows and Linux.
    return {n:sha256((root/n).read_text(encoding='utf-8-sig').encode()).hexdigest() for n in names}


def prepare(source, old, fresh, limit):
    if fresh.exists() and any(fresh.iterdir()):
        raise ValueError('Fresh directory already exists; reuse it rather than overwriting')
    all_records = fresh.parent / 'private-eligible'
    profile=convert(source, all_records, 1000000, seed=137)
    original_profile=json.loads((old/'profile.json').read_text(encoding='utf-8-sig'))
    if profile['extract_dates'] != original_profile['extract_dates']:
        raise ValueError('Expected the original Phase C charity snapshot')
    old_truth = read_csv(old/'truth.csv')
    excluded_company = {r['company_number'] for r in old_truth} | {r['id'] for r in read_csv(old/'companies.csv')}
    excluded_query = {r['charity_id'] for r in old_truth}
    selected = [r for r in read_csv(all_records/'truth.csv') if r['company_number'] not in excluded_company and r['charity_id'] not in excluded_query][:limit]
    if len(selected) != limit:
        raise ValueError('Not enough fresh identities')
    by_id = {r['id']:r for r in read_csv(all_records/'charities.csv')}
    write_csv(fresh/'truth.csv', ['charity_id','company_number'], selected)
    write_csv(fresh/'charities.csv', FIELDS, [by_id[r['charity_id']] for r in selected])
    (fresh/'profile.json').write_text(json.dumps({'selected':len(selected),'seed':137,'excluded_phase_c_reference_and_candidate_ids':len(excluded_company),'excluded_phase_c_query_ids':len(excluded_query)},indent=2),encoding='utf-8')


def evaluate(queries, companies, truth, policy):
    start=perf_counter(); index=RankedIndex(companies); pool={c.id for c in companies}
    comparisons=hits=review_queries=auto_queries=0; rows=[]; review_hits=0
    for q in queries:
        candidates=index.candidates(q); comparisons+=len(candidates)
        target=truth[q.id]; hits+=any(c.id==target for c in candidates)
        ranked=rank(q,candidates,policy)
        auto={m.record.id for m in ranked if m.status=='auto_match'}
        assert len(auto)<=1
        auto_queries+=bool(auto)
        review_queries+=any(m.status=='review' for m in ranked)
        review_hits+=any(m.record.id==target for m in ranked)
        rows.append(counts(auto,target,pool))
    return rows, {'metrics':metrics(rows),'auto_queries':auto_queries,'review_queries':review_queries,'reference_in_auto_or_review':review_hits,'blocking_recall_all':hits/len(queries),'candidate_pairs':comparisons,'candidate_reduction':1-comparisons/(len(queries)*len(pool)),'seconds_including_index':perf_counter()-start}


def tune(old, output):
    original=json.loads((old/'tuning.json').read_text(encoding='utf-8-sig'))
    if original['fingerprint']!=fingerprint(old): raise ValueError('Phase C inputs differ from frozen evaluation')
    dev, _, companies, truth=load(old)
    policies=[Policy(auto=a,review=65,margin=m,min_name=n) for a in (80,85,90,95) for m in (3,5,8) for n in (85,90)]
    table=[]
    for p in policies:
        _, report=evaluate(dev,companies,truth,p)
        table.append({'policy':asdict(p),**report})
    # Select maximum recall among policies with at least 97% observed development precision.
    feasible=[r for r in table if r['metrics']['precision']>=.97 and r['auto_queries']>0]
    chosen=max(feasible or table,key=lambda r:(r['metrics']['recall'],r['metrics']['precision']) if feasible else (r['metrics']['precision'],r['metrics']['recall']))
    result={'algorithm':ALGORITHM,'policy':chosen['policy'],'policy_fingerprint':Policy(**chosen['policy']).fingerprint(),'phase_c_input_fingerprint':fingerprint(old),'code_fingerprint':code_fingerprint(),'development_queries':len(dev),'precision_target':.97,'target_met_on_development':bool(feasible),'grid':table}
    output.parent.mkdir(parents=True,exist_ok=True); output.write_text(json.dumps(result,indent=2),encoding='utf-8')
    print(json.dumps({k:v for k,v in result.items() if k!='grid'},indent=2))


def holdout(old,fresh,config,out):
    if out.exists(): raise ValueError('Held-out report already exists; preserve frozen results')
    cfg=json.loads(config.read_text(encoding='utf-8-sig'))
    if cfg['algorithm']!=ALGORITHM or cfg['phase_c_input_fingerprint']!=fingerprint(old) or cfg['code_fingerprint']!=code_fingerprint(): raise ValueError('Development inputs or algorithm changed')
    policy=Policy(**cfg['policy'])
    if cfg['policy_fingerprint']!=policy.fingerprint(): raise ValueError('Policy changed')
    old_truth=read_csv(old/'truth.csv'); old_q={r['charity_id'] for r in old_truth}; old_c={r['company_number'] for r in old_truth} | {r['id'] for r in read_csv(old/'companies.csv')}
    q=[Record.model_validate(r) for r in read_csv(fresh/'charities.csv')]; c=[Record.model_validate(r) for r in read_csv(fresh/'companies.csv')]; truth={r['charity_id']:r['company_number'] for r in read_csv(fresh/'truth.csv')}
    if old_q & set(truth) or old_c & set(truth.values()): raise ValueError('Phase C identity overlap')
    if len(q)!=len(truth) or len(set(truth.values()))!=len(q) or set(truth)!={r.id for r in q} or len({r.id for r in c})!=len(c) or not q or not c: raise ValueError('Invalid fresh data')
    rows, new=evaluate(q,c,truth,policy); _, stress=evaluate(corrupt(q),c,truth,policy)
    old_rows,_,old_block=blocked(q,c,truth,[65,90]); result={'algorithm':ALGORITHM,'policy':asdict(policy),'policy_fingerprint':policy.fingerprint(),'code_commit':subprocess.check_output(['git','rev-parse','HEAD'],text=True).strip(),'fresh_queries':len(q),'candidate_pool':len(c),'phase_c_overlap_query_or_reference':0,'candidate_id_overlap_with_phase_c':len({r.id for r in c}&{r['id'] for r in read_csv(old/'companies.csv')}),'fresh_fingerprint':fingerprint(fresh),'config_sha256':sha256(config.read_bytes()).hexdigest(),'ranked':new,'bootstrap_95pct_query_intervals':interval(rows),'phase_c_baselines_same_fresh_pool':{str(t):metrics(v) for t,v in old_rows.items()},'phase_c_blocking':old_block,'synthetic_corruption_separate':stress,'limitations':'Controlled pool; linked charities only; distractor pools may overlap; one reference per query; thresholds selected on Phase C development only; precision target not guaranteed on holdout. Scores are not probabilities.'}
    out.write_text(json.dumps(result,indent=2),encoding='utf-8'); print(json.dumps(result,indent=2))


def main():
    p=argparse.ArgumentParser(); s=p.add_subparsers(dest='action',required=True)
    prep=s.add_parser('prepare'); prep.add_argument('source'); prep.add_argument('old',type=Path); prep.add_argument('fresh',type=Path); prep.add_argument('--limit',type=int,default=1000)
    t=s.add_parser('tune'); t.add_argument('old',type=Path); t.add_argument('output',type=Path)
    h=s.add_parser('holdout'); h.add_argument('old',type=Path); h.add_argument('fresh',type=Path); h.add_argument('config',type=Path); h.add_argument('out',type=Path)
    a=p.parse_args()
    if a.action=='prepare': prepare(a.source,a.old,a.fresh,a.limit)
    elif a.action=='tune': tune(a.old,a.output)
    else: holdout(a.old,a.fresh,a.config,a.out)

if __name__=='__main__': main()
