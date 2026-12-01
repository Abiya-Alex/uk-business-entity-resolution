import json
import unittest
from unittest.mock import patch
import phase_f as f
import cloud_verify as v
import http.client

class TemplateTests(unittest.TestCase):
    def test_template_safety(self):
        t=f.template('vpc-demo','subnet-demo','ami-demo','uk-phase-f-123456789abc')['Resources']
        self.assertEqual(sum(r['Type']=='AWS::EC2::Instance' for r in t.values()),1)
        self.assertEqual(sum(r['Type']=='AWS::SQS::Queue' for r in t.values()),2)
        self.assertNotIn('SecurityGroupIngress',t['SecurityGroup']['Properties'])
        p=t['Instance']['Properties']; self.assertEqual(p['InstanceInitiatedShutdownBehavior'],'terminate')
        self.assertEqual(p['MetadataOptions']['HttpTokens'],'required')
        self.assertTrue(p['BlockDeviceMappings'][0]['Ebs']['DeleteOnTermination'])
        self.assertIn('shutdown -P +60',p['UserData']['Fn::Base64'])
        self.assertEqual(t['Jobs']['Properties']['RedrivePolicy']['maxReceiveCount'],2)
        self.assertNotIn('sqs:*',json.dumps(t))
    def test_paid_refused(self):
        with patch.object(f,'aws',return_value={'accountPlanType':'PAID','accountPlanStatus':'ACTIVE'}):
            with self.assertRaises(RuntimeError): f.plan()
    def test_script_substitution(self):
        s=f.remote_script('a'*40,'uk-phase-f-123456789abc')
        self.assertNotIn('@COMMIT@',s); self.assertNotIn('@WRITE_FILES@',s)
        self.assertIn('a'*40,s)
        self.assertIn('uk-phase-f-123456789abc-jobs',s)

class ReadinessTests(unittest.TestCase):
    def test_remote_disconnect_retried(self):
        with patch.object(v.time, 'sleep'), patch.object(v, 'http', side_effect=[http.client.RemoteDisconnected('starting'), (200,b'ok')]) as call:
            self.assertTrue(v.wait_for(lambda: v.http('/health')[0] == 200))
            self.assertEqual(call.call_count, 2)

if __name__=='__main__': unittest.main()
