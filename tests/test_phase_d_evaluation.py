import json
from pathlib import Path

import pytest
from scripts.convert_charity import write_csv, FIELDS
from scripts.evaluate_charity import fingerprint
from scripts.evaluate_phase_d import tune, holdout
from scripts.phase_d_live import canonical_predictions, digest, expected_predictions, verify_runs
from scripts.run_reconciliation import read_records


def dataset(path: Path, start: int, size: int):
    rows=[{'id':f'Q{i}','name':f'Charity {i} Unique Word{i}','address':f'{i} High Street','postcode':f'TN9 {i%10}AB'} for i in range(start,start+size)]
    companies=[{**row,'id':f'C{i}'} for i,row in zip(range(start,start+size),rows)]
    truth=[{'charity_id':q['id'],'company_number':c['id']} for q,c in zip(rows,companies)]
    write_csv(path/'charities.csv',FIELDS,rows)
    write_csv(path/'companies.csv',FIELDS,companies)
    write_csv(path/'truth.csv',['charity_id','company_number'],truth)


def test_frozen_tuning_holdout_and_parity(tmp_path):
    old=tmp_path/'old'; fresh=tmp_path/'fresh'; dataset(old,1,20); dataset(fresh,21,10)
    (old/'tuning.json').write_text(json.dumps({'fingerprint':fingerprint(old)}))
    cfg=tmp_path/'policy.json'; output=tmp_path/'report.json'
    tune(old,cfg); holdout(old,fresh,cfg,output)
    data=json.loads(output.read_text()); config=json.loads(cfg.read_text())
    assert data['fresh_queries']==10 and data['phase_c_overlap_query_or_reference']==0
    assert data['ranked']['metrics']['fp']==0
    predicted=expected_predictions(fresh,config)
    serialized=[dict(fsa_id=q,company_id=c,score=v,status=s) for q,c,v,s in reversed(predicted)]
    assert canonical_predictions(serialized)==predicted
    assert digest(canonical_predictions(serialized))==digest(predicted)
    with pytest.raises(ValueError,match='already exists'): holdout(old,fresh,cfg,output)
    with pytest.raises(ValueError,match='overlap'): holdout(old,old,cfg,tmp_path/'overlap.json')
    (old/'charities.csv').write_text('changed')
    with pytest.raises(ValueError,match='changed'): holdout(old,fresh,cfg,tmp_path/'changed.json')


def test_canonical_input_guard(tmp_path):
    path=tmp_path/'data.csv'
    path.write_text('id,name,address,postcode,company_number\nQ,Name,,,C\n')
    with pytest.raises(ValueError,match='four canonical'): read_records(path)
    path.write_text('id,name,address,postcode\nQ,Name,,\n')
    assert read_records(path)[0].id=='Q'
    path.write_text('id,name,address,postcode\nQ,Name\n')
    with pytest.raises(ValueError,match='Malformed'): read_records(path)


def test_live_acceptance_guard():
    report={'runs':2,'companies':3,'ledger_jobs':{'complete':4},'multiple_auto_queries':0,'quarantine':0,'history_snapshots':4,
            'run_details':[{'id':1,'revision':1,'fingerprint':'a','status':'complete','jobs':2},{'id':2,'revision':1,'fingerprint':'a','status':'complete','jobs':2}],
            'jobs_queue':{'ApproximateNumberOfMessages':'0'},'dead':{'ApproximateNumberOfMessages':'0'}}
    verify_runs(report,2,3,'a',2)
    with pytest.raises(RuntimeError,match='ambiguous'): verify_runs({**report,'multiple_auto_queries':1},2,3,'a',2)
    with pytest.raises(RuntimeError,match='empty'): verify_runs({**report,'dead':{'ApproximateNumberOfMessages':'1'}},2,3,'a',2)
