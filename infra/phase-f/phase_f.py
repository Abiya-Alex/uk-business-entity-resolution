"""Guarded temporary Phase F deployment. Requires AWS CLI v2, no boto3 locally."""
import argparse
import hashlib
import base64
import datetime as dt
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import time
import uuid

HERE = Path(__file__).resolve().parent
REGION = 'eu-north-1'
PROFILE = 'uk-business-resolution'
INSTANCE = 'c7i-flex.large'
PREFIX = 'uk-phase-f-'
STATE = HERE / 'private-state.json'
REPORT = HERE / 'phase-f-results.json'
AWS = shutil.which('aws') or r'C:\Program Files\Amazon\AWSCLIV2\aws.exe'


class AwsError(RuntimeError):
    pass


def aws(*args, region=REGION, payload=None):
    command = [AWS, '--profile', PROFILE, '--region', region, '--no-cli-pager', '--output', 'json', '--cli-connect-timeout', '10', '--cli-read-timeout', '45', *args]
    # No credential material is exported to the server or to a command file.
    with tempfile.TemporaryDirectory() as d:
        if payload is not None:
            p = Path(d) / 'input.json'
            p.write_text(json.dumps(payload), encoding='utf-8')
            command.extend(['--cli-input-json', 'file://' + str(p)])
        env = dict(os.environ, AWS_PAGER='', AWS_CLI_AUTO_PROMPT='off', AWS_MAX_ATTEMPTS='2')
        # Force named profile, not stale environment keys or custom endpoints.
        for k in list(env):
            if k in ('AWS_ACCESS_KEY_ID','AWS_SECRET_ACCESS_KEY','AWS_SESSION_TOKEN','AWS_SECURITY_TOKEN','AWS_WEB_IDENTITY_TOKEN_FILE','AWS_ROLE_ARN','AWS_CONTAINER_CREDENTIALS_FULL_URI','AWS_CONTAINER_CREDENTIALS_RELATIVE_URI') or k.startswith('AWS_ENDPOINT_URL'):
                env.pop(k, None)
        p = subprocess.run(command, capture_output=True, text=True, encoding='utf-8', errors='replace', env=env, timeout=100)
        if p.returncode:
            raise AwsError(f'{args[0]} {args[1]}: {p.stderr.strip()}')
        return json.loads(p.stdout) if p.stdout.strip() else {}


def save(path, data):
    tmp = path.with_suffix('.tmp')
    tmp.write_text(json.dumps(data, indent=2) + '\n', encoding='utf-8')
    tmp.replace(path)


def git(repo, *args):
    return subprocess.check_output(['git','-C',str(repo),*args], text=True).strip()


def ref(name):
    return {'Ref': name}


def attr(name, key):
    return {'Fn::GetAtt': [name, key]}


def template(vpc, subnet, ami, stack):
    jobs, dead = stack + '-jobs', stack + '-dead'
    return {'AWSTemplateFormatVersion':'2010-09-09','Description':'Temporary UK entity resolution cloud smoke test; no public ingress', 'Resources':{
        'Dead':{'Type':'AWS::SQS::Queue','Properties':{'QueueName':dead,'SqsManagedSseEnabled':True,'MessageRetentionPeriod':3600}},
        'Jobs':{'Type':'AWS::SQS::Queue','Properties':{'QueueName':jobs,'SqsManagedSseEnabled':True,'VisibilityTimeout':30,'ReceiveMessageWaitTimeSeconds':10,'MessageRetentionPeriod':3600,'RedrivePolicy':{'deadLetterTargetArn':attr('Dead','Arn'),'maxReceiveCount':2}}},
        'Role':{'Type':'AWS::IAM::Role','Properties':{'AssumeRolePolicyDocument':{'Version':'2012-10-17','Statement':[{'Effect':'Allow','Principal':{'Service':'ec2.amazonaws.com'},'Action':'sts:AssumeRole'}]},'ManagedPolicyArns':['arn:aws:iam::aws:policy/AmazonSSMManagedInstanceCore'],'Policies':[{'PolicyName':'PhaseFQueueOnly','PolicyDocument':{'Version':'2012-10-17','Statement':[{'Effect':'Allow','Action':['sqs:GetQueueUrl','sqs:GetQueueAttributes','sqs:SendMessage','sqs:ReceiveMessage','sqs:DeleteMessage','sqs:ChangeMessageVisibility'],'Resource':[attr('Jobs','Arn'),attr('Dead','Arn')]}]}}]}},
        'Profile':{'Type':'AWS::IAM::InstanceProfile','Properties':{'Roles':[ref('Role')]}},
        'SecurityGroup':{'Type':'AWS::EC2::SecurityGroup','Properties':{'GroupDescription':'Phase F outbound only, no inbound access','VpcId':vpc,'SecurityGroupEgress':[{'IpProtocol':'tcp','FromPort':443,'ToPort':443,'CidrIp':'0.0.0.0/0'},{'IpProtocol':'tcp','FromPort':80,'ToPort':80,'CidrIp':'0.0.0.0/0'}]}},
        'Instance':{'Type':'AWS::EC2::Instance','Properties':{'ImageId':ami,'InstanceType':INSTANCE,'IamInstanceProfile':ref('Profile'),'InstanceInitiatedShutdownBehavior':'terminate','MetadataOptions':{'HttpEndpoint':'enabled','HttpTokens':'required','HttpPutResponseHopLimit':2},'NetworkInterfaces':[{'DeviceIndex':'0','AssociatePublicIpAddress':True,'DeleteOnTermination':True,'SubnetId':subnet,'GroupSet':[ref('SecurityGroup')]}],'BlockDeviceMappings':[{'DeviceName':'/dev/xvda','Ebs':{'VolumeSize':16,'VolumeType':'gp3','Encrypted':True,'DeleteOnTermination':True}}],'UserData':{'Fn::Base64':'#!/bin/bash\nshutdown -P +60 "Phase F safety termination"\nsystemctl enable --now amazon-ssm-agent\n'},'Tags':[{'Key':'Name','Value':stack}]}},
    },'Outputs':{'InstanceId':{'Value':ref('Instance')}}}


def plan():
    # Billing API is global, hosted in us-east-1. All infrastructure is Stockholm.
    p = aws('freetier','get-account-plan-state',region='us-east-1')
    credits = p.get('accountPlanRemainingCredits', {})
    if p.get('accountPlanType') != 'FREE' or p.get('accountPlanStatus') != 'ACTIVE' or credits.get('unit') != 'USD' or float(credits.get('amount',0)) < 5:
        raise RuntimeError('Free active plan with at least $5 remaining was not verified. No deployment.')
    expiry = dt.datetime.fromisoformat(p['accountPlanExpirationDate'].replace('Z','+00:00'))
    if expiry <= dt.datetime.now(dt.timezone.utc) + dt.timedelta(hours=3):
        raise RuntimeError('Free plan expires too soon. No deployment.')
    return p, float(credits['amount'])


def preflight(repo):
    if git(repo,'status','--porcelain'):
        raise RuntimeError('Use a clean repository; do not reset your files.')
    commit = git(repo,'rev-parse','phase-e-complete^{commit}')
    if not commit.startswith('cb8fb9a') or git(repo,'rev-parse','HEAD') != commit:
        raise RuntimeError('Expected clean Phase E merge cb8fb9a at HEAD.')
    ident = aws('sts','get-caller-identity')
    p, credits = plan()
    if p.get('accountId') != ident.get('Account'):
        raise RuntimeError('Billing identity does not match deployment account.')
    types = aws('ec2','describe-instance-types','--instance-types',INSTANCE)['InstanceTypes']
    if not types or not types[0].get('FreeTierEligible'):
        raise RuntimeError('Instance is not reported free-plan eligible.')
    vpcs = aws('ec2','describe-vpcs','--filters','Name=is-default,Values=true')['Vpcs']
    if len(vpcs)!=1:
        raise RuntimeError('Expected exactly one default VPC.')
    vpc=vpcs[0]['VpcId']
    subs=aws('ec2','describe-subnets','--filters',f'Name=vpc-id,Values={vpc}','Name=default-for-az,Values=true')['Subnets']
    offerings=aws('ec2','describe-instance-type-offerings','--location-type','availability-zone','--filters',f'Name=instance-type,Values={INSTANCE}')['InstanceTypeOfferings']
    zones={x['Location'] for x in offerings}
    usable=[x for x in subs if x['AvailabilityZone'] in zones and x['State']=='available' and x['AvailableIpAddressCount']>0]
    if not usable:
        raise RuntimeError('No eligible default subnet for selected instance.')
    ami=aws('ssm','get-parameter','--name','/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-x86_64')['Parameter']['Value']
    image=aws('ec2','describe-images','--image-ids',ami)['Images'][0]
    if image.get('Architecture')!='x86_64' or image.get('RootDeviceName')!='/dev/xvda' or image.get('OwnerId')!='137112412989':
        raise RuntimeError('Unexpected Amazon Linux AMI metadata; stop for review.')
    if aws('ec2','describe-instances','--filters','Name=instance-state-name,Values=pending,running,stopping,stopped').get('Reservations'):
        raise RuntimeError('Existing active/stopped EC2 resources found; stop and inspect.')
    aws('sqs','list-queues')
    t=template(vpc,usable[0]['SubnetId'],ami,PREFIX+'preflight')
    aws('cloudformation','validate-template',payload={'TemplateBody':json.dumps(t)})
    print(f'PREFLIGHT PASSED: FREE ACTIVE, USD {credits:.2f} credits; {REGION}; {INSTANCE}; Phase E tag verified.',flush=True)
    return ident['Account'], credits, commit, vpc, usable[0]['SubnetId'], ami


def describe(stack):
    try:
        return aws('cloudformation','describe-stacks','--stack-name',stack)['Stacks'][0]
    except AwsError as e:
        if 'does not exist' in str(e):
            return None
        raise


def wait_stack(stack, wanted, seconds=600):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        s=describe(stack)
        if wanted=='DELETE_COMPLETE' and (s is None or s['StackStatus']=='DELETE_COMPLETE'):
            return s
        if s and s['StackStatus']==wanted:
            return s
        if s and ('FAILED' in s['StackStatus'] or ('ROLLBACK' in s['StackStatus'] and wanted=='CREATE_COMPLETE')):
            raise RuntimeError('Stack status: '+s['StackStatus']+'; inspect CloudFormation Events locally.')
        time.sleep(8)
    raise RuntimeError('Stack wait timed out: '+wanted)


def cleanup():
    if not STATE.exists():
        print('No deployment journal found. Nothing to delete automatically.'); return False
    s=json.loads(STATE.read_text()); stack=s['stack']
    if not re.fullmatch(r'uk-phase-f-[a-f0-9]{12}',stack) or s['region']!=REGION or s['account']!=aws('sts','get-caller-identity')['Account']:
        raise RuntimeError('Cleanup refused: journal account/region/name mismatch.')
    current=describe(stack)
    if current and current['StackStatus']!='DELETE_COMPLETE':
        if not any(t['Key']=='Purpose' and t['Value']=='uk-business-phase-f' for t in current.get('Tags',[])):
            raise RuntimeError('Cleanup refused: stack ownership tag missing.')
        if current['StackStatus']!='DELETE_IN_PROGRESS':
            aws('cloudformation','delete-stack','--stack-name',stack)
        wait_stack(stack,'DELETE_COMPLETE',900)
    # Independent checks for the resources that can consume credits.
    instances=aws('ec2','describe-instances','--filters',f'Name=tag:aws:cloudformation:stack-name,Values={stack}','Name=instance-state-name,Values=pending,running,stopping,stopped,shutting-down').get('Reservations',[])
    volumes=aws('ec2','describe-volumes','--filters',f'Name=tag:aws:cloudformation:stack-name,Values={stack}').get('Volumes',[])
    queues=aws('sqs','list-queues','--queue-name-prefix',stack).get('QueueUrls',[])
    if instances or volumes or queues:
        raise RuntimeError('Cleanup verification found remaining resources. Inspect console and retry cleanup.')
    STATE.unlink()
    print('CLEANUP VERIFIED: stack deleted; no active tagged instances, tagged volumes or named queues returned.',flush=True)
    return True


def remote_script(commit, stack):
    writes=[]
    for source,target in [('queue.py','src/queue.py'),('cloud-compose.yaml','cloud-compose.yaml'),('cloud_verify.py','cloud_verify.py')]:
        data=base64.b64encode((HERE/source).read_bytes()).decode('ascii')
        writes.append(f"printf '%s' '{data}' | base64 -d > {target}")
    return (HERE/'remote.sh').read_text().replace('@COMMIT@',commit).replace('@JOBS@',stack+'-jobs').replace('@DEAD@',stack+'-dead').replace('@WRITE_FILES@','\n'.join(writes))


def local_fingerprint(commit):
    h=hashlib.sha256(commit.encode())
    for name in ('cloud-compose.yaml','cloud_verify.py','queue.py','remote.sh','local_check.py','local-overlay.yaml','phase_f.py','test_phase_f.py'):
        h.update((HERE/name).read_bytes())
    return h.hexdigest()


def deploy(repo):
    if STATE.exists():
        raise RuntimeError('Existing private deployment journal. Run Cleanup before another deployment.')
    if REPORT.exists():
        raise RuntimeError('Existing successful report. Preserve it; use another kit copy for a new experiment.')
    commit=git(repo,'rev-parse','HEAD')
    proof=HERE/'local-pass.json'
    if not proof.exists() or json.loads(proof.read_text()).get('fingerprint') != local_fingerprint(commit):
        raise RuntimeError('Run Local successfully before deploying this exact source and kit.')
    account,credits,commit,vpc,subnet,ami=preflight(repo)
    print('This creates ONE temporary EC2 instance, two SQS queues and supporting stack resources. No paid-plan upgrade. Automatic cleanup follows. Credit target < $2, not a guaranteed cap.')
    if input('Type FREE-DEPLOY to authorize resource creation: ').strip()!='FREE-DEPLOY':
        print('Cancelled; no resources created.'); return
    # Recheck immediately before creating resources.
    p,_=plan()
    if p.get('accountId')!=account:
        raise RuntimeError('Account changed.')
    stack=PREFIX+uuid.uuid4().hex[:12]
    save(STATE,{'stack':stack,'region':REGION,'account':account})
    result=None; cleaned=False; started=time.monotonic()
    try:
        aws('cloudformation','create-stack',payload={'StackName':stack,'TemplateBody':json.dumps(template(vpc,subnet,ami,stack)),'Capabilities':['CAPABILITY_IAM'],'OnFailure':'ROLLBACK','TimeoutInMinutes':10,'Tags':[{'Key':'Purpose','Value':'uk-business-phase-f'}]})
        print('Stack creation accepted. Waiting for EC2 and queues...',flush=True)
        s=wait_stack(stack,'CREATE_COMPLETE',720)
        instance=next(x['OutputValue'] for x in s['Outputs'] if x['OutputKey']=='InstanceId')
        end=time.monotonic()+300
        while time.monotonic()<end:
            info=aws('ssm','describe-instance-information','--filters',f'Key=InstanceIds,Values={instance}').get('InstanceInformationList',[])
            if info and info[0]['PingStatus']=='Online': break
            time.sleep(10)
        else: raise RuntimeError('SSM did not become online. No SSH fallback or advanced-feature upgrade.')
        print('EC2 managed node online. Deploying pinned Phase E source and real SQS adapter...',flush=True)
        cmd=aws('ssm','send-command',payload={'InstanceIds':[instance],'DocumentName':'AWS-RunShellScript','TimeoutSeconds':300,'Parameters':{'commands':[remote_script(commit,stack)],'executionTimeout':['1200']}})['Command']['CommandId']
        end=time.monotonic()+1500
        last=''
        while time.monotonic()<end:
            try: invocation=aws('ssm','get-command-invocation','--command-id',cmd,'--instance-id',instance)
            except AwsError as e:
                if 'InvocationDoesNotExist' not in str(e): raise
                time.sleep(5); continue
            status=invocation['Status']
            if status!=last: print('Remote verification:',status,flush=True); last=status
            if status=='Success':
                lines=[l for l in invocation['StandardOutputContent'].splitlines() if l.startswith('PHASE_F_RESULT=')]
                if len(lines)!=1: raise RuntimeError('Missing final result marker; no success claim.')
                result=json.loads(lines[0].split('=',1)[1]); break
            if status not in ('Pending','InProgress','Delayed','Cancelling'):
                # Remote diagnostics can contain identifying data; keep private.
                save(HERE/'private-diagnostics.json',{'status':status,'stdout':invocation.get('StandardOutputContent',''),'stderr':invocation.get('StandardErrorContent','')})
                raise RuntimeError('Remote verification failed; see private-diagnostics.json locally. Do not commit it.')
            time.sleep(10)
        else: raise RuntimeError('Remote verification timed out.')
    finally:
        print('Starting cleanup (also runs on ordinary failures)...',flush=True)
        cleaned=cleanup()
    if result is not None and cleaned:
        result.update({'region':REGION,'instance_type':INSTANCE,'source_commit':commit,'cloud_provider':'AWS','queue_service':'Amazon SQS','deployment_method':'CloudFormation and SSM','cleanup_verified':True,'elapsed_seconds':round(time.monotonic()-started,2),'free_plan_before':True,'credits_before_usd':credits,'billing_final_verified':False})
        try:
            _,after=plan(); result['credits_after_usd']=after
        except Exception: pass
        save(REPORT,result)
        print(json.dumps(result,indent=2)); print('PHASE F CLOUD SMOKE TEST PASSED. Check AWS Billing after usage settles.',flush=True)


def main():
    parser=argparse.ArgumentParser(); parser.add_argument('stage',choices=['preflight','deploy','cleanup']); parser.add_argument('--repo',type=Path,default=Path(r'C:\AI\uk-business-resolution')); args=parser.parse_args()
    if args.stage=='preflight': preflight(args.repo)
    elif args.stage=='deploy': deploy(args.repo)
    else: cleanup()


if __name__=='__main__':
    try: main()
    except (Exception,KeyboardInterrupt) as exc:
        print(f'STOP: {exc}'); print('If a private-state.json journal exists, run Cleanup immediately. Do not upgrade AWS.'); raise SystemExit(1)
