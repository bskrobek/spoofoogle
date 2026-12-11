import json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from panel_data import atomic_json,read_json
from device_onboarding import profile_path,key_for,request
import provisioning_control as control

class ProvisioningPauseTests(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup);self.root=Path(self.tmp.name)/'app';self.root.mkdir()
  self.s=patch('panel_data.services',return_value={});self.s.start();self.addCleanup(self.s.stop)
 def seed(self,state='checked',mode='agent'):
  ident='synthetic-device';key=key_for(ident);profile={'id':ident,'key':key,'mac':'02:00:00:00:00:10','state':state,'desired_mode':mode}
  atomic_json(profile_path(self.root,key),profile);return key,profile
 def test_pause_is_idempotent_and_does_not_forget_original_resume_intent(self):
  key,_=self.seed()
  control.pause(self.root);control.pause(self.root)
  self.assertTrue(control.paused(self.root))
  self.assertEqual(read_json(control.path(self.root),{})['previous'][0]['desired_mode'],'agent')
  self.assertIsNone(read_json(profile_path(self.root,key),{})['desired_mode'])
 def test_no_new_worker_can_start_while_pairing_is_paused(self):
  atomic_json(control.path(self.root),{'enabled':True})
  with self.assertRaises(ValueError):request('start_setup','synthetic',self.root)
  from device_manager import Supervisor
  with patch('device_manager.subprocess.Popen') as launch:
   with self.assertRaises(ValueError):Supervisor(self.root).start('not-a-profile','setup')
  launch.assert_not_called()
 def test_pause_does_not_claim_safety_while_a_setup_job_is_still_running(self):
  key,_=self.seed();job=self.root.parent/'runtime/speaker_setup'/key/'state.json'
  atomic_json(job,{'id':'synthetic-job','phase':'capturing','updated':time.time()})
  with patch('speaker_setup.alive',return_value=True):state=control.pause(self.root)
  self.assertFalse(state['safe_for_google_home'])
  self.assertTrue((job.parent/'command.json').exists())
 def test_resume_restores_only_verified_unchanged_identities(self):
  key,_=self.seed();control.pause(self.root)
  with patch('device_onboarding.transport_verified',return_value=True):control.resume(self.root)
  self.assertFalse(control.paused(self.root));self.assertEqual(read_json(profile_path(self.root,key),{})['desired_mode'],'agent')
 def test_resume_does_not_reactivate_a_changed_mac(self):
  key,profile=self.seed();control.pause(self.root)
  profile.update(mac='02:00:00:00:00:20',desired_mode=None);atomic_json(profile_path(self.root,key),profile)
  with patch('device_onboarding.transport_verified',return_value=True):control.resume(self.root)
  self.assertIsNone(read_json(profile_path(self.root,key),{})['desired_mode'])

 def test_leaving_pairing_can_unlock_setup_without_restarting_previous_speakers(self):
  key,_=self.seed();control.pause(self.root)
  with patch('device_onboarding.transport_verified') as verified,patch('speaker_registry.control') as legacy:
   control.resume(self.root,restore=False)
  self.assertFalse(control.paused(self.root))
  self.assertIsNone(read_json(profile_path(self.root,key),{})['desired_mode'])
  verified.assert_not_called();legacy.assert_not_called()
 def test_unlocking_setup_still_waits_for_network_cleanup(self):
  self.seed();control.pause(self.root)
  with patch('provisioning_control.status',return_value={'safe_for_google_home':False}):
   with self.assertRaises(ValueError):control.resume(self.root,restore=False)
  self.assertTrue(control.paused(self.root))
