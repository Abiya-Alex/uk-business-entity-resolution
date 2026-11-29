from contextlib import asynccontextmanager
from collections import defaultdict, deque
from threading import Lock
from time import monotonic
from typing import Literal
import os
import secrets
from fastapi import FastAPI, Query, Request, HTTPException, Header, Depends, Path
from fastapi.exceptions import RequestValidationError
from fastapi.responses import Response, JSONResponse
from prometheus_client import Counter, Histogram, Gauge, generate_latest, CONTENT_TYPE_LATEST
from sqlalchemy import text
from src.db import engine, init_db
from src.matching import postcode_key, name_key
from src.reconcile import audit, lock_query

@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    yield

app = FastAPI(title='UK Business Entity Resolution', lifespan=lifespan)
requests = Counter('business_http_requests','HTTP requests',['status'])
latency = Histogram('business_http_seconds','HTTP request duration')
windows: dict[str, deque[float]] = defaultdict(deque)
lock = Lock()
job_states = Gauge('business_reconciliation_jobs', 'Durable reconciliation jobs by status', ['status'])
ambiguous = Gauge('business_multiple_auto_queries', 'Queries with multiple automatic links')


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException):
    return JSONResponse({'error': {'code': f'http_{exc.status_code}', 'message': str(exc.detail)}, 'detail': exc.detail}, status_code=exc.status_code, headers=exc.headers)


@app.exception_handler(RequestValidationError)
async def validation_error(request: Request, exc: RequestValidationError):
    return JSONResponse({'error': {'code': 'validation_error', 'message': 'Invalid request'}, 'detail': [{'loc': list(e['loc']), 'type': e['type']} for e in exc.errors()]}, status_code=422)


def require_review_token(authorization: str | None = Header(default=None)) -> None:
    expected = os.getenv('REVIEW_API_TOKEN', '')
    if not expected:
        raise HTTPException(503, 'Review authentication not configured')
    if not authorization or not secrets.compare_digest(authorization.encode(), ('Bearer ' + expected).encode()):
        raise HTTPException(401, 'Invalid review credentials', headers={'WWW-Authenticate':'Bearer'})


@app.middleware('http')
async def monitor(request: Request, call_next):
    start = monotonic()
    if request.url.path.startswith(('/business','/review')):
        key = request.client.host if request.client else 'unknown'
        with lock:
            if len(windows)>10000 and key not in windows:
                requests.labels('429').inc()
                latency.observe(monotonic()-start)
                return JSONResponse({'error':{'code':'rate_limit','message':'Rate limit capacity'},'detail':'Rate limit capacity'},status_code=429)
            bucket = windows[key]
            while bucket and bucket[0] <= start-60:
                bucket.popleft()
            if len(bucket)>=6000:
                requests.labels('429').inc()
                latency.observe(monotonic()-start)
                return JSONResponse({'error':{'code':'rate_limit','message':'Rate limit exceeded'},'detail':'Rate limit exceeded'},status_code=429)
            bucket.append(start)
    response = await call_next(request)
    requests.labels(str(response.status_code)).inc()
    latency.observe(monotonic()-start)
    return response

@app.get('/health')
def health():
    with engine.connect() as conn:
        conn.execute(text('SELECT 1'))
    return {'status':'ok'}

@app.get('/metrics')
def metrics():
    with engine.connect() as conn:
        report = audit(conn)
    for status in ('pending','complete','stale','quarantined','manual_conflict'):
        job_states.labels(status).set(report['jobs'].get(status, 0))
    ambiguous.set(report['multiple_auto_queries'])
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

@app.get('/business')
def search(name: str = Query(min_length=1,max_length=200), postcode: str = Query(min_length=3,max_length=20), limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0, le=10000)):
    normalized = name_key(name)
    if not normalized:
        raise HTTPException(422, 'Business name is empty after normalization')
    # Escape SQL LIKE metacharacters; only the final percent is a wildcard.
    prefix = normalized.replace('!', '!!').replace('%', '!%').replace('_', '!_') + '%'
    with engine.connect() as conn:
        rows = conn.execute(text("SELECT fsa_id, company_id, name, postcode, score, status FROM matches WHERE postcode=:p AND normalized_name LIKE :n ESCAPE '!' AND status IN ('auto_match','approved') ORDER BY score DESC, fsa_id, company_id LIMIT :lim OFFSET :off"), {'p':postcode_key(postcode),'n':prefix,'lim':limit,'off':offset}).mappings()
        return [dict(row) for row in rows]

@app.get('/review', dependencies=[Depends(require_review_token)])
def review(limit: int = Query(100, ge=1, le=100), offset: int = Query(0, ge=0, le=10000)):
    with engine.connect() as conn:
        return [dict(r) for r in conn.execute(text("SELECT * FROM matches WHERE status='review' ORDER BY score DESC, fsa_id, company_id LIMIT :lim OFFSET :off"), {'lim':limit,'off':offset}).mappings()]

@app.post('/review/{fsa_id}/{company_id}', dependencies=[Depends(require_review_token)])
def resolve(fsa_id: str = Path(min_length=1,max_length=100), company_id: str = Path(min_length=1,max_length=100), status: Literal['approved','rejected'] = Query(...)):
    with engine.begin() as conn:
        lock_query(conn, fsa_id)
        if status == 'approved' and conn.execute(text("SELECT count(*) FROM matches WHERE fsa_id=:f AND status='approved'"), {'f':fsa_id}).scalar_one():
            raise HTTPException(409,'Query already has an approved match')
        result=conn.execute(text("UPDATE matches SET status=:s WHERE fsa_id=:f AND company_id=:c AND status='review'"),{'s':status,'f':fsa_id,'c':company_id})
        if result.rowcount != 1:
            raise HTTPException(404,'Pending match not found')
        if status == 'approved':
            conn.execute(text("UPDATE matches SET status='review' WHERE fsa_id=:f AND status='auto_match'"), {'f':fsa_id})
    return {'status':status}
