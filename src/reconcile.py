"""Durable local reconciliation ledger; PostgreSQL is the source of truth."""
from dataclasses import asdict
import hashlib
import json
from typing import Any

from pydantic import ValidationError
from sqlalchemy import text
from sqlalchemy.engine import Connection
from src.matching import Record, name_key, postcode_key
from src.ranking import ALGORITHM, Policy, RankedIndex, rank


def migrate(conn: Connection) -> None:
    conn.execute(text('CREATE TABLE IF NOT EXISTS reconciliation_sequence (id INTEGER PRIMARY KEY, value BIGINT NOT NULL)'))
    conn.execute(text('INSERT INTO reconciliation_sequence VALUES (1,0) ON CONFLICT DO NOTHING'))
    conn.execute(text('CREATE TABLE IF NOT EXISTS reconciliation_runs (id BIGINT PRIMARY KEY, revision BIGINT NOT NULL, policy TEXT NOT NULL, fingerprint VARCHAR(64) NOT NULL)'))
    conn.execute(text('CREATE TABLE IF NOT EXISTS reconciliation_jobs (id VARCHAR(64) PRIMARY KEY, run_id BIGINT NOT NULL, query_id VARCHAR(100) NOT NULL, payload TEXT NOT NULL, status VARCHAR(30) NOT NULL)'))
    conn.execute(text('CREATE INDEX IF NOT EXISTS idx_reconcile_pending ON reconciliation_jobs(status, run_id, id)'))
    conn.execute(text('CREATE TABLE IF NOT EXISTS reconciliation_state (query_id VARCHAR(100) PRIMARY KEY, run_id BIGINT NOT NULL)'))
    conn.execute(text('CREATE TABLE IF NOT EXISTS reconciliation_history (query_id VARCHAR(100), run_id BIGINT, snapshot TEXT NOT NULL, PRIMARY KEY(query_id, run_id))'))


def lock_query(conn: Connection, query_id: str) -> int:
    conn.execute(text('INSERT INTO reconciliation_state(query_id,run_id) VALUES (:q,0) ON CONFLICT DO NOTHING'), {'q':query_id})
    # A write acquires the SQLite writer lock as well as the PostgreSQL row lock.
    conn.execute(text('UPDATE reconciliation_state SET run_id=run_id WHERE query_id=:q'), {'q':query_id})
    return int(conn.execute(text('SELECT run_id FROM reconciliation_state WHERE query_id=:q'), {'q':query_id}).scalar_one())


def replace_companies(conn: Connection, records: list[Record]) -> int:
    """Replace the complete candidate snapshot atomically, including removals."""
    if not records or len({r.id for r in records}) != len(records):
        raise ValueError('Require nonempty company snapshot with unique IDs')
    if any(not r.id.strip() or not name_key(r.name) for r in records):
        raise ValueError('Require usable company IDs and names')
    # Serialize imports; workers hold the same revision row in shared mode.
    conn.execute(text('UPDATE company_revision SET revision=revision WHERE id=1'))
    existing = {r['id']:dict(r) for r in conn.execute(text('SELECT id,name,address,postcode FROM companies')).mappings()}
    incoming = {r.id:r.model_dump() for r in records}
    removed = sorted(set(existing)-set(incoming))
    changed = [r for key,r in incoming.items() if existing.get(key)!=r]
    if removed:
        conn.execute(text('DELETE FROM companies WHERE id=:id'), [{'id':key} for key in removed])
    if changed:
        conn.execute(text('INSERT INTO companies(id,name,address,postcode) VALUES (:id,:name,:address,:postcode) ON CONFLICT(id) DO UPDATE SET name=excluded.name,address=excluded.address,postcode=excluded.postcode'), changed)
    if removed or changed:
        conn.execute(text('UPDATE company_revision SET revision=revision+1 WHERE id=1'))
    return int(conn.execute(text('SELECT revision FROM company_revision WHERE id=1')).scalar_one())


def create_run(conn: Connection, records: list[Record], policy: Policy) -> int:
    if not records or len({r.id for r in records}) != len(records):
        raise ValueError('Require nonempty records with unique query IDs')
    if any(not name_key(r.name) or not r.id.strip() for r in records):
        raise ValueError('Require usable query IDs and names')
    revision = int(conn.execute(text('SELECT revision FROM company_revision WHERE id=1')).scalar_one())
    conn.execute(text('UPDATE reconciliation_sequence SET value=value+1 WHERE id=1'))
    run = int(conn.execute(text('SELECT value FROM reconciliation_sequence WHERE id=1')).scalar_one())
    payload = json.dumps({'algorithm': ALGORITHM, **asdict(policy)}, sort_keys=True)
    conn.execute(text('INSERT INTO reconciliation_runs VALUES (:id,:r,:p,:f)'), {'id':run,'r':revision,'p':payload,'f':policy.fingerprint()})
    rows = []
    for r in records:
        job_id = hashlib.sha256(f'{run}:{r.id}'.encode()).hexdigest()
        rows.append({'id':job_id,'r':run,'q':r.id,'p':r.model_dump_json()})
    conn.execute(text("INSERT INTO reconciliation_jobs VALUES (:id,:r,:q,:p,'pending')"), rows)
    return run


def publish_pending(conn: Connection, sqs: Any, url: str, run: int | None = None) -> dict[str, int]:
    sql = "SELECT id FROM reconciliation_jobs WHERE status='pending'"
    params: dict[str, Any] = {}
    if run is not None:
        sql += ' AND run_id=:r'
        params['r'] = run
    ids: list[str] = list(conn.execute(text(sql+' ORDER BY run_id,id'), params).scalars())
    sent = failed = 0
    for start in range(0, len(ids), 10):
        batch = ids[start:start+10]
        entries = [{'Id':str(i), 'MessageBody':json.dumps({'reconciliation_job':jid})} for i,jid in enumerate(batch)]
        response = sqs.send_message_batch(QueueUrl=url, Entries=entries)
        successful = {item['Id'] for item in response.get('Successful', [])}
        sent += len(successful & {str(i) for i in range(len(batch))})
        failed += len(batch) - len(successful & {str(i) for i in range(len(batch))})
    return {'pending_at_start':len(ids), 'published':sent, 'failed':failed}


def process_versioned(conn: Connection, job_id: str, index: RankedIndex, index_revision: int) -> str:
    # Load only ledger-owned payloads. The queue carries opaque job IDs.
    job = conn.execute(text('SELECT * FROM reconciliation_jobs WHERE id=:id'), {'id':job_id}).mappings().one_or_none()
    if job is None:
        raise ValueError('Unknown reconciliation job')
    query_id, run = str(job['query_id']), int(job['run_id'])
    last = lock_query(conn, query_id)
    status: str = conn.execute(text('SELECT status FROM reconciliation_jobs WHERE id=:id'), {'id':job_id}).scalar_one()
    if status != 'pending':
        return 'duplicate'
    settings = conn.execute(text('SELECT * FROM reconciliation_runs WHERE id=:r'), {'r':run}).mappings().one()
    # Hold a shared lock on revision during scoring and writes (PostgreSQL).
    suffix = ' FOR SHARE' if conn.dialect.name == 'postgresql' else ''
    revision = int(conn.execute(text('SELECT revision FROM company_revision WHERE id=1'+suffix)).scalar_one())
    def finish(value: str) -> str:
        conn.execute(text('UPDATE reconciliation_jobs SET status=:s WHERE id=:id'), {'s':value,'id':job_id})
        return value
    if run <= last or revision != int(settings['revision']):
        return finish('stale')
    if index_revision != revision:
        raise RuntimeError('Index revision changed; retry')
    policy_dict = json.loads(settings['policy'])
    if policy_dict.pop('algorithm') != ALGORITHM:
        raise ValueError('Unsupported algorithm version')
    policy = Policy(**policy_dict)
    if policy.fingerprint() != settings['fingerprint']:
        raise ValueError('Policy fingerprint mismatch')
    try:
        query = Record.model_validate_json(job['payload'])
        if query.id != query_id:
            raise ValueError('Query ID mismatch')
    except (ValidationError, ValueError):
        conn.execute(text("INSERT INTO quarantine(job_id,reason) VALUES (:id,'invalid reconciliation payload') ON CONFLICT DO NOTHING"), {'id':job_id})
        return finish('quarantined')
    previous = [dict(r) for r in conn.execute(text('SELECT * FROM matches WHERE fsa_id=:q ORDER BY company_id'), {'q':query_id}).mappings()]
    # Fail closed: never replace a human decision with an automated rerun.
    if any(r['status'] in ('approved','rejected') for r in previous):
        return finish('manual_conflict')
    conn.execute(text('INSERT INTO reconciliation_history VALUES (:q,:r,:s) ON CONFLICT DO NOTHING'), {'q':query_id,'r':last,'s':json.dumps(previous,sort_keys=True)})
    conn.execute(text('DELETE FROM matches WHERE fsa_id=:q'), {'q':query_id})
    matches = rank(query, index.candidates(query), policy)
    if matches:
        conn.execute(text('INSERT INTO matches(fsa_id,company_id,name,postcode,score,status,normalized_name) VALUES (:q,:c,:n,:p,:s,:t,:nn)'), [
            {'q':query_id,'c':m.record.id,'n':query.name,'p':postcode_key(query.postcode),'s':m.score,'t':m.status,'nn':name_key(query.name)} for m in matches])
    conn.execute(text('UPDATE reconciliation_state SET run_id=:r WHERE query_id=:q'), {'r':run,'q':query_id})
    return finish('complete')


def audit(conn: Connection) -> dict[str, Any]:
    statuses = {str(r[0]):int(r[1]) for r in conn.execute(text('SELECT status,count(*) FROM reconciliation_jobs GROUP BY status'))}
    details = [dict(r) for r in conn.execute(text('SELECT r.id,r.revision,r.fingerprint,j.status,count(j.id) AS jobs FROM reconciliation_runs r JOIN reconciliation_jobs j ON r.id=j.run_id GROUP BY r.id,r.revision,r.fingerprint,j.status ORDER BY r.id,j.status')).mappings()]
    return {'jobs':statuses, 'runs':int(conn.execute(text('SELECT count(*) FROM reconciliation_runs')).scalar_one()), 'run_details':details,
            'companies':int(conn.execute(text('SELECT count(*) FROM companies')).scalar_one()),
            'matches':int(conn.execute(text('SELECT count(*) FROM matches')).scalar_one()),
            'auto_matches':int(conn.execute(text("SELECT count(*) FROM matches WHERE status='auto_match'")).scalar_one()),
            'review_matches':int(conn.execute(text("SELECT count(*) FROM matches WHERE status='review'")).scalar_one()),
            'quarantine':int(conn.execute(text('SELECT count(*) FROM quarantine')).scalar_one()),
            'multiple_auto_queries':int(conn.execute(text("SELECT count(*) FROM (SELECT fsa_id FROM matches WHERE status='auto_match' GROUP BY fsa_id HAVING count(*)>1) AS duplicates")).scalar_one()),
            'history_snapshots':int(conn.execute(text('SELECT count(*) FROM reconciliation_history')).scalar_one())}
