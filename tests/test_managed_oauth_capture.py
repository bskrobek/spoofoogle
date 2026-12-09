import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from managed_oauth_capture import ManagedCapture,prepare_directory
from registration_capture_server import request_data

class ManagedCaptureGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'app';self.root.mkdir()
        self.key='a'*16;self.profile={'id':'owned-device','mac':'02:00:00:00:00:10','model':'Google Nest Mini','ip':'192.168.50.49','state':'active'}
        self.directory=prepare_directory(self.root,self.key,self.profile)
        self.profile_path=self.root.parent/'runtime/device_profiles'/(self.key+'.json')
        self.report_path=self.root.parent/'runtime/device_tests'/(self.key+'.json')
        self.network_path=self.report_path.with_name(self.key+'.network.json')
        self.write(self.profile_path,self.profile)
        self.write(self.report_path,{'state':'active','network_health':{'table_present':True}})
        self.network={'running':True,'pid':123,'block_wan':True,'speaker_ip':self.profile['ip'],'updated':time.time()}
        self.write(self.network_path,self.network)
        self.capture=ManagedCapture(self.root,self.key,self.profile,self.directory,123,180)
    def write(self,path,value):path.parent.mkdir(parents=True,exist_ok=True);path.write_text(json.dumps(value))
    def remaining(self):
        with patch.object(Path,'read_bytes',return_value=b'/srv/app/device_test_worker.py\0--key\0'+self.key.encode()+b'\0'):
            return self.capture.remaining()
    def test_five_minute_window_allows_a_slow_restart_but_still_expires(self):
        from managed_oauth_capture import CAPTURE_SECONDS,ManagedCapture
        self.assertEqual(CAPTURE_SECONDS,300)
        self.capture=ManagedCapture(self.root,self.key,self.profile,self.directory,123,CAPTURE_SECONDS)
        self.capture.oauth_deadline=time.monotonic()+75
        self.assertGreater(self.remaining(),60)
        self.capture.oauth_deadline=time.monotonic()-1
        self.assertEqual(self.remaining(),0)
    def test_only_live_isolated_expected_speaker_can_capture(self):
        self.assertGreater(self.remaining(),0)
        for change in ({'block_wan':False},{'running':False},{'pid':124},{'speaker_ip':'192.168.50.32'},{'updated':time.time()-30}):
            self.write(self.network_path,{**self.network,**change});self.assertEqual(self.remaining(),0)
    def test_changed_device_identity_disarms_capture(self):
        self.write(self.profile_path,{**self.profile,'mac':'02:00:00:00:00:20'})
        self.assertEqual(self.remaining(),0)
    def test_setup_transport_can_capture_with_same_isolation_guards(self):
        self.write(self.profile_path,{**self.profile,'state':'testing'})
        self.write(self.report_path,{'state':'testing','network_health':{'table_present':True}})
        self.assertGreater(self.remaining(),0)
        self.write(self.network_path,{**self.network,'block_wan':False})
        self.assertEqual(self.remaining(),0)
    def test_missing_nat_table_disarms_capture(self):
        self.write(self.report_path,{'state':'active','network_health':{'table_present':False}})
        self.assertEqual(self.remaining(),0)
    def test_wrong_process_and_expired_window_disarm_capture(self):
        with patch.object(Path,'read_bytes',return_value=b'/other/program\0'):
            self.assertEqual(self.capture.remaining(),0)
        self.capture.oauth_deadline=time.monotonic()-1;self.assertEqual(self.remaining(),0)
    def test_only_fixed_oauth_endpoint_is_eligible(self):
        for method,path in [('GET','/cast/chromecast/device/baseconfig'),('POST','/cast/cloudcast/device/register'),('POST','https://other.example/')]:
            with self.assertRaises(ValueError):request_data({'method':method,'path':path,'body':'AQ==','headers':[]},oauth_only=True)
    def test_existing_identity_cannot_be_overwritten(self):
        with self.assertRaises(ValueError):prepare_directory(self.root,self.key,{**self.profile,'id':'another-device'})
