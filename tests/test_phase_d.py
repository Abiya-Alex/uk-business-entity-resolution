import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from src import api, db, worker
from src.matching import Record
from src.ranking import Policy, RankedIndex, evidence, rank
from src.reconcile import audit, create_run, process_versioned, publish_pending, replace_companies


Q = Record(id='Q', name='Alpha Community Charity', address='25 High Street', postcode='TN9 1AB')
C = Q.model_copy(update={'id':'C'})
B = Q.model_copy(update={'id':'B'})


@pytest.fixture
def database(tmp_path, monkeypatch):
    eng = create_engine('sqlite:///' + str(tmp_path/'phase-d.db'))
    for module in (db, api, worker):
        monkeypatch.setattr(module,'engine',eng)
    db.init_db()
    with eng.begin() as conn:
        conn.execute(text('INSERT INTO companies VALUES (:id,:name,:address,:postcode)'), C.model_dump())
    yield eng
    eng.dispose()


def create(database, records=None, policy=None):
    with database.begin() as conn:
        run = create_run(conn, records or [Q], policy or Policy())
        job = conn.execute(text('SELECT id FROM reconciliation_jobs WHERE run_id=:r ORDER BY id'), {'r':run}).scalar()
    return run, job


def process(database, job, index=None, revision=0):
    with database.begin() as conn:
        return process_versioned(conn,job,index or RankedIndex([C]),revision)


def test_ranking_ambiguity_and_missing():
    assert rank(Q,[],Policy()) == []
    assert rank(Q,[C],Policy())[0].status == 'auto_match'
    assert [m.status for m in rank(Q,[C,B],Policy(margin=0))] == ['review','review']
    assert [m.record.id for m in rank(Q,[C,B],Policy())] == ['B','C']
    missing=Q.model_copy(update={'address':'','postcode':''})
    assert evidence(missing,C).score == 100
    assert rank(missing,[C],Policy())[0].status == 'review'
    assert rank(Q,[C.model_copy(update={'name':'ZZZZ','address':'elsewhere','postcode':'XX1 1XX'})],Policy()) == []
    assert evidence(Q,C.model_copy(update={'postcode':'ZZ1 1ZZ'})).score == 85
    assert evidence(Q,C.model_copy(update={'address':''})).score == 100
    assert Policy().fingerprint() != Policy(auto=95).fingerprint()
    with pytest.raises(ValueError): Policy(auto=50)
    with pytest.raises(ValueError): RankedIndex([],limit=1)


def test_rare_token_fallback_bounded():
    q=Record(id='Q',name='Lpha Community Charity')
    candidates=[Record(id=str(i),name='Alpha Community Charity') for i in range(20)]
    idx=RankedIndex(candidates,limit=8)
    assert not idx.legacy.candidates(q)
    assert 0 < len(idx.candidates(q)) <= 8
    assert [r.id for r in idx.candidates(q)] == [r.id for r in RankedIndex(reversed(candidates),8).candidates(q)]
    assert len(RankedIndex(candidates,8).candidates(candidates[0])) <= 8


def test_reconciliation_replay_and_history(database):
    r1,j1=create(database)
    r2,j2=create(database)
    assert r2 > r1
    assert process(database,j1) == 'complete'
    assert process(database,j1) == 'duplicate'
    assert process(database,j2,RankedIndex([B])) == 'complete'
    with database.connect() as conn:
        assert conn.execute(text('SELECT company_id FROM matches')).scalar_one() == 'B'
        assert conn.execute(text('SELECT snapshot FROM reconciliation_history WHERE run_id=:r'),{'r':r1}).scalar_one().find('"company_id": "C"')>=0
        assert audit(conn)['jobs'] == {'complete':2}
        assert audit(conn)['multiple_auto_queries']==0
    r3,j3=create(database); r4,j4=create(database)
    assert r4>r3
    assert process(database,j4) == 'complete'
    assert process(database,j3) == 'stale'
    with database.connect() as conn:
        assert conn.execute(text('SELECT run_id FROM reconciliation_state WHERE query_id=\'Q\'')).scalar_one()==r4


def test_revision_mismatch_and_manual_conflict(database):
    _,j=create(database)
    with pytest.raises(RuntimeError): process(database,j,revision=1)
    with database.begin() as conn:
        conn.execute(text('UPDATE company_revision SET revision=1'))
    assert process(database,j,revision=1)=='stale'
    _,j2=create(database)
    assert process(database,j2,revision=1)=='complete'
    with database.begin() as conn:
        conn.execute(text("UPDATE matches SET status='approved'"))
    _,j3=create(database)
    assert process(database,j3,revision=1)=='manual_conflict'
    with database.connect() as conn:
        assert conn.execute(text('SELECT status FROM matches')).scalar_one()=='approved'


def test_ledger_rejects_invalid_inputs(database):
    with database.begin() as conn:
        with pytest.raises(ValueError): create_run(conn,[],Policy())
        with pytest.raises(ValueError): create_run(conn,[Q,Q],Policy())
        with pytest.raises(ValueError): create_run(conn,[Q.model_copy(update={'name':'!!!'})],Policy())
    with pytest.raises(ValueError): process(database,'unknown')
    r,j=create(database)
    with database.begin() as conn:
        conn.execute(text("UPDATE reconciliation_jobs SET payload='{}' WHERE id=:id"),{'id':j})
    assert process(database,j)=='quarantined'
    r,j=create(database)
    with database.begin() as conn:
        conn.execute(text("UPDATE reconciliation_runs SET fingerprint='bad' WHERE id=:id"),{'id':r})
    with pytest.raises(ValueError,match='fingerprint'): process(database,j)
    with database.begin() as conn:
        conn.execute(text('UPDATE reconciliation_runs SET policy=:p WHERE id=:id'),{'p':json.dumps({'algorithm':'old',**asdict(Policy())}),'id':r})
    with pytest.raises(ValueError,match='algorithm'): process(database,j)


def test_batch_publish_recovery(database):
    records=[Q.model_copy(update={'id':f'Q{i}'}) for i in range(12)]
    run,_=create(database,records)
    class Queue:
        sizes=[]
        def send_message_batch(self, **kwargs):
            entries=kwargs['Entries']; self.sizes.append(len(entries))
            return {'Successful':[{'Id':e['Id']} for e in entries[:-1]], 'Failed':[{'Id':entries[-1]['Id']}]}
    q=Queue()
    with database.connect() as conn:
        result=publish_pending(conn,q,'local',run)
        assert result=={'pending_at_start':12,'published':10,'failed':2}
        assert q.sizes==[10,2]
        assert audit(conn)['jobs']=={'pending':12}
        assert publish_pending(conn,q,'local')['pending_at_start']==12


def test_duplicate_delivery_concurrency(database):
    _,j=create(database)
    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes=list(pool.map(lambda _:process(database,j),range(2)))
    assert sorted(outcomes)==['complete','duplicate']
    with database.connect() as conn:
        assert conn.execute(text('SELECT count(*) FROM matches')).scalar_one()==1


def test_worker_versioned_ack_after_commit(database):
    _,j=create(database)
    class Queue:
        acked=False
        def receive_message(self,**kwargs):
            return {'Messages':[{'Body':json.dumps({'reconciliation_job':j}),'ReceiptHandle':'x'}]}
        def delete_message(self,**kwargs):
            with database.connect() as conn:
                assert audit(conn)['jobs']=={'complete':1}
            self.acked=True
    q=Queue(); cache=worker.IndexCache()
    assert worker.poll_once(q,'local',cache)==1 and q.acked
    assert worker.poll_once(q,'local',cache)==1
    worker.process('legacy',Q.model_dump(),RankedIndex([B]).legacy)
    with database.connect() as conn:
        assert conn.execute(text('SELECT company_id FROM matches')).scalar_one()=='C'


def test_review_auth_pagination_errors(database,monkeypatch):
    monkeypatch.delenv('REVIEW_API_TOKEN',raising=False)
    with TestClient(api.app) as c:
        assert c.get('/review').status_code==503
        monkeypatch.setenv('REVIEW_API_TOKEN','secret')
        assert c.get('/review').status_code==401
        assert c.get('/review',headers={'Authorization':'Bearer wrong'}).status_code==401
        assert c.get('/business',params={'name':'Alpha','postcode':'TN9 1AB','limit':101}).json()['error']['code']=='validation_error'
        c.headers['Authorization']='Bearer secret'
        with database.begin() as conn:
            for company_id in ('A','B'):
                conn.execute(text("INSERT INTO matches VALUES ('Q',:c,'Alpha','TN91AB',80,'review','alpha')"),{'c':company_id})
        assert c.get('/review',params={'limit':1}).json()[0]['company_id']=='A'
        assert c.get('/review',params={'limit':1,'offset':1}).json()[0]['company_id']=='B'
        assert c.post('/review/Q/A',params={'status':'approved'}).status_code==200
        assert c.post('/review/Q/B',params={'status':'approved'}).status_code==409
        assert 'business_reconciliation_jobs' in c.get('/metrics').text


def test_snapshot_replacement_tracks_removals(database):
    with database.begin() as conn:
        assert replace_companies(conn,[C]) == 0
        assert replace_companies(conn,[C,B]) == 1
        assert replace_companies(conn,[B]) == 2
        assert replace_companies(conn,[B.model_copy(update={'name':'Updated'})]) == 3
        assert conn.execute(text('SELECT id FROM companies')).scalar_one() == 'B'
        with pytest.raises(ValueError): replace_companies(conn,[])
        with pytest.raises(ValueError): replace_companies(conn,[B,B])
        with pytest.raises(ValueError): replace_companies(conn,[B.model_copy(update={'name':'!!!'})])


def test_failure_rolls_back_matches_and_job(database, monkeypatch):
    import src.reconcile as reconcile
    _,j=create(database)
    original=reconcile.rank
    def failing(*args):
        raise RuntimeError('simulated scoring failure')
    monkeypatch.setattr(reconcile,'rank',failing)
    with pytest.raises(RuntimeError): process(database,j)
    with database.connect() as conn:
        assert audit(conn)['jobs']=={'pending':1}
        assert audit(conn)['history_snapshots']==0
    monkeypatch.setattr(reconcile,'rank',original)
    assert process(database,j)=='complete'
    _,j2=create(database)
    assert process(database,j2,RankedIndex([]))=='complete'
    with database.connect() as conn:
        assert conn.execute(text('SELECT count(*) FROM matches')).scalar_one()==0


def test_invalid_policy_types():
    with pytest.raises(ValueError): Policy(auto=90.0)
