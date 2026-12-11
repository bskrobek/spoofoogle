import copy,json,unittest
from unittest.mock import patch,Mock
from pathlib import Path
import local_rooms,local_room_ha as sync
import test_multi_speaker
from test_speaker_rooms import HA
from panel_data import atomic_json,read_json
from device_onboarding import profile_path,key_for
from speaker_settings import settings,save as save_settings

class LocalRoomHATransitionTests(unittest.TestCase):
 def setUp(self):
  test_multi_speaker.MultiSpeakerTests.setUp(self)
  self.ha=HA();self.events=[]
  self.start_patch('panel_areas.Client',return_value=self.ha)
  self.start_patch('device_onboarding.manager_ready',return_value=True)
  self.start_patch('speaker_registry.resolve',side_effect=self.resolve)
  self.start_patch('speaker_registry.control',side_effect=self.control)
  self.start_patch('device_onboarding.preflight',side_effect=self.preflight)
  self.start_patch('device_onboarding.request',side_effect=self.request_agent)
  atomic_json(self.root/'device_agent_bindings.json',{})
  for profile in self.devices:
   profile.update(standalone=True,state='active',desired_mode='agent')
   atomic_json(profile_path(self.root,profile['key']),profile)
  self.room=self.save('create',name='Local study')['rooms'][0]
  self.key=self.devices[0]['key']
  self.save('assign',speaker_id=self.key,room_id=self.room['id'])
  self.ha.devices['b'*32]['area_id']=None
  self.oauth=self.root.parent/'runtime/device_bootstrap'/self.key/'identity.json'
  atomic_json(self.oauth,{'identity':'synthetic-preserved'})
  self.oauth_bytes=self.oauth.read_bytes()
 def start_patch(self,name,**kwargs):
  item=patch(name,**kwargs);item.start();self.addCleanup(item.stop)
 def resolve(self,key,root):
  profile=read_json(profile_path(root,key),{})
  return {'speaker_id':key,'discovery_id':profile['id'],'driver':'managed','name':profile['name'],
          'profile_ready':True,'status':profile['state'],'standalone':profile.get('standalone') is True}
 def control(self,key,action,root):
  self.assertEqual(action,'disconnect');self.events.append(('stop',key))
  profile=read_json(profile_path(root,key),{});profile.update(state='checked',desired_mode=None);atomic_json(profile_path(root,key),profile)
 def preflight(self,ident,root):
  profile=read_json(profile_path(root,key_for(ident)),{})
  profile['state']='checked';atomic_json(profile_path(root,profile['key']),profile);return profile
 def request_agent(self,action,ident,root):
  self.assertEqual(action,'start_agent');key=key_for(ident);self.events.append(('start',key))
  profile=read_json(profile_path(root,key),{});profile.update(state='active',desired_mode='agent');atomic_json(profile_path(root,key),profile)
 def save(self,action,**data):
  return local_rooms.save(self.root,{'action':action,'expected_revision':local_rooms.snapshot(self.root)['revision'],**data})
 def run_job(self):
  job=read_json(sync._path(self.root),{});sync.run(self.root,job['id']);return local_rooms.snapshot(self.root)
 def test_local_only_then_map_connects_existing_speaker_and_preserves_identity(self):
  save_settings(self.root,self.key,{'speech':{'whisper_prompt':'Custom names for this microphone.'}})
  self.assertFalse(settings(self.root,self.key)['local_first'])
  before=read_json(profile_path(self.root,self.key),{})
  queued=self.save('map',room_id=self.room['id'],ha_area_id='gabinet')
  self.assertTrue(queued['ha_mapping']['busy']);self.assertNotIn('ha_area_id',queued['rooms'][0])
  result=self.run_job();after=read_json(profile_path(self.root,self.key),{})
  self.assertEqual(result['ha_mapping']['phase'],'complete')
  self.assertEqual(result['rooms'][0]['id'],self.room['id'])
  self.assertEqual(result['rooms'][0]['name'],'Local study')
  self.assertEqual(result['rooms'][0]['ha_area_id'],'gabinet')
  self.assertEqual(self.ha.devices['b'*32]['area_id'],'gabinet')
  self.assertFalse(after.get('standalone',False));self.assertTrue(settings(self.root,self.key)['local_first'])
  for field in ('id','key','mac','ip','model'):self.assertEqual(after[field],before[field])
  self.assertEqual(self.oauth.read_bytes(),self.oauth_bytes)
  self.assertEqual(settings(self.root,self.key)['speech']['whisper_prompt'],'Custom names for this microphone.')
  self.assertEqual(self.events,[('stop',self.key),('start',self.key)])
 def test_mapping_does_not_connect_other_local_rooms(self):
  other=self.devices[1]['key'];original=read_json(profile_path(self.root,other),{})
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet');self.run_job()
  self.assertEqual(read_json(profile_path(self.root,other),{}),original)
  self.assertEqual(self.ha.devices['c'*32]['area_id'],'sypialnia')
 def test_mapping_first_then_assignment_also_connects_without_pairing(self):
  second=self.save('create',name='Second local')['rooms'][1]
  self.save('map',room_id=second['id'],ha_area_id='sypialnia')
  result=self.save('assign',speaker_id=self.key,room_id=second['id'])
  self.assertTrue(result['ha_mapping']['busy'])
  self.assertEqual(local_rooms.room_for('office',self.root)['id'],self.room['id'])
  final=self.run_job();self.assertEqual(final['ha_mapping']['phase'],'complete')
  self.assertEqual(local_rooms.room_for('office',self.root)['id'],second['id'])
  self.assertEqual(self.ha.devices['b'*32]['area_id'],'sypialnia');self.assertEqual(self.oauth.read_bytes(),self.oauth_bytes)
 def test_multiple_speakers_share_one_explicit_mapping(self):
  other=self.devices[1]['key'];self.save('assign',speaker_id=other,room_id=self.room['id'])
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet');result=self.run_job()
  self.assertEqual(result['ha_mapping']['completed'],2)
  self.assertEqual(self.ha.devices['c'*32]['area_id'],'gabinet')
  self.assertFalse(read_json(profile_path(self.root,other),{}).get('standalone',False))
 def test_failed_ha_readback_does_not_claim_mapping_success_and_resumes_agent(self):
  self.ha.ignore_write=True
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet');result=self.run_job()
  self.assertEqual(result['ha_mapping']['phase'],'failed');self.assertFalse(result['ha_mapping']['applied'])
  self.assertNotIn('ha_area_id',result['rooms'][0]);self.assertEqual(self.oauth.read_bytes(),self.oauth_bytes)
  self.assertTrue(read_json(profile_path(self.root,self.key),{})['standalone'])
  self.assertEqual(self.events,[('stop',self.key),('start',self.key)])
 def test_existing_explicit_local_route_opt_out_is_preserved(self):
  save_settings(self.root,self.key,{'local_first':False})
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet');self.run_job()
  self.assertFalse(settings(self.root,self.key)['local_first'])
  self.assertFalse(read_json(profile_path(self.root,self.key),{}).get('standalone',False))
 def test_inactive_speaker_remains_inactive(self):
  profile=read_json(profile_path(self.root,self.key),{});profile.update(state='checked',desired_mode=None);atomic_json(profile_path(self.root,self.key),profile)
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet');self.run_job()
  self.assertEqual(self.events,[])
  self.assertEqual(read_json(profile_path(self.root,self.key),{})['state'],'checked')
 def test_missing_cast_entry_is_visible_and_does_not_change_local_mapping(self):
  self.ha.devices.pop('b'*32)
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet');result=self.run_job()
  self.assertEqual(result['ha_mapping']['error_code'],'ha_cast_missing')
  self.assertNotIn('ha_area_id',result['rooms'][0])
 def test_room_mutations_are_blocked_while_mapping_is_pending(self):
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet')
  with self.assertRaises(ValueError):self.save('rename',room_id=self.room['id'],name='Changed')
  with self.assertRaises(ValueError):self.save('map',room_id=self.room['id'],ha_area_id='sypialnia')
 def test_interrupted_worker_retains_original_resume_intent(self):
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet')
  job=read_json(sync._path(self.root),{});job['speakers'][0]['resume']=True;job['phase']='applying'
  atomic_json(sync._path(self.root),job)
  self.control(self.key,'disconnect',self.root);self.events.clear()
  result=self.run_job()
  self.assertEqual(result['ha_mapping']['phase'],'complete')
  self.assertIn(('start',self.key),self.events)
 def test_public_job_status_does_not_expose_private_fields(self):
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet')
  public=sync.status(self.root)
  self.assertNotIn('pid',public);self.assertNotIn('revision',public);self.assertNotIn('resume',public['speakers'][0])

 def test_resume_failure_keeps_original_automatic_resume_intent(self):
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet')
  with patch('device_onboarding.preflight',side_effect=OSError('temporarily offline')):
   result=self.run_job()
  self.assertTrue(result['ha_mapping']['applied'])
  self.assertEqual(result['ha_mapping']['error_code'],'resume_failed')
  self.assertEqual(read_json(profile_path(self.root,self.key),{})['desired_mode'],'agent')
 def test_recovery_only_resumes_without_reapplying_ha(self):
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet')
  job=read_json(sync._path(self.root),{});job['speakers'][0]['resume']=True;atomic_json(sync._path(self.root),job)
  self.control(self.key,'disconnect',self.root);self.events.clear()
  with patch('local_room_ha._apply') as apply:
   sync.run(self.root,job['id'],recover=True)
  apply.assert_not_called();self.assertIn(('start',self.key),self.events)
  self.assertEqual(sync.status(self.root)['error_code'],'interrupted')
 def test_repeated_worker_crashes_use_recovery_then_restore_resume_flag(self):
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet')
  job=read_json(sync._path(self.root),{});job.update(attempts=3,pid=0);job['speakers'][0]['resume']=True;atomic_json(sync._path(self.root),job)
  with patch('local_room_ha.subprocess.Popen',return_value=Mock(pid=4321,poll=Mock(return_value=0))) as process:
   sync.supervise(self.root)
  self.assertIn('--recover',process.call_args.args[0])
  self.control(self.key,'disconnect',self.root)
  with patch('local_room_ha._alive',return_value=False),patch('local_room_ha.subprocess.Popen') as process:
   sync.supervise(self.root)
  process.assert_not_called()
  self.assertEqual(read_json(profile_path(self.root,self.key),{})['desired_mode'],'agent')
  self.assertEqual(sync.status(self.root)['phase'],'failed')

 def test_local_route_cannot_silently_override_standalone_mode(self):
  before=read_json(self.root.parent/'runtime/speaker_preferences'/(self.key+'.json'),{})
  with self.assertRaises(ValueError):save_settings(self.root,self.key,{'local_first':True})
  self.assertEqual(read_json(self.root.parent/'runtime/speaker_preferences'/(self.key+'.json'),{}),before)
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet');self.run_job()
  self.assertTrue(save_settings(self.root,self.key,{'local_first':True})['local_first'])

 def test_voice_setup_cannot_restore_standalone_while_mapping_is_running(self):
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet')
  from speaker_setup import start
  with patch('speaker_setup.subprocess.Popen') as process:
   with self.assertRaisesRegex(ValueError,'mapowania HA'):start(self.root,self.key,False,standalone=True)
  process.assert_not_called()

 def test_application_update_and_room_mapping_cannot_run_together(self):
  atomic_json(self.root.parent/'runtime/updates/status.json',{'state':'dependencies'})
  with self.assertRaisesRegex(ValueError,'aktualizacja'):self.save('map',room_id=self.room['id'],ha_area_id='gabinet')
  self.assertFalse(sync.status(self.root)['busy'])

 def test_live_child_is_not_duplicated_when_proc_inspection_is_unavailable(self):
  self.save('map',room_id=self.room['id'],ha_area_id='gabinet')
  job=read_json(sync._path(self.root),{});job['pid']=4321;atomic_json(sync._path(self.root),job)
  sync._children[4321]=Mock(poll=Mock(return_value=None))
  try:
   with patch('local_room_ha._alive') as inspect,patch('local_room_ha.subprocess.Popen') as spawn:sync.supervise(self.root)
   inspect.assert_not_called();spawn.assert_not_called()
  finally:sync._children.pop(4321,None)
