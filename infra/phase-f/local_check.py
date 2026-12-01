"""Run the cloud acceptance workflow against isolated local ElasticMQ. No AWS calls."""
import argparse, json, os, secrets, shutil, subprocess, sys, tempfile, uuid, zipfile
from pathlib import Path
import phase_f as f
H=Path(__file__).resolve().parent

def main(repo):
    proof=H/'local-pass.json'
    proof.unlink(missing_ok=True)
    commit=f.git(repo,'rev-parse','phase-e-complete^{commit}')
    if not commit.startswith('cb8fb9a') or f.git(repo,'rev-parse','HEAD')!=commit or f.git(repo,'status','--porcelain'):
        raise RuntimeError('Expected clean Phase E HEAD; no files changed.')
    if (H/'private-state.json').exists(): raise RuntimeError('Existing AWS journal: cleanup first.')
    project='uk-phase-f-local-'+uuid.uuid4().hex[:8]
    with tempfile.TemporaryDirectory(prefix='uk-phase-f-local-') as tmp:
        root=Path(tmp); app=root/'app'; app.mkdir()
        subprocess.run(['git','-C',str(repo),'archive','--format=zip','-o',str(root/'source.zip'),commit],check=True)
        with zipfile.ZipFile(root/'source.zip') as z: z.extractall(app)
        for name in ('cloud-compose.yaml','cloud_verify.py','local-overlay.yaml'): shutil.copyfile(H/name,app/name)
        shutil.copyfile(H/'queue.py',app/'src/queue.py')
        p=app/'scripts/run_reconciliation.py'; s=p.read_text(); old='sqs.get_queue_url(QueueName=name)'
        if s.count(old)!=1: raise RuntimeError('Unexpected reconciliation source')
        p.write_text(s.replace(old,"sqs.get_queue_url(QueueName=__import__('os').getenv('SQS_JOBS_NAME' if name == 'jobs' else 'SQS_DEAD_NAME', name))"))
        (app/'.env').write_text('DB_PASSWORD='+secrets.token_hex(24)+'\nREVIEW_API_TOKEN='+secrets.token_hex(32)+'\nSQS_JOBS_NAME=jobs\nSQS_DEAD_NAME=dead\n')
        env=dict(os.environ,PHASE_F_PROJECT=project,PHASE_F_LOCAL='1',PHASE_F_PORT='18081',PHASE_F_HTTP='http://127.0.0.1:18081')
        for k in ('DB_PASSWORD','REVIEW_API_TOKEN','SQS_JOBS_NAME','SQS_DEAD_NAME','COMPOSE_FILE','COMPOSE_PROJECT_NAME'): env.pop(k,None)
        dc=['docker','compose','-p',project,'-f','cloud-compose.yaml','-f','local-overlay.yaml']
        result=None
        try:
            subprocess.run(dc+['up','-d','--build','db','queue','api'],cwd=app,env=env,check=True)
            p=subprocess.run([sys.executable,'cloud_verify.py'],cwd=app,env=env,check=True,capture_output=True,text=True,timeout=900)
            lines=[l for l in p.stdout.splitlines() if l.startswith('PHASE_F_RESULT=')]
            if len(lines)!=1: raise RuntimeError('Missing acceptance marker')
            result=json.loads(lines[0].split('=',1)[1]); print(json.dumps(result,indent=2))
        except Exception as exc:
            with (H/'private-local-diagnostics.txt').open('w',encoding='utf-8') as out:
                out.write(str(exc)+'\n'+str(getattr(exc,'stderr',''))+'\n')
                out.flush(); subprocess.run(dc+['logs','--no-color','--tail=50'],cwd=app,env=env,stdout=out,stderr=out)
            raise RuntimeError('Local acceptance failed; inspect private-local-diagnostics.txt (redact secrets).') from exc
        finally:
            subprocess.run(dc+['down','-v','--remove-orphans'],cwd=app,env=env,check=True)
        if result and result.get('offline_live_exact_parity') is True:
            f.save(proof,{'fingerprint':f.local_fingerprint(commit),'source_commit':commit,'local_emulator_only':True,'result':result})
            print('LOCAL ACCEPTANCE PASSED; isolated containers and volumes removed.')
        else: raise RuntimeError('Local acceptance incomplete')
if __name__=='__main__':
    p=argparse.ArgumentParser(); p.add_argument('--repo',type=Path,required=True); main(p.parse_args().repo)
