import json,tempfile,unittest
from pathlib import Path
from device_onboarding import key_for
from device_bootstrap_profile import load,capture_client
from owned_oauth_data import save

class PartialBootstrapTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)/'app';self.root.mkdir()
        self.profile={'id':'owned-device','mac':'02:00:00:00:00:10','model':'Google Nest Mini'}
        self.directory=self.root.parent/'runtime/device_bootstrap'/key_for(self.profile['id'])
        self.directory.mkdir(parents=True);(self.directory/'identity.json').write_text(json.dumps(self.profile))
    def test_partial_profile_loads_without_legacy_manifest(self):
        replay=load(self.profile,self.root)
        self.assertIsNone(replay.match_response('clients3.google.com','/cast/orchestration/googleoauthtoken',b'owned-request'))
        self.assertIsNotNone(capture_client(self.profile,self.root))
    def test_new_owned_oauth_is_loaded_without_restarting_worker(self):
        replay=load(self.profile,self.root)
        save(self.directory,b'{"token":"synthetic-owned-test"}',{'content-type':'application/json'})
        result=replay.match_response('clients3.google.com','/cast/orchestration/googleoauthtoken',b'owned-request')
        self.assertEqual(result.status,200);self.assertEqual(result.request_method,'POST')
        self.assertIsNone(replay.match_response('clients3.google.com','/other',b'owned-request'))
        self.assertIsNone(replay.match_response('other.example','/cast/orchestration/googleoauthtoken',b'owned-request'))
    def test_another_device_cannot_load_this_cache(self):
        save(self.directory,b'{"token":"synthetic-owned-test"}',{'content-type':'application/json'})
        replay=load({**self.profile,'id':'another-device'},self.root)
        self.assertIsNone(replay.match_response('clients3.google.com','/cast/orchestration/googleoauthtoken',b'owned-request'))
    def test_changed_mac_is_rejected(self):
        with self.assertRaises(ValueError):load({**self.profile,'mac':'02:00:00:00:00:20'},self.root)

    def test_public_configuration_is_available_without_other_device_credentials(self):
        from public_baseconfig import install
        document={'applications':[{'app_id':'public-test'}],'enabled_app_ids':['public-test'],'s3_api_key':'local-only-test','remote_control_app_config':{'enabled':True}}
        candidate=self.root/'public-input.json'
        candidate.write_bytes(b")]}'\n"+json.dumps(document).encode())
        install(candidate,self.root/'public_baseconfig.body.bin')
        (self.root/'owned_oauth.body.bin').write_bytes(b'OTHER-DEVICE-PRIVATE-DATA')
        replay=load(self.profile,self.root)
        result=replay.match_response('clients3.google.com','/cast/chromecast/device/baseconfig',b'')
        self.assertEqual(result.status,200);self.assertEqual(result.request_method,'GET')
        self.assertNotIn(b'OTHER-DEVICE-PRIVATE-DATA',result.body)
        self.assertIsNone(replay.match_response('clients3.google.com','/cast/orchestration/googleoauthtoken',b'owned-request'))
    def test_corrupt_public_configuration_is_not_replayed(self):
        (self.root/'public_baseconfig.body.bin').write_bytes(b'corrupt')
        with self.assertRaises(ValueError):load(self.profile,self.root)

    def test_owned_binary_configuration_works_without_global_or_legacy_cache(self):
        from live_baseconfig_data import save
        body=b'\x0a\x03abc'
        save(self.directory,body,{'content-type':'application/octet-stream'})
        result=load(self.profile,self.root).match_response('clients3.google.com','/cast/chromecast/device/baseconfig',b'')
        self.assertEqual(result.body,body);self.assertEqual(result.route_id,'owned_device_baseconfig')

    def test_configuration_captured_after_worker_start_is_served_without_restart(self):
        from live_baseconfig_data import save
        replay=load(self.profile,self.root)
        self.assertIsNone(replay.match_response('clients3.google.com','/cast/chromecast/device/baseconfig',b''))
        save(self.directory,b'\x0a\x03abc',{'content-type':'application/octet-stream'})
        self.assertEqual(replay.match_response('clients3.google.com','/cast/chromecast/device/baseconfig',b'').body,b'\x0a\x03abc')

    def test_owned_configuration_does_not_depend_on_unrelated_global_cache(self):
        from live_baseconfig_data import save
        save(self.directory,b'\x0a\x03abc',{'content-type':'application/octet-stream'})
        (self.root/'public_baseconfig.body.bin').write_bytes(b'corrupt unrelated cache')
        result=load(self.profile,self.root).match_response('clients3.google.com','/cast/chromecast/device/baseconfig',b'')
        self.assertEqual(result.body,b'\x0a\x03abc')

    def test_owned_public_configuration_does_not_require_a_global_copy(self):
        from public_baseconfig import install
        document={'applications':[{'app_id':'synthetic'}],'enabled_app_ids':['synthetic'],'s3_api_key':'local-only-test','remote_control_app_config':{'enabled':True}}
        candidate=self.root/'candidate';candidate.write_bytes(b")]}'\n"+json.dumps(document).encode())
        install(candidate,self.directory/'public_baseconfig.body.bin')
        result=load(self.profile,self.root).match_response('clients3.google.com','/cast/chromecast/device/baseconfig',b'')
        self.assertEqual(result.body,candidate.read_bytes())

    def test_corrupt_owned_binary_configuration_is_rejected_before_claiming_readiness(self):
        from live_baseconfig_data import save
        save(self.directory,b'\x0a\x03abc',{'content-type':'application/octet-stream'})
        (self.directory/'device_baseconfig.body.bin').write_bytes(b'changed')
        with self.assertRaises(ValueError):load(self.profile,self.root)
