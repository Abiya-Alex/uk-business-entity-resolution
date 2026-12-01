"""Copy only approved reproducibility files and aggregate evidence into a branch."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess

HERE=Path(__file__).resolve().parent
FILES=['phase_f.py','remote.sh','cloud-compose.yaml','cloud_verify.py','queue.py','Run-Phase-F.ps1','START_HERE.md','publish.py','test_phase_f.py','local_check.py','local-overlay.yaml']

def main():
    p=argparse.ArgumentParser(); p.add_argument('--repo',type=Path,required=True); repo=p.parse_args().repo
    def git(*a): return subprocess.check_output(['git','-C',str(repo),*a],text=True).strip()
    if (HERE/'private-state.json').exists(): raise RuntimeError('Cleanup must finish before publication.')
    result=json.loads((HERE/'phase-f-results.json').read_text())
    if result.get('cleanup_verified') is not True or result.get('offline_live_exact_parity') is not True: raise RuntimeError('Verified cloud result required.')
    if git('status','--porcelain') or git('branch','--show-current')!='main' or git('rev-parse','HEAD')!=result['source_commit']: raise RuntimeError('Expected clean main at tested commit.')
    git('switch','-c','feat/phase-f-aws')
    dest=repo/'infra'/'phase-f'; dest.mkdir(parents=True,exist_ok=False)
    for f in FILES: shutil.copyfile(HERE/f,dest/f)
    (dest/'.gitignore').write_text('private-*.json\nphase-f-results.json\n__pycache__/\nlocal-pass.json\nprivate-local-diagnostics.txt\n')
    evidence=repo/'docs'/'verification'/'phase-f-cloud.json'; evidence.parent.mkdir(parents=True,exist_ok=True)
    # Explicit allowlist, no account details, stack identifiers, logs or secrets.
    keys=['region','instance_type','source_commit','cloud_provider','queue_service','deployment_method','cleanup_verified','elapsed_seconds','synthetic_queries','synthetic_companies','duplicate_publish_attempted','completed_jobs','auto_matches','review_matches','multiple_auto_queries','history_snapshots','offline_live_exact_parity','dead_letter_visible','poison_ledger_unchanged','http_checks','limitations','billing_final_verified']
    evidence.write_text(json.dumps({k:result[k] for k in keys},indent=2)+'\n')
    doc=repo/'docs'/'cloud-verification.md'
    doc.write_text('# Phase F: temporary AWS cloud verification\n\n'+f"- Stockholm, `{result['instance_type']}`, CloudFormation + SSM, real Amazon SQS.\n- {result['completed_jobs']} synthetic reconciliation jobs completed; duplicate publication attempted; offline/live parity verified.\n- One poison message reached DLQ; business state unchanged.\n- HTTP checks: `{json.dumps(result['http_checks'])}`.\n- Stack deletion and selected resource checks passed. Final billing is separate and can lag.\n\n"+result['limitations']+'\n\nReproduce using `infra/phase-f/START_HERE.md`. The deployment is ephemeral; no public application endpoint or production SLA is claimed.\n')
    git('add','--','infra/phase-f','docs/verification/phase-f-cloud.json','docs/cloud-verification.md')
    git('diff','--cached','--check')
    print('Prepared branch feat/phase-f-aws; files staged. Run project quality checks, inspect diff, commit and push explicitly.')

if __name__=='__main__': main()
